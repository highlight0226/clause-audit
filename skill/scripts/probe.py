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

# 页面中正文区域的横向范围，超出视为页边注/图注
X_TEXT_MIN, X_TEXT_MAX = 36.0, 372.0
# 行聚合容差：同一行的 run 的 y 相差不超过该值
ROW_TOL = 3.0
# 条款号 run 的起始 x 上限（再靠右就不是段首编号了）
ANCHOR_X_MAX = 115.0

CLAUSE = re.compile(r'^(\d{1,2}\.\d{1,2}\.\d{1,2})(?![\d.])')
CHAPTER = re.compile(r'^(\d{1,2})\s+([\u4e00-\u9fff].{0,20})$')


def parse_range(s):
    """'10-58' / '10' / '' → (lo, hi)；空表示不限"""
    if not s:
        return (None, None)
    if '-' in s:
        a, b = s.split('-', 1)
        return (int(a), int(b))
    return (int(s), int(s))


def norm_num(t):
    """OCR 常把编号里的 0 认成 O/o，统一回来"""
    t = t.replace('．', '.').replace(' ', '')
    return re.sub(r'[Oo]', '0', t)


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
    ap = argparse.ArgumentParser()
    ap.add_argument('--structure', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--body-pages', default='')
    ap.add_argument('--note-pages', default='')
    ap.add_argument('--expect', help='条款号清单（每行一个），用于核对漏抓')
    ap.add_argument('--report', default='')
    args = ap.parse_args()

    with open(args.structure, encoding='utf-8') as f:
        structure = json.load(f)

    rows = load_rows(structure)
    body = parse_range(args.body_pages)
    note = parse_range(args.note_pages)
    anchors = dedupe(find_anchors(rows, body, note))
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
             '- 章标题：%d 个' % len(chapters), '']

    if chapters:
        lines.append('| 章 | 名称 | PDF 页 | y |')
        lines.append('|---|---|---|---|')
        for c in chapters:
            lines.append('| %s | %s | %d | %.1f |' % (c['num'], c['name'], c['page'] + 1, c['y']))
        lines.append('')

    miss = []
    if args.expect:
        expect = [x.strip() for x in open(args.expect, encoding='utf-8') if x.strip()]
        got = {a['num'] for a in anchors}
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
