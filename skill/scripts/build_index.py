# -*- coding: utf-8 -*-
"""
build_index.py —— 生成标准信息汇总 md（schema 2，多栏）

扫描拆解目录里每章的编号 md，生成 columns：
  - 1…N 号 md 是只读栏，按编号从左到右显示
  - 0 号 md 是审核记录，固定最右、可编辑
  - annotations.md 不参与编号，由顶层 annotationsFile 声明

统计口径：
  - entries：第一号栏的条目数（heading 从内容推断，或用 --column 指定）
  - notes：标题含「说明」的栏的条目数
  - images：该章所有子目录里的 png/jpg/jpeg 文件数之和

自动扫描之外的定制：用 --column 显式给出栏目（可重复），用 --record 指定 0 号文件。
格式：--column 1:1-正文条目.md:正文条目:###
      其四段依次为 编号:文件名:栏标题:条目标题级别（### 或 ##），最后一段可省略（自动推断）。

用法：
  python build_index.py --root "拆解/GB50174-2017" --title "数据中心设计规范" --date 2026-12-04
  python build_index.py --root "拆解/GB50174-2017" --stdout
  python build_index.py --root "拆解/XXX" --column 1:1-条文.md:条文:### --column 2:2-说明.md:说明:### \
      --record 0-审核记录.md --annotations-file annotations.md
"""
import argparse
import datetime
import json
import os
import re
import sys

IMG_EXT = ('.png', '.jpg', '.jpeg')
CH_DIR = re.compile(r'^(\d{2})(?:\.(\d{2}))?_(.+)$')
COL_FILE = re.compile(r'^(\d+)-(.+)\.md$')
HEAD3 = re.compile(r'(?m)^###\s+')
HEAD2 = re.compile(r'(?m)^##\s+')
ENTRY_ID = re.compile(r'(?m)^#{2,3}\s+(\S+)')
# 表格条目（schema 5）：标准 md 表格，每行 |序号|...| 算一个条目。
# 表格章标志：含子表头行「| | | |基准要求|增强要求|先进要求|」
TABLE_SUBHEAD = re.compile(r'^\|\s*\|\s*\|\s*\|基准要求\|增强要求\|先进要求\|\s*$', re.M)
MD_ENTRY = re.compile(r'^\|\s*((?:[A-Za-z][-.]?)?\d+(?:[-.]\d+)*)\s*\|', re.M)


def is_table_chapter(text):
    return bool(TABLE_SUBHEAD.search(text))
LINK_RE = re.compile(r'\]\(([^)]+)/([^)/]+\.(?:png|jpg|jpeg))\)', re.I)
PROOF_DIR = '校对图片'          # 校对暂存区，不算正式截图目录


def read_text(path):
    # 用 isfile：空字符串 join 出来是目录自身，exists() 为真但 open 会失败。
    return open(path, encoding='utf-8').read() if path and os.path.isfile(path) else ''


def count_images(cdir):
    n = 0
    for name in sorted(os.listdir(cdir)):
        p = os.path.join(cdir, name)
        # 校对图片/ 是暂存区，接受后会迁走，不计入正式截图数
        if os.path.isdir(p) and not name.startswith('.') and name != PROOF_DIR:
            n += len([f for f in os.listdir(p) if f.lower().endswith(IMG_EXT)])
    return n


def pick_image_dir(cdir, fname=''):
    """该栏的截图目录。

    优先新约定 <md 主干>_图片（如 1-正文条目_图片），其次按该栏 md 里图片链接的
    实际前缀推断（兼容 条文截图/、条文说明/ 这类旧命名），最后退回章内第一个有图的目录。
    按栏返回，不能只返回一个——多栏时各栏的图必须分开存放。
    """
    if fname:
        want = os.path.splitext(fname)[0] + '_图片'
        if os.path.isdir(os.path.join(cdir, want)):
            return want + '/'
        text = read_text(os.path.join(cdir, fname))
        for m in LINK_RE.finditer(text):
            pre = m.group(1)
            if pre and pre != PROOF_DIR and not pre.startswith(PROOF_DIR + '/'):
                if os.path.isdir(os.path.join(cdir, pre)):
                    return pre + '/'
    for name in sorted(os.listdir(cdir)):
        p = os.path.join(cdir, name)
        if os.path.isdir(p) and not name.startswith('.') and name != PROOF_DIR:
            if any(f.lower().endswith(IMG_EXT) for f in os.listdir(p)):
                return name + '/'
    return ''


def guess_heading(text):
    if HEAD3.search(text):
        return '###'
    if HEAD2.search(text):
        return '##'
    return '###'


def scan_columns(cdir, explicit, record_file):
    cols = []
    if explicit:
        for spec in explicit:
            parts = spec.split(':')
            if len(parts) < 3:
                print('忽略无效 --column：%s' % spec)
                continue
            num = int(parts[0])
            fname, title = parts[1], parts[2]
            heading = parts[3] if len(parts) > 3 else ''
            imgdir = parts[4] if len(parts) > 4 else ''
            if not heading:
                heading = guess_heading(read_text(os.path.join(cdir, fname)))
            cols.append({'num': num, 'file': fname, 'title': title,
                         'heading': heading, 'imageDir': imgdir})
    else:
        found = []
        for name in os.listdir(cdir):
            m = COL_FILE.match(name)
            if not m or int(m.group(1)) == 0:
                continue
            found.append((int(m.group(1)), name, m.group(2)))
        for num, fname, raw in sorted(found):
            cols.append({
                'num': num, 'file': fname, 'title': raw.replace('_', ' '),
                'heading': guess_heading(read_text(os.path.join(cdir, fname))),
                'imageDir': '',
            })
    cols.sort(key=lambda x: x['num'])
    # 图片目录按栏推断：没显式给出的，用 <md 主干>_图片 或该栏 md 里链接的实际前缀
    for col in cols:
        if not col.get('imageDir'):
            col['imageDir'] = pick_image_dir(cdir, col['file'])
    if not record_file:
        for name in sorted(os.listdir(cdir)):
            m = COL_FILE.match(name)
            if m and int(m.group(1)) == 0:
                record_file = name
                break
    return cols, (record_file or '0-审核记录.md')


def chapter_info(cdir, explicit, record_file, annotations_file):
    name = os.path.basename(cdir)
    m = CH_DIR.match(name)
    if not m:
        return None
    num = str(int(m.group(1))) + ('.' + str(int(m.group(2))) if m.group(2) else '')
    raw = m.group(3)
    title = raw.replace('_', ' ')
    title = re.sub(r'附录\s*A', '附录 A', title)
    cols, record = scan_columns(cdir, explicit, record_file)
    entries = notes = 0
    for idx, col in enumerate(cols):
        text = read_text(os.path.join(cdir, col['file']))
        if is_table_chapter(text):
            n = len(MD_ENTRY.findall(text))
        else:
            n = len((HEAD2 if col['heading'] == '##' else HEAD3).findall(text))
        if idx == 0:
            entries = n
        if '说明' in col['title']:
            notes = n
    info = {
        'dir': name,
        'num': num,
        'title': title,
        'entries': entries,
        'notes': notes,
        'images': count_images(cdir),
        'record': record,
        'imageDir': (cols[0]['imageDir'] if cols else pick_image_dir(cdir)),
        'columns': cols,
    }
    # 只有出现四级以上编号才写 maxLevel，三级标准的信息文件保持逐字节不变。
    ids = ENTRY_ID.findall(read_text(os.path.join(cdir, cols[0]['file']))) if cols else []
    levels = [len(x.split('.')) for x in ids if re.fullmatch(r'\d+(?:\.\d+)+', x)]
    if levels and max(levels) > 3:
        info['maxLevel'] = max(levels)
    return info


def parse_chapter_opts(raw_list):
    """章级覆盖：--chapter-opt 6:cols=1,2,display=items"""
    out = {}
    for raw in raw_list:
        num, sep, rest = str(raw).partition(':')
        if not sep:
            continue
        kv = {}
        # 只在下一个 key= 处断开，避免把 cols=2,1 的值切碎。
        for pair in re.split(r',\s*(?=[A-Za-z_]\w*=)', rest):
            k, eq, v = pair.partition('=')
            if eq:
                kv[k.strip()] = v.strip()
        try:
            out[str(int(num))] = kv
        except ValueError:
            continue
    return out


def build(root, std_id, title, date, explicit, record_file, annotations_file, chapter_opts=None):
    opts = parse_chapter_opts(chapter_opts or [])
    chapters = []
    has_relations = False
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if os.path.isdir(p):
            if os.path.exists(os.path.join(p, 'relations.md')):
                has_relations = True
            c = chapter_info(p, explicit, record_file, annotations_file)
            if c:
                o = opts.get(c['num'])
                if o:
                    if 'cols' in o:
                        pick = [int(x) for x in o['cols'].split(',') if x.strip().isdigit()]
                        c['columns'] = [col for n in pick for col in c['columns'] if col['num'] == n]
                    if 'display' in o:
                        c['display'] = o['display']
                        # 表格章按 md 表格行重新统计条目（chapter_info 阶段还不知道 display 标记）
                        if o['display'] == 'table' and c.get('columns'):
                            txt = read_text(os.path.join(p, c['columns'][0]['file']))
                            c['entries'] = len(MD_ENTRY.findall(txt))
                    if 'appendix' in o:
                        c['appendix'] = o['appendix'].lower() in ('1', 'true', 'yes', 'whole')
                chapters.append(c)
    totals = {
        'chapters': len(chapters),
        'entries': sum(c['entries'] for c in chapters),
        'notes': sum(c['notes'] for c in chapters),
        'images': sum(c['images'] for c in chapters),
    }
    meta = {
        'schema': 2,
        'id': std_id,
        'title': title,
        'generated': date,
        'totals': totals,
        'annotationsFile': annotations_file,
        'chapters': chapters,
    }
    if has_relations:
        meta['relationsFile'] = 'relations.md'
    pretty_id = re.sub(r'([A-Za-z])(\d)', r'\1 \2', std_id)
    lines = [
        '# 标准信息 · %s' % pretty_id,
        '',
        '> 本文件供核对工具前端快速打开目录页使用。',
        '> 前端先读本文件生成章节列表；进入某一章时，再按需读取该章的编号 md 与截图。',
        '> 栏位约定：编号 1…N 的 md 按编号从左到右显示且只读；0 号「审核记录」固定最右，可编辑；`%s` 不参与编号。' % annotations_file,
        '> 顶层 JSON 块是机器可读部分，下面的表格只是给人看的概览。',
        '',
        '```json',
        json.dumps(meta, ensure_ascii=False, indent=2),
        '```',
        '',
        '## 章节一览',
        '',
        '| 序号 | 目录 | 章节 | 条目 | 说明 | 截图 |',
        '| --- | --- | --- | ---: | ---: | ---: |',
    ]
    for i, c in enumerate(chapters, 1):
        lines.append('| %d | `%s` | %s | %d | %d | %d |' % (
            i, c['dir'], c['title'], c['entries'], c['notes'], c['images']))
    lines.append('')
    lines.append('合计：%d 章 / %d 条 / %d 条说明 / %d 张截图。' % (
        totals['chapters'], totals['entries'], totals['notes'], totals['images']))
    return '\n'.join(lines) + '\n', totals


def main():
    ap = argparse.ArgumentParser(description='生成标准信息汇总 md（schema 2，多栏）')
    ap.add_argument('--root', required=True, help='拆解目录，如 拆解/GB50174-2017')
    ap.add_argument('--id', default='', help='标准号，默认取目录名')
    ap.add_argument('--title', default='', help='标准名称，如 数据中心设计规范')
    ap.add_argument('--date', default=datetime.date.today().isoformat(), help='生成日期 YYYY-MM-DD')
    ap.add_argument('--out', default='', help='输出文件路径，默认 <root>/<id>.md')
    ap.add_argument('--stdout', action='store_true', help='只打印到 stdout，不写文件')
    ap.add_argument('--column', action='append', default=[],
                    help='显式栏目 编号:文件名:栏标题:条目级别，可重复；不给则自动扫描 N-*.md')
    ap.add_argument('--record', default='', help='0 号审核记录文件名，默认自动扫描 0-*.md')
    ap.add_argument('--annotations-file', default='annotations.md', help='标注文件名，不参与编号')
    ap.add_argument('--chapter-opt', action='append', default=[],
                    help='章级覆盖 章号:cols=1,2,display=items|whole|refs|table[,appendix=yes]，可重复；'
                         'cols 决定本章显示哪几栏及顺序，whole 整章显示，refs 引用标准章，'
                         'table 表格章（md 表格行作条目，必须在汇总 md 显式标记，不靠正文猜）')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print('目录不存在：%s' % root)
        return 2
    std_id = args.id or os.path.basename(root)
    text, totals = build(root, std_id, args.title, args.date,
                         args.column, args.record, args.annotations_file, args.chapter_opt)

    if args.stdout:
        # 走 buffer，避免 Windows 文本模式把 \n 转成 \r\n，保证与落盘内容一致。
        sys.stdout.buffer.write(text.encode('utf-8'))
        return 0
    out = args.out or os.path.join(root, std_id + '.md')
    with open(out, 'w', encoding='utf-8', newline='') as f:
        f.write(text)
    print('已生成：%s' % out)
    print('合计：%d 章 / %d 条 / %d 条说明 / %d 张截图' % (
        totals['chapters'], totals['entries'], totals['notes'], totals['images']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
