# -*- coding: utf-8 -*-
"""
relations.py —— 生成与校验 relations.md（条款对应关系表）。

relations.md 与 annotations.md 同模式：顶层 JSON 块 + 人可读表格。
不参与编号，由汇总 md 顶层 relationsFile 声明（默认 relations.md）。

  关系类型：one-to-one（1:1）、one-to-many（1:N）、many-to-one（N:1）、
            group（N:M 复杂组）、missing（无对应）。
  {
    "schema": 1,
    "title": "6.3 制冷要求 ↔ 7.3 制冷要求测试",
    "fromCol": "2",
    "toCol": "1",
    "relations": [
      {"id":"6.3.1", "from":["7.3.a"], "to":["6.3.1"],
       "type":"one-to-one", "note":"", "page":"15"},
      {"id":"6.4.2.4", "from":["7.4.2.d","7.4.2.e"],
       "to":["6.4.2.4.1","6.4.2.4.2"], "type":"many-to-one", "note":""}
    ],
    "missing": [
      {"col":"1", "id":"6.11.1", "note":"第7章无对应测试"}
    ]
  }

用法：
  # 从 refs.json 生成初稿
  python relations.py --refs work/refs7.json --out 章节/relations.md \
      --title "第7章→第6章" --from-col 2 --to-col 1

  # 从 letter-map 生成（更精确，含字母列项）
  python relations.py --letter-map work/letters/7_3-letter-map.json \
      --from-clause 7.3 --out 章节/relations.md --title "7.3 ↔ 6.3"

  # 校验已有文件
  python relations.py --check 章节/relations.md --ids 章节/1-要求.md
"""
import argparse
import collections
import json
import os
import re
import sys

from clause_id import norm_id, parse_id

JSON_BLOCK = re.compile(r'```json\s*([\s\S]*?)```')


def write_relations(path, data):
    """写 relations.md：顶层 JSON 块 + 人可读表格。"""
    lines = ['# 对应关系 · ' + data.get('title', ''), '']
    lines.append('> 本文件由 relations.py 生成，可人工编辑；顶层 JSON 块为机器可读部分。')
    lines.append('> `from` 为来源栏条目，`to` 为目标栏条目；`missing` 为无对应项。')
    lines.append('')
    lines.append('```json')
    lines.append(json.dumps(data, ensure_ascii=False, indent=1))
    lines.append('```')
    lines.append('')
    lines.append('## 对照表')
    lines.append('')
    lines.append('| 目标条目 | 来源条目 | 关系 | 备注 |')
    lines.append('|---|---|---|---|')
    for r in data.get('relations', []):
        src = ', '.join(r.get('from', []))
        dst = ', '.join(r.get('to', []))
        lines.append('| %s | %s | %s | %s |' % (
            dst, src, r.get('type', ''), r.get('note', '')))
    if data.get('missing'):
        lines.append('')
        lines.append('## 缺项')
        lines.append('')
        lines.append('| 栏 | 条目 | 说明 |')
        lines.append('|---|---|---|')
        for m in data['missing']:
            lines.append('| %s | %s | %s |' % (
                m.get('col', ''), m.get('id', ''), m.get('note', '')))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def read_relations(path):
    text = open(path, encoding='utf-8').read()
    m = JSON_BLOCK.search(text)
    if not m:
        return None
    return json.loads(m.group(1))


def from_refs(refs_path, title, from_col, to_col):
    edges = json.load(open(refs_path, encoding='utf-8'))
    by_to = collections.defaultdict(list)
    by_from = collections.defaultdict(list)
    for e in edges:
        by_to[norm_id(e['to'])].append(norm_id(e['from']))
        by_from[norm_id(e['from'])].append(norm_id(e['to']))
    relations = []
    seen = set()
    for t, srcs in by_to.items():
        if t in seen:
            continue
        seen.add(t)
        srcs = sorted(set(srcs))
        # 反向：一个来源对应多个目标 → 一对多
        typ = 'one-to-one'
        if len(srcs) > 1:
            typ = 'many-to-one'
        elif any(len(by_from[s]) > 1 for s in srcs):
            typ = 'one-to-many'
        relations.append({'id': t, 'from': srcs, 'to': [t], 'type': typ,
                          'note': '', 'page': ''})
    return {'schema': 1, 'title': title, 'fromCol': str(from_col),
            'toCol': str(to_col), 'relations': relations, 'missing': []}


def from_letter_map(map_path, from_clause, title, from_col='2', to_col='1'):
    m = json.load(open(map_path, encoding='utf-8'))
    relations = []
    for src, dst in m.items():
        if not dst:
            continue
        relations.append({'id': norm_id(dst), 'from': [norm_id(src)],
                          'to': [norm_id(dst)], 'type': 'one-to-one',
                          'note': '', 'page': ''})
    return {'schema': 1, 'title': title, 'fromCol': str(from_col),
            'toCol': str(to_col), 'relations': relations, 'missing': []}


def md_ids(path):
    out = []
    for ln in open(path, encoding='utf-8'):
        m = re.match(r'^#{2,4}\s+(\S+)', ln)
        if m:
            g = parse_id(m.group(1))
            if g:
                out.append(g.norm)
    return out


def check(data, ids_path=None):
    problems = []
    seen = set()
    for r in data.get('relations', []):
        for k in ('from', 'to'):
            for x in r.get(k, []):
                if not parse_id(x):
                    problems.append('非法编号 %s（%s）' % (x, k))
        for x in r.get('from', []):
            if x in seen:
                problems.append('来源条目重复出现：%s' % x)
            seen.add(x)
        typ = r.get('type', '')
        nf, nt = len(r.get('from', [])), len(r.get('to', []))
        expect = {'one-to-one': (1, 1), 'many-to-one': (None, 1),
                  'one-to-many': (1, None), 'group': (None, None),
                  'missing': (0, None)}.get(typ)
        if typ not in ('one-to-one', 'many-to-one', 'one-to-many', 'group', 'missing'):
            problems.append('未知关系类型：%s' % typ)
        elif expect and not ((expect[0] is None or nf == expect[0]) and
                             (expect[1] is None or nt == expect[1])):
            problems.append('关系类型 %s 与条目数 %d:%d 不符：%s' % (typ, nf, nt, r.get('id')))
    if ids_path and os.path.exists(ids_path):
        have = set(md_ids(ids_path))
        for r in data.get('relations', []):
            for x in r.get('to', []):
                if x not in have:
                    problems.append('目标条目在 md 中不存在：%s' % x)
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refs', help='refs.py 输出的引用边 JSON')
    ap.add_argument('--letter-map', help='letter_items.py 输出的映射 JSON')
    ap.add_argument('--from-clause', default='', help='letter-map 模式的父条款号')
    ap.add_argument('--out', help='输出 relations.md')
    ap.add_argument('--check', dest='check_path', help='校验已有 relations.md')
    ap.add_argument('--ids', help='校验用的目标栏 md')
    ap.add_argument('--title', default='')
    ap.add_argument('--from-col', default='2')
    ap.add_argument('--to-col', default='1')
    args = ap.parse_args()

    if args.check_path:
        data = read_relations(args.check_path)
        if not data:
            print('错误：%s 没有 JSON 块' % args.check_path)
            return 2
        problems = check(data, args.ids)
        print('校验 %s：%d 条关系，%d 个问题' %
              (args.check_path, len(data.get('relations', [])), len(problems)))
        for p in problems:
            print('  ' + p)
        return 1 if problems else 0

    if args.refs:
        data = from_refs(args.refs, args.title, args.from_col, args.to_col)
    elif args.letter_map:
        data = from_letter_map(args.letter_map, args.from_clause,
                               args.title, args.from_col, args.to_col)
    else:
        print('错误：需要 --refs 或 --letter-map，或 --check')
        return 2
    problems = check(data, args.ids)
    if args.out:
        write_relations(args.out, data)
        print('生成 %s：%d 条关系' % (args.out, len(data['relations'])))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    for p in problems:
        print('警告：' + p)
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
