# -*- coding: utf-8 -*-
"""
letter_items.py —— 把「一个条款号 + a)/b)/c) 列项」拆成可逐条核对的条目

GB/T 36448 的第 7 章大量使用这种结构：
    7.3 制冷要求测试
      a) 应符合 6.3.1 要求
      b) 应符合 6.3.2 要求
而第 6 章对应的是 6.3.1、6.3.2 等数字条款号。本脚本：

1. 从 structure JSON 里识别字母列项锚点，生成条款号式编号（7.3.a、7.3.b …）；
2. 从列项文字里自动提取「符合 6.x.y 要求」的引用，生成列项 → 目标编号映射；
3. 输出 letter-anchors.json，可直接并入 lines.json 供 crop.py 逐条切图；
4. 输出 letter-map.json，供 build_md.py 把 7.3.a 改写成 6.3.1。

用法：
  python letter_items.py --structure work/doc.json --out work \
      --clause 7.3 --page-lo 14 --page-hi 14 --expect-count 7
  python letter_items.py --structure work/doc.json --out work \
      --clause 7.3 --page-lo 14 --page-hi 14 --map-only 7.3.a=6.3.1,7.3.b=6.3.2

坐标与 probe.py 一致：points，页序 0 基。
"""
import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, __file__.rsplit('/', 1)[0])
from probe import load_rows, ROW_TOL  # noqa: E402

LETTER = re.compile(r'^([a-z])\s*[)）]\s*(.*)$')
REF6 = re.compile(r'6(?:\.\d{1,2}){1,4}')


def clause_key(num):
    return num.replace('.', '_')


def find_letters(rows, clause, page_lo, page_hi, bounds=None):
    """收集某条款下的字母列项锚点。

    bounds: [(page, y_lo, y_hi)]，由 lines.json 的相邻条款锚点算出，
    避免同一页上多个条款的列项混在一起。
    """
    out = []
    for page in sorted(rows):
        if page < page_lo or page > page_hi:
            continue
        yr = None
        if bounds:
            for pg, lo, hi in bounds:
                if pg == page:
                    yr = (lo, hi)
                    break
            if yr is None:
                continue
        for y, x, text, _ in rows[page]:
            if yr and (y < yr[0] or y >= yr[1]):
                continue
            s = unicodedata.normalize('NFKC', text)
            m = LETTER.match(s)
            if not m:
                continue
            out.append({'num': clause + '.' + m.group(1), 'letter': m.group(1),
                        'page': page, 'y': y, 'x': x, 'kind': 'body',
                        'text': s})
    return out


def bounds_from_lines(path, clause):
    """从 lines.json 找 clause 锚点到下一个同级/更高级锚点之间的 y 范围。"""
    data = json.load(open(path, encoding='utf-8'))
    anchors = sorted((a for a in data['anchors'] if a['kind'] == 'body'),
                     key=lambda a: (a['page'], a['y']))
    for i, a in enumerate(anchors):
        if a['num'] != clause:
            continue
        nxt = anchors[i + 1] if i + 1 < len(anchors) else None
        bounds = []
        for pg in range(a['page'], (nxt['page'] if nxt else a['page']) + 1):
            lo = a['y'] + 8 if pg == a['page'] else 0
            hi = nxt['y'] - 8 if nxt and pg == nxt['page'] else 842
            bounds.append((pg, lo, hi))
        return bounds
    return []


def guess_map(items):
    """从列项文字里提取 6.x.y 引用，给出建议映射。"""
    guess = {}
    for it in items:
        refs = REF6.findall(it['text'])
        if refs:
            guess[it['num']] = refs[0]
    return guess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--structure', required=True)
    ap.add_argument('--lines', default='', help='probe 输出的 lines.json，用于精确定位条款区间')
    ap.add_argument('--out', required=True, help='输出目录')
    ap.add_argument('--clause', required=True, help='父条款号，如 7.3')
    ap.add_argument('--page-lo', type=int, required=True, help='起始 PDF 页序（0 基）')
    ap.add_argument('--page-hi', type=int, required=True, help='结束 PDF 页序（0 基）')
    ap.add_argument('--expect-count', type=int, default=0, help='预期列项数，用于核对')
    ap.add_argument('--row-tol', type=float, default=8.0,
                    help='行聚合容差，须与 probe 一致（默认 8）')
    ap.add_argument('--map-only', default='', help='显式映射 7.3.a=6.3.1,7.3.b=6.3.2')
    ap.add_argument('--drop', default='', help='不纳入的列项，逗号分隔')
    ap.add_argument('--extra-items', default='',
                    help='人工补录跨页延续列项：字母@页序:y（0基页序），如 r@6:272.9')
    args = ap.parse_args()

    import probe
    probe.ROW_TOL = args.row_tol
    structure = json.load(open(args.structure, encoding='utf-8'))
    rows = load_rows(structure)
    bounds = bounds_from_lines(args.lines, args.clause) if args.lines else None
    items = find_letters(rows, args.clause, args.page_lo, args.page_hi, bounds)
    # 人工补录跨页延续列项：bounds 按相邻锚点截断，可能漏掉下一页开头的延续项
    for spec in args.extra_items.split(','):
        if not spec.strip() or '@' not in spec:
            continue
        letter, rest = spec.split('@', 1)
        pg_s, y_s = rest.split(':', 1)
        pg, y = int(pg_s), float(y_s)
        text = ''
        for yy, xx, tt, _ in rows.get(pg, []):
            if abs(yy - y) <= args.row_tol:
                text = unicodedata.normalize('NFKC', tt)
                break
        if not text:
            print('警告：补录项 %s 在 p%d y%.1f 未找到文本行' % (letter, pg + 1, y))
            continue
        items.append({'num': args.clause + '.' + letter.strip(), 'letter': letter.strip(),
                      'page': pg, 'y': y, 'x': 84.8, 'kind': 'body', 'text': text})
    drop = set(x.strip() for x in args.drop.split(',') if x.strip())
    items = [it for it in items if it['letter'] not in drop]

    seen = set()
    items = [it for it in items if not (it['num'] in seen or seen.add(it['num']))]
    items.sort(key=lambda a: (a['page'], a['y']))

    explicit = {}
    for pair in args.map_only.split(','):
        if '=' in pair:
            k, v = pair.split('=', 1)
            explicit[k.strip()] = v.strip()
    guessed = guess_map(items)
    mapping = {it['num']: explicit.get(it['num'], guessed.get(it['num'], '')) for it in items}

    os.makedirs(args.out, exist_ok=True)
    stem = clause_key(args.clause)
    anchors_path = os.path.join(args.out, stem + '-letter-anchors.json')
    map_path = os.path.join(args.out, stem + '-letter-map.json')
    json.dump([{k: v for k, v in it.items() if k != 'text'} for it in items],
              open(anchors_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(mapping, open(map_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('条款 %s：识别 %d 个字母列项' % (args.clause, len(items)))
    if args.expect_count and len(items) != args.expect_count:
        print('警告：预期 %d 项，实际 %d 项' % (args.expect_count, len(items)))
    for it in items:
        print('  %-10s p%-3d → %s' % (it['num'], it['page'] + 1, mapping[it['num']] or '（待补）'))
    print('锚点：%s' % anchors_path)
    print('映射：%s' % map_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
