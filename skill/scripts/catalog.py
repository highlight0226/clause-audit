# -*- coding: utf-8 -*-
"""
catalog.py —— 从 md / lines.json 提取所有编号，输出多级目录树与分级统计。

用途：
  1. 拆解前看标准的真实编号层级（尤其混合编号：6.2.1 + 6.2.2.1 + 7.3.a）
  2. 拆解后核对条目是否齐全（与 --expect 清单比对）
  3. 给 build_md.py 的 --expect 提供自动生成的文件

用法：
  python catalog.py --md work/body.md [--title "第6章 要求"]
  python catalog.py --lines work/lines.json [--kind body] [--from 5 --to 11]
  python catalog.py --md work/body.md --expect-out work/expect.txt
  python catalog.py --md work/body.md --expect work/expect.txt
"""
import argparse
import collections
import json
import os
import re

from clause_id import (parse_id, parse_any, norm_id, compare_id, leaf_ids,
                       build_tree, flatten_tree, expand_id_range,
                       load_schemes, child_id, detect_mixed_children,
                       detect_sibling_scheme_conflicts, CHILD_SCHEMES)

HEAD = re.compile(r'^#{1,6}\s+(.+?)\s*$')
CLAUSE_LINE = re.compile(r'^#{0,4}\s*(\S+)\s*(.*)$')


def from_md(path):
    """从 md 的标题行提取编号与名称。"""
    items, names = [], {}
    for ln in open(path, encoding='utf-8'):
        m = HEAD.match(ln.rstrip())
        if not m:
            continue
        body = m.group(1).strip()
        if body.startswith('审核记录') or body.startswith('目次'):
            continue
        got = parse_id(body)
        if not got or got.depth < 2:
            continue
        key = got.norm
        if key not in names:
            items.append(key)
            names[key] = body
    return items, names


def from_lines(path, kind='body', lo=None, hi=None):
    """从 probe 的 lines.json 锚点提取编号。"""
    data = json.load(open(path, encoding='utf-8'))
    out = []
    for a in data.get('anchors', []):
        if kind and a.get('kind') != kind:
            continue
        p = a['page']
        if lo is not None and not (lo <= p <= (hi or lo)):
            continue
        out.append(norm_id(a['num']))
    return out, {}


def from_text(path):
    """从纯文本每行行首提取编号。"""
    out, names = [], {}
    for ln in open(path, encoding='utf-8'):
        s = ln.strip()
        if not s:
            continue
        got = parse_id(s)
        if got and got.depth >= 2:
            out.append(got.norm)
            names.setdefault(got.norm, s)
    return out, names


def expand_all(items):
    out = []
    for x in items:
        out.extend(expand_id_range(x))
    return out


def render_tree(tree, names, show_empty=True):
    lines = []
    def walk(nodes, depth):
        for n in nodes:
            name = names.get(n['norm'], '')
            label = n['id'] + ((' ' + name) if name else '')
            if n['leaf'] and not name and not show_empty:
                continue
            lines.append('  ' * (depth - 1) + label)
            walk(n['children'], depth + 1)
    walk(tree, 1)
    return '\n'.join(lines)


def stats(items):
    parsed = [parse_id(x) for x in items]
    parsed = [x for x in parsed if x]
    by_depth = collections.Counter(x.depth for x in parsed)
    by_kind = collections.Counter(s.kind for x in parsed for s in x.segs)
    leaf = leaf_ids(parsed)
    return {
        'total': len(parsed),
        'leaves': len(leaf),
        'max_depth': max(by_depth) if by_depth else 0,
        'by_depth': dict(sorted(by_depth.items())),
        'by_segment_kind': dict(by_kind),
        'roots': len([x for x in parsed if x.depth == 1]),
    }


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--md')
    src.add_argument('--lines')
    src.add_argument('--text')
    ap.add_argument('--kind', default='body', help='lines 模式下的锚点类型')
    ap.add_argument('--from', dest='lo', type=int, help='PDF 起始页序（0 基）')
    ap.add_argument('--to', dest='hi', type=int, help='PDF 结束页序（0 基）')
    ap.add_argument('--title', default='')
    ap.add_argument('--schemes', help='子级编号方案 JSON，如 {"6.2.1":"alpha","6.2.2":"num"}')
    ap.add_argument('--children', help='孤立子项清单：每行 "父级<TAB>子项"，按方案补全为完整编号')
    ap.add_argument('--expect', help='期望编号清单，逐行一个；与提取结果比对')
    ap.add_argument('--expect-out', help='把叶子编号写入此文件，供 probe --expect 使用')
    ap.add_argument('--json', action='store_true', help='输出 JSON 而非文本树')
    ap.add_argument('--no-empty', action='store_true', help='不显示无名父级节点')
    args = ap.parse_args()

    if args.md:
        items, names = from_md(args.md)
    elif args.lines:
        items, names = from_lines(args.lines, args.kind, args.lo, args.hi)
    else:
        items, names = from_text(args.text)

    if args.schemes:
        load_schemes(args.schemes)
    if args.children:
        added = []
        for ln in open(args.children, encoding='utf-8'):
            if not ln.strip() or ln.startswith('#'):
                continue
            parts = ln.rstrip('\n').split('\t')
            if len(parts) < 2:
                continue
            got = child_id(parts[0].strip(), parts[1].strip())
            if got:
                added.append(got.norm)
        items = items + added
    items = expand_all(items)
    # 去重保序
    seen, uniq = set(), []
    for x in items:
        k = norm_id(x)
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    items = sorted(uniq, key=lambda x: [(_kind_order(s.kind), s.value if isinstance(s.value, int) else str(s.value))
                                         for s in parse_id(x).segs])

    tree = build_tree(items, names)
    st = stats(items)

    if args.expect_out:
        leaf = [str(x) for x in leaf_ids(items)]
        with open(args.expect_out, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(leaf) + '\n')

    if args.json:
        print(json.dumps({'title': args.title, 'stats': st,
                          'tree': flatten_tree(tree)}, ensure_ascii=False, indent=1))
    else:
        if args.title:
            print('# ' + args.title + '\n')
        print(render_tree(tree, names, not args.no_empty))
        print('\n--- 统计 ---')
        print('编号总数 %d，叶子条目 %d，最大深度 %d' %
              (st['total'], st['leaves'], st['max_depth']))
        print('各级数量 ' + ', '.join('%d级:%d' % (k, v) for k, v in st['by_depth'].items()))
        print('段类型   ' + ', '.join('%s:%d' % (k, v) for k, v in st['by_segment_kind'].items()))
        if CHILD_SCHEMES:
            print('子级方案 ' + ', '.join('%s:%s' % (k, v['scheme'])
                                      for k, v in sorted(CHILD_SCHEMES.items())))
        mixed = detect_mixed_children(items)
        if mixed:
            print('\n--- 同一父级下编号形式混用 ---')
            for m in mixed:
                print('%s 下混用 %s：%s' % (
                    m['parent_raw'], '/'.join(m['kinds']),
                    '; '.join('%s %s' % (k, ','.join(v)) for k, v in m['samples'].items())))
        sib = detect_sibling_scheme_conflicts(items)
        if sib:
            print('\n--- 兄弟条款子级形式不一致 ---')
            for m in sib:
                print('%s 下：%s' % (m['parent'],
                    ' | '.join('%s 的子项用 %s' % (', '.join(p['children']), '/'.join(p['kinds']))
                               for p in m['patterns'])))

    if args.expect:
        expect = [x.strip() for x in open(args.expect, encoding='utf-8') if x.strip()]
        got = set(items)
        missing = [x for x in expect if norm_id(x) not in got]
        extra = [x for x in items if x not in {norm_id(e) for e in expect}]
        print('\n--- 与清单比对 ---')
        print('清单 %d 项，提取 %d 项' % (len(expect), len(items)))
        if missing:
            print('漏抓 %d 项：%s' % (len(missing), ', '.join(missing[:20])))
        if extra:
            print('多抓 %d 项：%s' % (len(extra), ', '.join(extra[:20])))
        if not missing and not extra:
            print('完全一致')
        return 1 if missing else 0
    return 0


def _kind_order(kind):
    return {'bracket': 0, 'num': 1, 'alpha': 2, 'circled': 3, 'cn': 4, 'roman': 5}.get(kind, 9)


if __name__ == '__main__':
    raise SystemExit(main())
