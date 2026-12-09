# -*- coding: utf-8 -*-
"""
grid_from_relations.py —— 把 schema 1/2/3 relations.md 转成 schema 4 CSV 表格，
并把审核记录从「条款号索引」迁移为「行号索引」。

CSV 格式：
  ```csv
  行号 | 栏1标题 | 栏2标题 | ...
  1 | 6.3.1 | 7.3.a
  2 | 6.3.2 | 7.3.b
  ```
行号不显示，用作审核记录 md 的 `## <行号>` 索引；显示时相邻同值单元格合并。

用法：
  python grid_from_relations.py --root 拆解/GBT36448-2018 [--dry-run]
"""
import argparse
import json
import os
import re

JSON_RE = re.compile(r'```json\s*([\s\S]*?)\s*```')
HEAD_RE = re.compile(r'^##\s+(\S+)\s*$')


def parse_records(text):
    """旧审核记录：## 条款号 → 内容。"""
    out = {}
    cur = None
    for ln in StringSplit(text):
        m = HEAD_RE.match(ln)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif cur is not None:
            out[cur].append(ln)
    return {k: '\n'.join(v).strip() for k, v in out.items()}


def StringSplit(text):
    return str(text or '').split('\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir) or not re.match(r'^\d{2}(?:\.\d{2})?_', name):
            continue
        rp = os.path.join(cdir, 'relations.md')
        if not os.path.exists(rp):
            continue
        src = open(rp, encoding='utf-8').read()
        m = JSON_RE.search(src)
        if not m:
            continue
        d = json.loads(m.group(1))
        if d.get('schema') == 4:
            print('%s: 已是 schema 4，跳过' % name)
            continue

        # 统一成 cells
        cols = [str(x) for x in (d.get('columns') or ['1', '2'])]
        rows = d.get('rows') or []
        grid = []
        for r in rows:
            if 'cells' in r:
                cells = {str(k): (v if isinstance(v, list) else [v]) for k, v in r['cells'].items()}
            else:
                cells = {cols[0]: r.get('to') or [], cols[1]: r.get('from') or []}
            grid.append(cells)
        # 补 unmapped：各栏单独的未映射条目也要占一行
        for u in d.get('unmapped', []) or d.get('missing', []):
            cells = {c: [] for c in cols}
            cells[str(u.get('col', cols[0]))] = [u['id']]
            grid.append(cells)
        if not grid:
            continue

        # 表头用首栏/末栏的栏标题（从 md 文件名推）
        def title_of(col):
            for fn in os.listdir(cdir):
                if fn.startswith(str(col) + '-') and fn.endswith('.md'):
                    return fn[2:-3]
            return '栏' + str(col)
        headers = [title_of(c) for c in cols]

        # 写 CSV 表格
        lines = ['```csv', '行号 | ' + ' | '.join(headers)]
        for i, cells in enumerate(grid, 1):
            vals = ['、'.join(cells.get(c, [])) for c in cols]
            lines.append(str(i) + ' | ' + ' | '.join(vals))
        lines.append('```')
        csv_block = '\n'.join(lines)

        # 审核记录迁移：旧按条款号 → 新按行号（取该行首栏条款号）
        recp = os.path.join(cdir, '0-审核记录.md')
        if os.path.exists(recp):
            recs = parse_records(open(recp, encoding='utf-8').read())
            newrecs = {}
            for i, cells in enumerate(grid, 1):
                # 找该行第一个有内容的条款号，取其旧记录
                old = None
                for c in cols:
                    ids = cells.get(c, [])
                    if ids:
                        old = ids[0]
                        break
                newrecs[i] = recs.get(old, '**结论**：待核实') if old else '**结论**：待核实'
            title = re.sub(r'^# 审核记录[^\n]*\n', '', open(recp, encoding='utf-8').read()).strip()
            # 保留原首行标题
            first = open(recp, encoding='utf-8').read().split('\n')[0]
            body = [first, '']
            for i in sorted(newrecs):
                body += ['## %d' % i, '', newrecs[i], '']
            if not args.dry_run:
                open(recp, 'w', encoding='utf-8', newline='\n').write('\n'.join(body))

        out = ('# 对应关系 · ' + name.split('_', 1)[-1] + '\n\n'
               '> schema 4：CSV 表格驱动显示。行号（不显示）是审核记录索引；'
               '单元格填原文 md 标题号；相邻同值单元格合并。\n\n'
               + csv_block + '\n')
        print('%s: %d 行，%d 栏' % (name, len(grid), len(cols)))
        if not args.dry_run:
            open(rp, 'w', encoding='utf-8', newline='\n').write(out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
