# -*- coding: utf-8 -*-
"""
migrate_gb50174_grid.py —— 把 GB50174-2017 的 relations.md（schema 1）迁到 schema 4 CSV 表格。

特殊处理：范围说明（如 13.1.2～13.1.4 一条说明覆盖 3 条正文）
→ 拆成 3 行，说明栏都填 "13.1.2～13.1.4"，显示时同值合并。
审核记录从「条款号索引」迁到「行号索引」。

用法：python migrate_gb50174_grid.py --root 拆解/GB50174-2017 [--dry-run]
"""
import argparse
import json
import os
import re

JSON_RE = re.compile(r'```json\s*([\s\S]*?)\s*```')
RANGE_RE = re.compile(r'^(\d+(?:\.\d+)+)[～~](\d+(?:\.\d+)+)$')
HEAD_RE = re.compile(r'^##\s+(\S+)', re.M)
HEAD3 = re.compile(r'^###\s+(\S+)', re.M)


def expand_range(num):
    """13.1.2～13.1.4 → [13.1.2, 13.1.3, 13.1.4]；非范围返回 [num]。"""
    m = RANGE_RE.match(num.strip())
    if not m:
        return [num]
    a, b = m.group(1), m.group(2)
    pa, pb = a.split('.'), b.split('.')
    if len(pa) != len(pb) or pa[:-1] != pb[:-1]:
        return [num]
    try:
        lo, hi = int(pa[-1]), int(pb[-1])
    except ValueError:
        return [num]
    return ['.'.join(pa[:-1] + [str(i)]) for i in range(lo, hi + 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir) or not re.match(r'^\d{2}_', name):
            continue
        rp = os.path.join(cdir, 'relations.md')
        if not os.path.exists(rp):
            continue
        src = open(rp, encoding='utf-8').read()
        m = JSON_RE.search(src)
        if not m:
            continue

        # 正文条目（按顺序）
        body = open(os.path.join(cdir, '1-正文条目.md'), encoding='utf-8').read()
        body_ids = HEAD3.findall(body)
        # 条文说明条目 + 范围展开
        note_path = os.path.join(cdir, '2-条文说明.md')
        note_ids = []
        note_map = {}   # 正文号 → 说明标题号
        if os.path.exists(note_path):
            for nid in HEAD3.findall(open(note_path, encoding='utf-8').read()):
                for bid in expand_range(nid):
                    note_map[bid] = nid
                    if nid not in note_ids:
                        note_ids.append(nid)

        # 生成 CSV 表格：一行 = 一个正文条目；说明栏按 note_map 填（范围说明同值 → 合并）
        lines = ['```csv', '行号 | 正文条目 | 条文说明']
        row_of = {}
        for i, bid in enumerate(body_ids, 1):
            nid = note_map.get(bid, '')
            lines.append('%d | %s | %s' % (i, bid, nid))
            row_of[bid] = i
        lines.append('```')
        csv_block = '\n'.join(lines)

        # 审核记录迁移：旧 ## 条款号 → 新 ## 行号
        recp = os.path.join(cdir, '0-审核记录.md')
        rawrec = open(recp, encoding='utf-8').read() if os.path.exists(recp) else ''
        recs = {}
        cur = None
        for ln in rawrec.split('\n'):
            mm = HEAD_RE.match(ln)
            if mm:
                cur = mm.group(1); recs[cur] = []
            elif cur is not None:
                recs[cur].append(ln)
        recs = {k: '\n'.join(v).strip() for k, v in recs.items()}
        first = rawrec.split('\n')[0] or '# 审核记录'
        newrec = [first, '']
        for bid, i in row_of.items():
            newrec += ['## %d' % i, '', recs.get(bid, '**结论**：待核实'), '']

        merged = sum(1 for b in body_ids if note_map.get(b) and
                     len([x for x in body_ids if note_map.get(x) == note_map[b]]) > 1)
        print('%s: %d 行，范围说明覆盖 %d 条' % (name, len(body_ids), merged))
        if not args.dry_run:
            open(rp, 'w', encoding='utf-8', newline='\n').write(
                '# 对应关系 · ' + name + ' 正文↔条文说明\n\n'
                '> schema 4：CSV 表格驱动显示。行号不显示，作审核记录索引；'
                '单元格填原文 md 标题号；相邻同值单元格合并。\n\n' + csv_block + '\n')
            open(recp, 'w', encoding='utf-8', newline='\n').write('\n'.join(newrec))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
