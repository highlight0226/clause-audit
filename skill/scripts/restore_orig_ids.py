# -*- coding: utf-8 -*-
"""
restore_orig_ids.py —— 把第二栏 md 标题从「映射后的编号」恢复为原始编号。

背景：早期为让两栏按同号 join，把 7.3.a 映射成 6.3.1 写进 md 标题。
现在 relations.md 驱动对应显示，不再需要篡改标题。原始编号保留在图片链接名
（如 7.3.a.png），据此还原标题，并生成 schema 3 relations.md（cells 按栏号映射，栏数任意）。

用法：
  python restore_orig_ids.py --root 拆解/GBT36448-2018 \
      --map work/letter_map_merged.json --refs work/refs7.json
"""
import argparse
import collections
import json
import os
import re

HEAD = re.compile(r'^(#{2,4})\s+(\S+)\s*$')
IMG = re.compile(r'原文截图：.*?\[([^\]]+)\]\(([^)]+)\)')


def parse_entries(text):
    """返回 [(标题行索引, 当前编号, 原始编号)]，原始编号从图片链接名取。"""
    lines = text.split('\n')
    out = []
    cur = None
    for i, ln in enumerate(lines):
        m = HEAD.match(ln)
        if m:
            cur = {'i': i, 'id': m.group(2), 'orig': None}
            out.append(cur)
        elif cur and cur['orig'] is None:
            im = IMG.search(ln)
            if im:
                name = im.group(1)
                # 7.3.a / 7.2.1.r 这类原始编号
                if re.match(r'^\d+(?:\.\d+)+(?:\.[a-z])?$', name):
                    cur['orig'] = name
                else:
                    stem = os.path.splitext(im.group(2))[0].split('/')[-1]
                    if re.match(r'^\d+(?:\.\d+)+(?:\.[a-z])?$', stem):
                        cur['orig'] = stem
    return lines, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--map', default='', help='letter_map_merged.json（编号→目标编号）')
    ap.add_argument('--refs', default='', help='refs7.json（数字条款引用边）')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    lmap = json.load(open(args.map, encoding='utf-8')) if args.map else {}
    refs = json.load(open(args.refs, encoding='utf-8')) if args.refs else []

    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir) or not re.match(r'^\d{2}\.\d{2}_', name):
            continue
        p = os.path.join(cdir, '2-测试.md')
        if not os.path.exists(p):
            continue
        src = open(p, encoding='utf-8').read()
        lines, ents = parse_entries(src)
        changed = 0
        pairs = []
        for e in ents:
            orig = e['orig'] or e['id']
            if orig != e['id']:
                lines[e['i']] = re.sub(r'^(#{2,4}\s+)\S+', r'\g<1>' + orig, lines[e['i']])
                changed += 1
            pairs.append(orig)
        print('%s: %d 条，恢复原始编号 %d 条' % (name, len(ents), changed))
        if args.dry_run:
            continue
        open(p, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines))

        # 生成 schema 3 relations.md：cells[栏号]=[条目号]，栏数任意。
        # 当前标准有两栏（1 要求 / 2 测试）；映射表 orig→target 决定 7.x→6.x。
        rows = []
        for orig in pairs:
            tgt = lmap.get(orig, '')
            if not tgt and orig.startswith('7.'):
                tgt = '6' + orig[1:]  # 7.9.1 → 6.9.1
            if not tgt:
                continue
            # 多对一合并：同一目标已在一行时并入该行的第 2 栏
            hit = next((r for r in rows if tgt in r['cells'].get('1', [])), None)
            if hit:
                if orig not in hit['cells'].get('2', []):
                    hit['cells'].setdefault('2', []).append(orig)
                hit['type'] = 'many-to-one' if len(hit['cells'].get('2', [])) > 1 else 'one-to-one'
            else:
                rows.append({'cells': {'1': [tgt], '2': [orig]},
                             'type': 'one-to-one', 'note': ''})
        # 一对多：同一来源对应多个目标，合并到一行
        by_from = collections.defaultdict(list)
        for r in rows:
            for f in r['cells'].get('2', []):
                by_from[f].append(r)
        for f, rs in by_from.items():
            if len(rs) > 1:
                merged = rs[0]
                merged['cells']['1'] = [t for r in rs for t in r['cells'].get('1', [])]
                merged['type'] = 'one-to-many'
                for r in rs[1:]:
                    rows.remove(r)
        data = {'schema': 3, 'title': name.split('_', 1)[1] + ' 对应表',
                'columns': ['1', '2'], 'rows': rows, 'unmapped': []}
        rp = os.path.join(cdir, 'relations.md')
        open(rp, 'w', encoding='utf-8', newline='\n').write(
            '# 对应关系 · ' + data['title'] + '\n\n'
            '> schema 3：rows[].cells 按栏号映射条目号，栏数任意，驱动多栏对应显示。\n\n'
            '```json\n' + json.dumps(data, ensure_ascii=False, indent=1) + '\n```\n')
        print('  relations: %d 组' % len(rows))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
