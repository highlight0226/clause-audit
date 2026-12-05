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

CLAUSE = re.compile(r'^#{0,4}\s*(\d{1,2}\.\d{1,2}\.\d{1,2})(?![\d.])\s*(.*)$')
SECTION = re.compile(r'^#{2,4}\s*(\d{1,2}\.\d{1,2})\s+(\S.*)$')
CHAPTER = re.compile(r'^#{1,3}\s*(\d{1,2})\s+(\S.*)$')
CAPTION = re.compile(r'^\*\*表\s*(.+?)\*\*\s*$')


def normalize(t):
    """OCR 常见：编号里的 0 → O/o，全角点号"""
    t = t.replace('．', '.')
    def fix(m):
        return '%s.%s.%s' % (m.group(1), m.group(2).replace('O', '0').replace('o', '0'), m.group(3))
    return re.sub(r'(?<![\d.])(\d{1,2})\s*\.\s*([0-9Oo])\s*\.\s*(\d{1,2})(?![\d.])', fix, t)


def parse_text(text):
    """→ (entries, 章名表, 节名表)；entry: {num, name, chapter, section, blocks}"""
    lines = text.split('\n')
    chapters, sections = {}, {}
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
            section = m.group(1)
            sections[section] = m.group(2).strip()
            i += 1
            continue

        m = CHAPTER.match(s)
        if m:
            chapter = m.group(1)
            chapters[chapter] = m.group(2).strip()
            i += 1
            continue

        m = CLAUSE.match(s)
        if m:
            num, name = m.group(1), m.group(2).strip()
            # 合并说明标题：13.1.2～13.1.4 常用的气体灭火剂…
            mr = re.match(r'^[～~\-—－]\s*(\d{1,2}\.\d{1,2}\.\d{1,2})\s*(.*)$', name)
            if mr:
                num, name = num + '～' + mr.group(1), mr.group(2).strip()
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
    args = ap.parse_args()

    entries, chapter_names, section_names = parse_text(open(args.text, encoding='utf-8').read())
    lines = json.load(open(args.lines, encoding='utf-8'))
    crops = {}
    if args.crops and os.path.exists(args.crops):
        for c in json.load(open(args.crops, encoding='utf-8')):
            crops[c['num']] = c['files']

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
        cdir = os.path.join(args.out, '%02d_%s' % (int(ch), safe))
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
                pg = page_of(lines['anchors'], e['num'])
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
