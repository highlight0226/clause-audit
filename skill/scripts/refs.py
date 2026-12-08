# -*- coding: utf-8 -*-
"""
refs.py —— 抽取条款间的引用关系，并做一致性检查。

两种对应模式：
  1. 显式引用：某条正文里写了「符合 6.3.1 要求」，自动抽取目标编号。
     文字层乱码也没关系——只认形如 6.x.y 的编号 token，用来源章节过滤。
  2. 同号隐式：正文栏与说明栏编号相同即对应（GB50174 模式）。

输出：
  - refs.json：引用边 [{from,to,from_col,to_col,raw,page,line}]
  - 报告：无效目标、孤儿条目、多对一/一对多、覆盖率

用法：
  python refs.py --md work/body7.md --out work/refs7.json \
      --from-prefix 7 --to-prefix 6 --title "第7章→第6章"

  python refs.py --md work/body.md --md2 work/note.md --out work/refs.json \
      --implicit --title "正文↔说明"
"""
import argparse
import collections
import json
import re
import sys
import unicodedata

from clause_id import (parse_any, parse_id, norm_id, is_prefix_id,
                       match_id, ClauseId, Seg)

# 编号 token：允许后跟字母列项（6.2.1a)）与范围；排除标准号里的数字
NUM_TOKEN = re.compile(
    r'(?<![A-Za-z0-9])([0-9]{1,2}(?:\.[0-9]{1,2}){1,4}(?:\.[a-z])?)'
    r'(?![0-9])'
)
# 形如 GB/T 2887—2011、GB50016-2014 的标准号，整段剔除后再抽引用
STD_NUM = re.compile(r'GB\s*/?\s*T?\s*\d{4,5}(?:[—\-－]\s*\d{4})?', re.I)


def clean(text):
    """剔除标准号，避免 GB/T 2887—2011 里的 2011 被当编号。"""
    return STD_NUM.sub(' ', str(text or ''))


def extract_refs_from_lines(lines_path, from_prefix, to_prefix, col='1', src_col='2'):
    """从 probe 的 lines.json 抽引用：按锚点 y 把每一行的引用绑定到来源条款。"""
    data = json.load(open(lines_path, encoding='utf-8'))
    anchors = sorted([a for a in data.get('anchors', [])
                      if a.get('kind') == 'body' and parse_id(a['num']) and
                      str(parse_id(a['num']).segs[0].value) == str(from_prefix)],
                     key=lambda a: (a['page'], a['y']))
    edges = []
    for page in sorted(data.get('pages', {}), key=int):
        p = int(page)
        rows = sorted(data['pages'][page], key=lambda r: r[0])
        cur = ''
        for y, x, text, _ in rows:
            for a in anchors:
                if a['page'] == p and a['y'] <= y:
                    cur = a['num']
            if not cur:
                continue
            s = clean(unicodedata.normalize('NFKC', text))
            for tm in NUM_TOKEN.finditer(s):
                tok = tm.group(1)
                got = parse_id(tok)
                if not got or got.depth < 2:
                    continue
                if str(got.segs[0].value) != str(to_prefix):
                    continue
                edges.append({'from': norm_id(cur), 'to': got.norm,
                              'from_col': str(src_col), 'to_col': str(col),
                              'raw': tok, 'page': str(p + 1)})
    return edges


def extract_refs(path, from_prefix, to_prefix, col='1', src_col='2'):
    """从 md 抽取显式引用边。"""
    edges = []
    page, num = '', ''
    for ln in open(path, encoding='utf-8'):
        s = ln.rstrip()
        m = re.match(r'^#{2,4}\s+(\S+)', s)
        if m:
            num = m.group(1)
            buf = []
            continue
        pm = re.search(r'PDF\s*第\s*(\d+)\s*页', s)
        if pm:
            page = pm.group(1)
        # 行首编号锚点：只认带本章章号的条款（7.1.1 / 7.3），
        # 孤立 a) 列项不改变来源，否则会把 7.2.1 误改成 7.2.s。
        am = match_id(s.strip())
        if am and am[0].depth >= 2:
            src0 = am[0]
            if str(src0.segs[0].value) == str(from_prefix) and \
               all(x.kind == 'num' for x in src0.segs):
                num = src0.norm
        text = clean(s)
        for tm in NUM_TOKEN.finditer(text):
            tok = tm.group(1)
            got = parse_id(tok)
            if not got or got.depth < 2:
                continue
            first = got.segs[0]
            if str(first.value) != str(to_prefix):
                continue
            # 来源条款必须是 from_prefix 章
            src = parse_id(num)
            if not src or str(src.segs[0].value) != str(from_prefix):
                continue
            target = got.norm
            if target.startswith(str(to_prefix) + '.'):
                edges.append({'from': norm_id(num), 'to': target,
                              'from_col': str(src_col), 'to_col': str(col),
                              'raw': tok, 'page': page})
    return edges


def implicit_refs(path_a, path_b, col_a='1', col_b='2'):
    """同号隐式对应：两栏编号相同即建立引用边。"""
    def ids(path):
        out = set()
        for ln in open(path, encoding='utf-8'):
            m = re.match(r'^#{2,4}\s+(\S+)', ln)
            if m:
                g = parse_id(m.group(1))
                if g:
                    out.add(g.norm)
        return out
    a, b = ids(path_a), ids(path_b)
    edges = []
    for n in sorted(a & b):
        edges.append({'from': n, 'to': n, 'from_col': col_a, 'to_col': col_b,
                      'raw': n, 'page': '', 'kind': 'implicit'})
    return edges, a, b


def check(edges, targets, sources, refs_map=None):
    """一致性检查。"""
    out = {'invalid': [], 'orphan_targets': [], 'unref_sources': [],
           'many_to_one': [], 'one_to_many': []}
    for e in edges:
        if e['to'] not in targets:
            out['invalid'].append(e)
    referred = {e['to'] for e in edges}
    out['orphan_targets'] = sorted(t for t in targets if t not in referred)
    used = {e['from'] for e in edges}
    out['unref_sources'] = sorted(s for s in sources if s not in used)
    by_to = collections.defaultdict(list)
    by_from = collections.defaultdict(list)
    for e in edges:
        by_to[e['to']].append(e['from'])
        by_from[e['from']].append(e['to'])
    out['many_to_one'] = [{'to': k, 'from': v} for k, v in by_to.items() if len(v) > 1]
    out['one_to_many'] = [{'from': k, 'to': v} for k, v in by_from.items() if len(v) > 1]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--md', help='显式引用来源 md（第7章）')
    ap.add_argument('--lines', help='probe 的 lines.json，按行 y 精确绑定来源（优先于 --md）')
    ap.add_argument('--md2', help='隐式对应第二栏 md')
    ap.add_argument('--out', help='引用边 JSON 输出')
    ap.add_argument('--from-prefix', default='7', help='来源章号，如 7')
    ap.add_argument('--to-prefix', default='6', help='目标章号，如 6')
    ap.add_argument('--implicit', action='store_true', help='同号隐式对应模式')
    ap.add_argument('--targets', help='目标编号清单（一行一个）；不传则从引用推算')
    ap.add_argument('--sources', help='来源编号清单')
    ap.add_argument('--title', default='')
    args = ap.parse_args()

    if args.implicit:
        if not args.md or not args.md2:
            print('错误：--implicit 需要 --md 与 --md2')
            return 2
        edges, a, b = implicit_refs(args.md, args.md2)
        targets, sources = b, a
    else:
        if args.lines:
            edges = extract_refs_from_lines(args.lines, args.from_prefix, args.to_prefix)
        elif args.md:
            edges = extract_refs(args.md, args.from_prefix, args.to_prefix)
        else:
            print('错误：需要 --md 或 --lines')
            return 2
        targets = set()
        if args.targets:
            targets = {norm_id(x.strip()) for x in open(args.targets, encoding='utf-8')
                       if x.strip()}
        sources = set()
        if args.sources:
            sources = {norm_id(x.strip()) for x in open(args.sources, encoding='utf-8')
                       if x.strip()}
        if not sources:
            sources = {e['from'] for e in edges}

    # 按 (来源, 目标) 去重：同一条款多次引用同一目标只算一条关系
    seen, uniq = set(), []
    for e in edges:
        k = (e['from'], e['to'])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    edges = uniq

    if args.out:
        json.dump(edges, open(args.out, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)

    print('# 引用检查' + (' · ' + args.title if args.title else ''))
    print('引用边 %d 条' % len(edges))
    if edges:
        print('\n--- 引用明细 ---')
        for e in edges[:60]:
            print('  %-14s → %-14s %s' % (e['from'], e['to'], e.get('raw', '')))
        if len(edges) > 60:
            print('  ... 其余 %d 条' % (len(edges) - 60))

    rep = check(edges, targets, sources)
    print('\n--- 检查报告 ---')
    print('无效目标     %d' % len(rep['invalid']))
    for e in rep['invalid'][:20]:
        print('   %s → %s' % (e['from'], e['to']))
    print('无引用的目标 %d' % len(rep['orphan_targets']))
    if rep['orphan_targets']:
        print('   ' + ', '.join(rep['orphan_targets'][:20]))
    print('无对应的来源 %d' % len(rep['unref_sources']))
    if rep['unref_sources']:
        print('   ' + ', '.join(rep['unref_sources'][:20]))
        if args.implicit:
            print('   （同号模式下这通常表示该条没有说明，非错误）')
    print('多对一 %d，一对多 %d' % (len(rep['many_to_one']), len(rep['one_to_many'])))
    return 1 if rep['invalid'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
