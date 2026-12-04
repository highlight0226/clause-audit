# -*- coding: utf-8 -*-
"""
build_index.py —— 生成标准信息汇总 md（供核对工具秒开目录页）

扫描拆解目录，按章统计条目/说明/截图，输出 <标准号>.md：
  - 顶层 ```json 块是机器可读部分（核对工具前端只读它生成目录页）
  - 下面的人类可读表格只是概览

统计口径（与 verify.py 及现有 GB50174-2017.md 一致）：
  - entries：正文条目.md 里的 ### 条数；附录A条目.md 用 ## 条数
  - notes：条文说明.md 里的 ### 条数
  - images：该章所有子目录里的 png/jpg/jpeg 文件数之和
             （条文截图/ + 条文说明/ + 附录A表格/）
  - imageDir：优先 条文截图/；没有则取第一个含图片的目录（如 附录A表格/）

用法：
  python build_index.py --root "拆解/GB50174-2017" --title "数据中心设计规范" --date 2026-12-04
  python build_index.py --root "拆解/GB50174-2017" --stdout     # 只预览，不写文件
"""
import argparse
import datetime
import json
import os
import re
import sys

IMG_EXT = ('.png', '.jpg', '.jpeg')
CH_DIR = re.compile(r'^(\d{2})_(.+)$')
ENTRY = re.compile(r'(?m)^###\s+')
APPX_ENTRY = re.compile(r'(?m)^##\s+')


def read_text(path):
    # 用 isfile：空字符串 join 出来是目录自身，exists() 为真但 open 会失败。
    return open(path, encoding='utf-8').read() if path and os.path.isfile(path) else ''


def count_images(cdir):
    n = 0
    for name in sorted(os.listdir(cdir)):
        p = os.path.join(cdir, name)
        if os.path.isdir(p) and not name.startswith('.'):
            n += len([f for f in os.listdir(p) if f.lower().endswith(IMG_EXT)])
    return n


def pick_image_dir(cdir):
    if os.path.isdir(os.path.join(cdir, '条文截图')):
        return '条文截图/'
    for name in sorted(os.listdir(cdir)):
        p = os.path.join(cdir, name)
        if os.path.isdir(p) and not name.startswith('.'):
            if any(f.lower().endswith(IMG_EXT) for f in os.listdir(p)):
                return name + '/'
    return ''


def chapter_info(cdir):
    name = os.path.basename(cdir)
    m = CH_DIR.match(name)
    if not m:
        return None
    num, raw = m.group(1), m.group(2)
    title = raw.replace('_', ' ')
    title = re.sub(r'附录\s*A', '附录 A', title)
    body = ''
    if os.path.exists(os.path.join(cdir, '正文条目.md')):
        body = '正文条目.md'
    elif os.path.exists(os.path.join(cdir, '附录A条目.md')):
        body = '附录A条目.md'
    note = '条文说明.md' if os.path.exists(os.path.join(cdir, '条文说明.md')) else ''
    record = '核对记录.md' if os.path.exists(os.path.join(cdir, '核对记录.md')) else '核对记录.md'
    btxt = read_text(os.path.join(cdir, body))
    ntxt = read_text(os.path.join(cdir, note))
    entries = len(APPX_ENTRY.findall(btxt)) if body.startswith('附录') else len(ENTRY.findall(btxt))
    return {
        'dir': name,
        'num': str(int(num)),
        'title': title,
        'entries': entries,
        'notes': len(ENTRY.findall(ntxt)),
        'images': count_images(cdir),
        'body': body,
        'note': note,
        'record': record,
        'imageDir': pick_image_dir(cdir),
    }


def build(root, std_id, title, date):
    chapters = []
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if os.path.isdir(p):
            c = chapter_info(p)
            if c:
                chapters.append(c)
    totals = {
        'chapters': len(chapters),
        'entries': sum(c['entries'] for c in chapters),
        'notes': sum(c['notes'] for c in chapters),
        'images': sum(c['images'] for c in chapters),
    }
    meta = {
        'schema': 1,
        'id': std_id,
        'title': title,
        'generated': date,
        'totals': totals,
        'chapters': chapters,
    }
    pretty_id = re.sub(r'([A-Za-z])(\d)', r'\1 \2', std_id)
    lines = [
        '# 标准信息 · %s' % pretty_id,
        '',
        '> 本文件供核对工具前端快速打开目录页使用。',
        '> 前端先读本文件生成章节列表；进入某一章时，再按需读取该章的 `正文条目.md` / `条文说明.md` / `核对记录.md` 与截图。',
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
    ap = argparse.ArgumentParser(description='生成标准信息汇总 md（供核对工具秒开目录页）')
    ap.add_argument('--root', required=True, help='拆解目录，如 拆解/GB50174-2017')
    ap.add_argument('--id', default='', help='标准号，默认取目录名')
    ap.add_argument('--title', default='', help='标准名称，如 数据中心设计规范')
    ap.add_argument('--date', default=datetime.date.today().isoformat(), help='生成日期 YYYY-MM-DD')
    ap.add_argument('--out', default='', help='输出文件路径，默认 <root>/<id>.md')
    ap.add_argument('--stdout', action='store_true', help='只打印到 stdout，不写文件')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print('目录不存在：%s' % root)
        return 2
    std_id = args.id or os.path.basename(root)
    text, totals = build(root, std_id, args.title, args.date)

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
