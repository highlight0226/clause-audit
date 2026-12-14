# -*- coding: utf-8 -*-
"""
probe.py —— 把 PDF 结构 JSON 变成"行"和"条款锚点"

输入：workbuddy-pdf 提取的 structure JSON（含 runs 级 bbox）
输出：lines.json（每页按行聚合的文字 + 条款锚点 + 章节起点）、probe-report.md

用法：
  python probe.py --structure doc.json --out work/lines.json \
                  --body-pages 10-58 --note-pages 63-115 \
                  [--expect clauses.txt] [--report work/probe-report.md]

坐标单位：points（与 structure JSON 一致），页面原点在左上角。
"""
import argparse
import json
import re
import sys

from clause_num import (DEFAULT_MIN_LEVEL, DEFAULT_MAX_LEVEL, clause_re,
                        norm_num, level_of, leaves, is_prefix)

# 页面中正文区域的横向范围，超出视为页边注/图注
X_TEXT_MIN, X_TEXT_MAX = 36.0, 372.0
# 行聚合容差：同一行的 run 的 y 相差不超过该值
ROW_TOL = 3.0
# 条款号 run 的起始 x 上限（再靠右就不是段首编号了）
ANCHOR_X_MAX = 115.0

# 条款号级数由参数决定；默认 3-3 级，与既有标准完全一致。
CLAUSE = clause_re(DEFAULT_MIN_LEVEL, DEFAULT_MAX_LEVEL)
CHAPTER = re.compile(r'^(\d{1,2})\s+([\u4e00-\u9fff].{0,20})$')


def parse_range(s):
    """'10-58' / '10' / '' → (lo, hi)；空表示不限"""
    if not s:
        return (None, None)
    if '-' in s:
        a, b = s.split('-', 1)
        return (int(a), int(b))
    return (int(s), int(s))




def load_rows(structure):
    """structure → {page: [(y, x, text, right)]}，按 y 聚合成行"""
    per_page = {}
    for sec in structure.get('sections', []) or []:
        for blk in sec.get('blocks', []) or []:
            src = blk.get('source') or {}
            page = src.get('page')
            if page is None:
                continue
            items = []
            runs = blk.get('runs') or []
            if runs:
                for r in runs:
                    box = r.get('box') or {}
                    if box.get('y') is None:
                        continue
                    items.append((box['y'], box.get('x', 0),
                                  box.get('width', 0), r.get('text') or ''))
            else:
                box = src.get('box') or {}
                if box.get('y') is None:
                    continue
                items.append((box['y'], box.get('x', 0), box.get('width', 0),
                              blk.get('text') or ''))
            per_page.setdefault(page, []).extend(items)

    rows = {}
    for page, items in per_page.items():
        items.sort(key=lambda t: (t[0], t[1]))
        merged = []
        for y, x, w, text in items:
            if merged and abs(merged[-1][0] - y) <= ROW_TOL:
                merged[-1][1].append((x, text))
            else:
                merged.append([y, [(x, text)]])
        out = []
        for y, parts in merged:
            parts.sort()
            text = ''.join(t for _, t in parts)
            left = parts[0][0]
            right = left + sum(len(t) for _, t in parts)  # 仅用于排序，不精确
            out.append((round(y, 1), round(left, 1), text, right))
        rows[page] = out
    return rows


def find_chapters(rows, page_lo, page_hi):
    """章标题：页首、靠左、`N 名称`"""
    out = []
    for page in sorted(rows):
        if page_lo is not None and page < page_lo:
            continue
        if page_hi is not None and page > page_hi:
            continue
        for y, x, text, _ in rows[page][:4]:
            t = text.strip()
            if y > 260 or x > ANCHOR_X_MAX:
                continue
            m = CHAPTER.match(t)
            if m:
                out.append({'num': m.group(1), 'name': m.group(2).strip(),
                            'page': page, 'y': y})
    return out


def find_anchors(rows, body_pages, note_pages):
    """条款锚点：行首编号 + 靠左；按页范围区分正文/说明"""
    out = []
    for page in sorted(rows):
        kind = None
        if body_pages[0] is not None and body_pages[0] <= page <= body_pages[1]:
            kind = 'body'
        elif note_pages[0] is not None and note_pages[0] <= page <= note_pages[1]:
            kind = 'note'
        if not kind:
            continue
        for y, x, text, _ in rows[page]:
            if x > ANCHOR_X_MAX:
                continue
            m = CLAUSE.match(norm_num(text))
            if not m:
                # 编号后紧跟数字正文时（如「6.3.2 01234567」），norm_num 去空格
                # 会拼成 6.3.201234567 被尾部断言拒绝。按空白截断后重试。
                head = re.split(r'\s+', text.strip(), maxsplit=1)[0]
                m = CLAUSE.match(norm_num(head))
            if m:
                out.append({'num': m.group(1), 'page': page, 'y': y, 'x': x, 'kind': kind})
    return out


def dedupe(anchors):
    """同一编号可能出现多次（页眉/重复引用），保留第一次"""
    seen, out = set(), []
    for a in anchors:
        key = (a['kind'], a['num'])
        if key in seen:
            continue
        seen.add(key)
        out.append(a)
    return out


def main():
    global CLAUSE, ROW_TOL, ANCHOR_X_MAX
    ap = argparse.ArgumentParser()
    ap.add_argument('--structure', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--body-pages', default='')
    ap.add_argument('--note-pages', default='')
    ap.add_argument('--expect', help='条款号清单（每行一个），用于核对漏抓')
    ap.add_argument('--report', default='')
    ap.add_argument('--row-tol', type=float, default=ROW_TOL,
                    help='同一行的 y 容差（默认 3pt；编号点号偏低的 PDF 可用 7–8）')
    ap.add_argument('--anchor-x', type=float, default=ANCHOR_X_MAX,
                    help='条款号 run 的起始 x 上限（默认 115pt；左边距大的 PDF 如 Uptime Tier 用 200）')
    ap.add_argument('--patch', default='', metavar='FILE',
                    help='人工补锚点：每行「页序<TAB>y<TAB>x<TAB>条款号」（页序 0 基）')
    ap.add_argument('--min-level', type=int, default=DEFAULT_MIN_LEVEL,
                    help='条款号最少级数（默认 3）')
    ap.add_argument('--max-level', type=int, default=DEFAULT_MAX_LEVEL,
                    help='条款号最多级数（默认 3；多级标准如 GB/T 36448 用 4）')
    args = ap.parse_args()
    if args.min_level < 2 or args.max_level < args.min_level or args.max_level > 9:
        print('错误：级数范围不合法，需满足 2 ≤ min ≤ max ≤ 9')
        return 2
    ROW_TOL = args.row_tol
    ANCHOR_X_MAX = args.anchor_x

    with open(args.structure, encoding='utf-8') as f:
        structure = json.load(f)

    rows = load_rows(structure)
    body = parse_range(args.body_pages)
    note = parse_range(args.note_pages)

    # 条款号级数由参数决定（全局 CLAUSE 在 main 里重建一次）
    CLAUSE = clause_re(args.min_level, args.max_level)

    anchors = dedupe(find_anchors(rows, body, note))
    if args.patch:
        for ln in open(args.patch, encoding='utf-8'):
            if not ln.strip() or ln.startswith('#'):
                continue
            parts = ln.rstrip('\n').split('\t')
            if len(parts) < 4:
                continue
            pg, y, x, num = int(parts[0]), float(parts[1]), float(parts[2]), parts[3].strip()
            anchors.append({'num': num, 'page': pg, 'y': y, 'x': x, 'kind': 'body'})
            print('补丁锚点：%s p%d y%.0f' % (num, pg + 1, y))
    # 叶子归约：有子级的编号是分组标题，不是可核对的条目。
    # 按 kind 分别处理：正文 6.2 与说明 6.2 互不影响。
    demoted = 0
    if args.min_level < args.max_level:
        kept = []
        for kind in ('body', 'note'):
            grp = [a for a in anchors if a['kind'] == kind]
            keep_nums = set(leaves([a['num'] for a in grp]))
            for a in grp:
                if a['num'] in keep_nums:
                    kept.append(a)
                else:
                    demoted += 1
        kept.sort(key=lambda a: (a['page'], a['y']))
        anchors = kept

    chapters = find_chapters(rows, *(body if body[0] else (None, None)))

    data = {
        'pages': {str(p): rows[p] for p in sorted(rows)},
        'anchors': anchors,
        'chapters': chapters,
    }
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)

    lines = ['# 探测报告', '',
             '- 页数：%d' % len(rows),
             '- 正文页范围：%s，说明页范围：%s' % (args.body_pages or '全部', args.note_pages or '无'),
             '- 条款锚点：%d 个（正文 %d / 说明 %d）' % (
                 len(anchors), sum(1 for a in anchors if a['kind'] == 'body'),
                 sum(1 for a in anchors if a['kind'] == 'note')),
             '- 条款号级数：%d–%d 级%s' % (
                 args.min_level, args.max_level,
                 ('，归约掉 %d 个父级编号' % demoted) if demoted else ''),
             '- 章标题：%d 个' % len(chapters), '']

    if chapters:
        lines.append('| 章 | 名称 | PDF 页 | y |')
        lines.append('|---|---|---|---|')
        for c in chapters:
            lines.append('| %s | %s | %d | %.1f |' % (c['num'], c['name'], c['page'] + 1, c['y']))
        lines.append('')

    miss = []
    if args.expect:
        expect = [norm_num(x.strip()) for x in open(args.expect, encoding='utf-8') if x.strip()]
        got = {norm_num(a['num']) for a in anchors}
        miss = [x for x in expect if x not in got]
        extra = sorted(got - set(expect))
        lines += ['## 覆盖率', '',
                  '- 期望 %d 条，命中 %d 条' % (len(expect), len(expect) - len(miss)),
                  '- 缺锚点：%s' % ('、'.join(miss) if miss else '无'),
                  '- 多出锚点：%s' % ('、'.join(extra) if extra else '无'), '']
        if miss:
            lines.append('> 缺锚点通常是结构提取丢块或编号被 OCR 拆开，需人工核对页面后补坐标。')
            lines.append('')

    report = '\n'.join(lines)
    if args.report:
        with open(args.report, 'w', encoding='utf-8') as f:
            f.write(report)
    print(report)
    return 0 if not (args.expect and miss) else 2


if __name__ == '__main__':
    sys.exit(main())
