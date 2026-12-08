# -*- coding: utf-8 -*-
"""
build_md.py —— 把"条文字面文本 + 锚点 + 裁图清单"组装成章节目录与 md

输入：
  --text    条款文本（建议用官方电子版复制出的 md/纯文本；编号可以是 `1.O.2` 这类 OCR 变体）
  --lines   probe.py 产出的 lines.json（用来取每条的 PDF 页序）
  --crops   crop.py 产出的 manifest.json
  --out     拆解/<标准号>/ 目录
  --kind    body | note | other（决定默认文件名与图片目录）
  --file    显式指定输出 md 文件名，多栏时用 1-xxx.md / 2-xxx.md / 3-xxx.md
  --record-file  审核记录文件名，默认 0-审核记录.md
  --imgdir  图片目录名，默认按 kind 推断
  --heading 条目标题级别：### 普通栏 / ## 附录整表栏
  --map-chapter FROM:TO  跨章合并展示：把 FROM 章编号映射为 TO 章，写进同一章目录
  --chapter-name NAME    覆盖目标章显示名（跨章合并时两栏必须用同一个名字）
  --plain-ids            任意 token 当条目号（abc / GB50016-2014），不做数字叶子归约
  --chapter-num N        纯 ID 模式且文本没有 # 章标题时指定章号
  --title   标准名称，如 "GB 50174-2017《数据中心设计规范》"
  --meta    附加到文首的说明行，可重复
  --record  同时生成审核记录（每条 **结论**：待核实）

用法：
  python build_md.py --text text.md --lines work/lines.json \
      --crops work/crops-body/manifest.json --out out/GB50174-2017 \
      --kind body --file 1-正文条目.md --record-file 0-审核记录.md \
      --title "GB 50174-2017《数据中心设计规范》" --record
"""
import argparse
import json
import os
import re
import sys

from clause_num import (DEFAULT_MIN_LEVEL, DEFAULT_MAX_LEVEL, clause_re,
                        norm_num, level_of, leaves)

# 条款号级数可配置；默认 3-3 级，与既有标准完全一致。
CLAUSE = clause_re(DEFAULT_MIN_LEVEL, DEFAULT_MAX_LEVEL, prefix=r'^#{0,4}\s*', suffix=r'\s*(.*)$')
SECTION = re.compile(r'^#{2,4}\s*(\d{1,2}\.\d{1,2})\s+(\S.*)$')
CHAPTER = re.compile(r'^#{1,3}\s*(\d{1,2})\s+(\S.*)$')
CAPTION = re.compile(r'^\*\*表\s*(.+?)\*\*\s*$')
# 任意 token 条目号（如 abc / GB50016-2014）：### <id> <标题>；## 作节标题。
PLAIN_ENTRY = re.compile(r'^###\s+(\S+)\s*(.*)$')
PLAIN_SEC = re.compile(r'^##\s+(\S+)\s*(.*)$')
# 字母列项锚点：7.3.a / 7.4.2.e，条款号后跟一个字母
LETTER_CLAUSE = re.compile(r'^#{0,4}\s*(\d{1,2}(?:\.\d{1,2}){1,4}\.[a-z])\s*(.*)$')


# 行内任意位置的编号 token（用于 normalize，带后顾断言防止从数字中间开始）
_CLAUSE_ANY = clause_re(DEFAULT_MIN_LEVEL, DEFAULT_MAX_LEVEL, prefix=r'(?<![\d.])')

# 跨章合并展示章：把 FROM 章的编号改写成 TO 章，使两章内容能并成同一章的多栏。
MAP_CHAPTER = None       # (from, to)，如 ('7', '6')
PLAIN_IDS = False        # 任意 token 当条目号（abc / GB50016-2014），不做数字叶子归约
CHAPTER_NUM = ''         # 纯 ID 模式且文本没有 # 章标题时，用它决定章目录号


def map_num(num):
    """映射单个编号（或章号）：7.2.1 → 6.2.1；7 → 6。"""
    s = str(num or '')
    if not MAP_CHAPTER or not s:
        return s
    f, t = MAP_CHAPTER
    if s == f:
        return t
    if s.startswith(f + '.'):
        return t + s[len(f):]
    return s


def map_clause_id(num):
    """映射条款号，合并范围 7.2.1～7.2.3 的两端都会改。"""
    s = str(num or '')
    if not MAP_CHAPTER or not s:
        return s
    f, t = MAP_CHAPTER
    return re.sub(r'(?<![\d.])' + re.escape(f) + r'(?=[.．]|$)', t, s)


LETTER_MAP = {}          # 字母列项锚点 → 目标条款号，如 7.3.a → 6.3.1


def map_letter(num):
    """字母列项编号改写：7.3.a → 6.3.1；非列项保持不变。"""
    return LETTER_MAP.get(str(num or ''), str(num or ''))


def normalize(t):
    """OCR 噪声：只把编号 token 里的 O/o→0、全角点→半角，正文不动。"""
    t = t.replace('．', '.')
    def fix(m):
        return norm_num(m.group(1))
    return _CLAUSE_ANY.sub(fix, t)


def parse_plain(text):
    """任意 token 条目号模式：### <id> <标题>，## <id> <节名>，# <章号> <章名>。

    不做叶子归约、范围展开；条目号可以是 abc、GB50016-2014 等不带空格的 token。
    """
    chapters, sections = {}, {}
    entries = []
    cur = None
    chapter = CHAPTER_NUM or None
    section = None
    if chapter:
        chapters[chapter] = '第 %s 章' % chapter
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        s = lines[i].rstrip().strip()
        i += 1
        if not s or s.startswith(('原文截图：', '> ')):
            continue
        m = CHAPTER.match(s)
        if m:
            chapter = m.group(1)
            chapters[chapter] = m.group(2).strip()
            section = None
            continue
        m = PLAIN_SEC.match(s)
        if m:
            section = m.group(1)
            sections[section] = m.group(2).strip()
            continue
        m = PLAIN_ENTRY.match(s)
        if m:
            cur = {'num': m.group(1), 'name': m.group(2).strip(),
                   'chapter': chapter or '0', 'section': section, 'blocks': []}
            entries.append(cur)
            continue
        if s.startswith('|') and cur:
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                ln = lines[i].strip()
                if not re.match(r'^\|[\s\-:|]+\|$', ln):
                    rows.append([c.strip() for c in ln.strip('|').split('|')])
                i += 1
            if rows:
                cur['blocks'].append({'t': 'table', 'rows': rows})
            continue
        m = CAPTION.match(s)
        if m and cur:
            cur['blocks'].append({'t': 'cap', 'v': '表 ' + m.group(1)})
            continue
        if cur:
            cur['blocks'].append({'t': 'p', 'v': s})
    return entries, chapters, sections


def parse_text(text):
    """→ (entries, 章名表, 节名表)；entry: {num, name, chapter, section, blocks}

    两遍扫描：先收集所有条款号算出叶子集合，再把父级编号降为节标题。
    单级数（默认 3-3）时叶子集合就是全部编号，行为与旧版完全一致。
    """
    if PLAIN_IDS:
        return parse_plain(text)
    lines = text.split('\n')

    # 第一遍：凡是 CLAUSE 命中的编号都先记下来
    seen = []
    for raw in lines:
        s = normalize(raw.strip())
        if not s or s.startswith(('原文截图：', '> ')):
            continue
        if SECTION.match(s) or CHAPTER.match(s):
            continue
        m = LETTER_CLAUSE.match(s) or CLAUSE.match(s)
        if m:
            seen.append(map_clause_id(map_letter(norm_num(m.group(1)))))
    keep = set(leaves(seen)) if seen else set()

    chapters, sections = {}, {}
    demoted = set()          # 有子级、被降为节标题的编号
    entries = []
    cur = None
    chapter = None
    section = None
    i = 0
    while i < len(lines):
        raw = lines[i].rstrip()
        s = normalize(raw.strip())
        if not s:
            i += 1
            continue

        # 跳过工具自己生成的元信息与图注行（便于对已有 md 二次组装）
        if s.startswith(('原文截图：', '> ')):
            i += 1
            continue

        m = SECTION.match(s)
        if m:
            section = map_num(m.group(1))
            sections[section] = m.group(2).strip()
            i += 1
            continue

        m = CHAPTER.match(s)
        if m:
            chapter = map_num(m.group(1))
            chapters[chapter] = m.group(2).strip()
            section = None
            i += 1
            continue

        m = LETTER_CLAUSE.match(s) or CLAUSE.match(s)
        if m:
            num, name = m.group(1), m.group(2).strip()
            # 合并说明标题：13.1.2～13.1.4（或 6.2.2.1～6.2.2.4）
            mr = re.match(r'^[～~\-—－]\s*([0-9Oo]{1,2}(?:\s*[.．]\s*[0-9Oo]{1,2})+)\s*(.*)$', name)
            if mr:
                num, name = num + '～' + norm_num(mr.group(1)), mr.group(2).strip()
            num = map_clause_id(map_letter(num))
            head = norm_num(num.split('～')[0])
            # 叶子归约：父级编号不当条目，降为节标题
            if keep and head not in keep:
                demoted.add(head)
                sections[head] = name or head
                i += 1
                continue
            # 节归属按编号前缀现算，不能沿用上一条的 section：
            # 6.2.2.1 归 6.2.2，随后的 6.2.3 必须回到 6.2
            if '.' in head:
                parent = head.rsplit('.', 1)[0]
                if parent in sections or parent in demoted:
                    section = parent
            cur = {'num': num, 'name': name,
                   'chapter': num.split('.')[0], 'section': section, 'blocks': []}
            entries.append(cur)
            i += 1
            continue

        if s.startswith('|') and cur:
            rows = []
            while i < len(lines) and normalize(lines[i].strip()).startswith('|'):
                ln = normalize(lines[i].strip())
                if not re.match(r'^\|[\s\-:|]+\|$', ln):
                    rows.append([c.strip() for c in ln.strip('|').split('|')])
                i += 1
            if rows:
                cur['blocks'].append({'t': 'table', 'rows': rows})
            continue

        m = CAPTION.match(s)
        if m and cur:
            cur['blocks'].append({'t': 'cap', 'v': '表 ' + m.group(1)})
            i += 1
            continue

        if cur:
            cur['blocks'].append({'t': 'p', 'v': s})
        i += 1
    return entries, chapters, sections


def page_of(anchors, num):
    for a in anchors:
        if a['num'] == num:
            return a['page'] + 1      # structure 页序 0 基 → PDF 页序 1 基
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', required=True)
    ap.add_argument('--lines', required=True)
    ap.add_argument('--crops')
    ap.add_argument('--out', required=True)
    ap.add_argument('--kind', choices=['body', 'note', 'other'], default='body',
                    help='栏目类型：body/note/other，决定默认文件名与图片目录')
    ap.add_argument('--title', required=True)
    ap.add_argument('--meta', action='append', default=[])
    ap.add_argument('--record', action='store_true')
    ap.add_argument('--file', default='', help='输出 md 文件名，默认按 kind 推断；多栏时显式给 1-xxx.md / 2-xxx.md')
    ap.add_argument('--record-file', default='0-审核记录.md', help='审核记录文件名')
    ap.add_argument('--imgdir', default='', help='图片目录名，默认按 kind 推断')
    ap.add_argument('--heading', choices=['###', '##'], default='###', help='条目标题级别，附录整表用 ##')
    ap.add_argument('--min-level', type=int, default=DEFAULT_MIN_LEVEL,
                    help='条款号最少级数（默认 3）')
    ap.add_argument('--max-level', type=int, default=DEFAULT_MAX_LEVEL,
                    help='条款号最多级数（默认 3；多级标准如 GB/T 36448 用 4）')
    ap.add_argument('--map-chapter', default='', metavar='FROM:TO',
                    help='跨章合并：把 FROM 章编号映射成 TO 章，例如 7:6；'
                         '配合 --file / --imgdir 把两章写成同一目录下的多栏')
    ap.add_argument('--chapter-name', default='', help='覆盖映射后目标章的显示名，如「要求与试验方法」')
    ap.add_argument('--chapter-dir', default='', metavar='NN.MM',
                    help='覆盖输出章目录前缀，如 06.03 → 06.03_<章名>/')
    ap.add_argument('--plain-ids', action='store_true',
                    help='任意 token 当条目号：### abc 标题 / ### GB50016-2014 标题；不做数字叶子归约')
    ap.add_argument('--chapter-num', default='', metavar='N',
                    help='纯 ID 模式专用：文本没有 # 章标题时指定章号，决定输出目录号')
    ap.add_argument('--letter-map', action='append', default=[], metavar='FILE',
                    help='字母列项编号映射 JSON（7.3.a → 6.3.1），可重复')
    args = ap.parse_args()
    if args.min_level < 2 or args.max_level < args.min_level or args.max_level > 9:
        print('错误：级数范围不合法，需满足 2 ≤ min ≤ max ≤ 9')
        return 2

    global CLAUSE, _CLAUSE_ANY, MAP_CHAPTER, PLAIN_IDS, CHAPTER_NUM, LETTER_MAP
    MAP_CHAPTER = None
    PLAIN_IDS = args.plain_ids
    CHAPTER_NUM = args.chapter_num
    LETTER_MAP = {}
    for path in args.letter_map:
        LETTER_MAP.update(json.load(open(path, encoding='utf-8')))
    if args.map_chapter:
        m = re.fullmatch(r'(\d{1,2})\s*:\s*(\d{1,2})', args.map_chapter)
        if not m:
            print('错误：--map-chapter 格式应为 FROM:TO，如 7:6')
            return 2
        MAP_CHAPTER = (m.group(1), m.group(2))

    # 条款号级数由参数决定，重建两个全局正则
    CLAUSE = clause_re(args.min_level, args.max_level, prefix=r'^#{0,4}\s*', suffix=r'\s*(.*)$')
    _CLAUSE_ANY = clause_re(args.min_level, args.max_level, prefix=r'(?<![\d.])')

    entries, chapter_names, section_names = parse_text(open(args.text, encoding='utf-8').read())
    if args.chapter_name:
        ch = MAP_CHAPTER[1] if MAP_CHAPTER else (entries[0]['chapter'] if entries else None)
        if ch:
            chapter_names[ch] = args.chapter_name
    lines = json.load(open(args.lines, encoding='utf-8'))
    # 裁图清单与锚点仍是原章号，映射到目标章号后才能按条目号对齐。
    anchors = lines['anchors']
    if MAP_CHAPTER:
        anchors = [dict(a, num=map_clause_id(a['num'])) for a in anchors]
    crops = {}
    if args.crops and os.path.exists(args.crops):
        for c in json.load(open(args.crops, encoding='utf-8')):
            crops[map_clause_id(c['num'])] = c['files']

    mdname = args.file or ('正文条目.md' if args.kind == 'body' else '条文说明.md')
    # 截图目录与编号 md 一一对应：1-正文条目.md → 1-正文条目_图片/
    imgdir = args.imgdir or (os.path.splitext(os.path.basename(mdname))[0] + '_图片')

    by_ch = {}
    for e in entries:
        by_ch.setdefault(e['chapter'], []).append(e)

    cnt = 0
    for ch in sorted(by_ch, key=lambda x: int(x)):
        group = by_ch[ch]
        name = chapter_names.get(ch) or ('第 %s 章' % ch)
        name = re.sub(r'\s*[·・]\s*(正文条目|条文说明|附录A条目)\s*$', '', name).strip()
        safe = re.sub(r'[\\/:*?"<>|]', '_', name)
        prefix = args.chapter_dir or ('%02d' % int(ch))
        cdir = os.path.join(args.out, '%s_%s' % (prefix, safe))
        os.makedirs(os.path.join(cdir, imgdir), exist_ok=True)

        out = ['# %s %s' % (ch, name), '']
        for m in args.meta:
            out.append('> ' + m)
        out.append('> 截图目录：`%s/`；页码为 PDF 页序，跨页以 `_p1`、`_p2` 区分。' % imgdir)
        out.append('')

        last_sec = None
        rec = ['# 审核记录 · %s %s' % (ch, name), '']
        for e in group:
            if e['section'] and e['section'] != last_sec:
                out.append('## %s %s' % (e['section'], section_names.get(e['section'], '')))
                out.append('')
                last_sec = e['section']
            out.append('%s %s%s' % (args.heading, e['num'], (' ' + e['name']) if e['name'] else ''))
            out.append('')
            for b in e['blocks']:
                if b['t'] == 'p':
                    out.append(b['v'])
                    out.append('')
                elif b['t'] == 'cap':
                    out.append('**%s**' % b['v'])
                    out.append('')
                elif b['t'] == 'table':
                    for r in b['rows']:
                        out.append('|' + '|'.join(r) + '|')
                    out.append('')
            files = crops.get(e['num']) or []
            if files:
                links = ' ｜ '.join('[%s.png](%s/%s.png)' % (f['name'], imgdir, f['name'])
                                    for f in files)
                pg = page_of(anchors, e['num'])
                out.append('原文截图：%s（PDF 第 %s 页）' % (links, pg or '—'))
                out.append('')
            rec += ['## %s' % e['num'], '', '**结论**：待核实', '']
            cnt += 1

        with open(os.path.join(cdir, mdname), 'w', encoding='utf-8', newline='\n') as f:
            f.write(re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).rstrip() + '\n')
        if args.record:
            with open(os.path.join(cdir, args.record_file), 'w', encoding='utf-8', newline='\n') as f:
                f.write('\n'.join(rec).rstrip() + '\n')

    print('生成 %d 章、%d 条 → %s' % (len(by_ch), cnt, args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
