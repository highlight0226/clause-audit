# -*- coding: utf-8 -*-
"""build_catalog.py —— 生成「拆解/标准目录.md」（已拆解规范汇总，供核对工具读取名称与统计）。

扫描拆解目录下每个 <标准号>/<标准号>.md 的顶层 JSON 块，抽取
id / title / totals(chapters,entries,notes,images) / generated，汇总成一个 md：
  - 顶层机器可读 JSON（schema 1，standards[]）
  - 下面跟一张人读表格

核对工具选「拆解」上级目录时会读标准目录.md，拿中文名显示在下拉与首页标准卡片。

用法：
  python build_catalog.py --root "标准文件与拆解/拆解"
  python build_catalog.py --root "标准文件与拆解/拆解" --out "标准文件与拆解/拆解/标准目录.md"
  python build_catalog.py --root "标准文件与拆解/拆解" --stdout
"""
import argparse
import json
import os
import re
import sys
from datetime import date

BLOCK = re.compile(r'```json\s*([\s\S]*?)\s*```')
CATALOG_NAME = '标准目录.md'


def read_meta(path):
    with open(path, encoding='utf-8') as f:
        s = f.read()
    m = BLOCK.search(s)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:
        return None


def build(root):
    items = []
    for name in sorted(os.listdir(root)):
        sub = os.path.join(root, name)
        if not os.path.isdir(sub):
            continue
        manifest = os.path.join(sub, name + '.md')
        if not os.path.isfile(manifest):
            continue
        meta = read_meta(manifest)
        if not meta:
            continue
        t = meta.get('totals', {})
        items.append({
            'id': meta.get('id') or name,
            'title': meta.get('title') or name,
            'chapters': t.get('chapters', 0),
            'entries': t.get('entries', 0),
            'notes': t.get('notes', 0),
            'images': t.get('images', 0),
            'generated': meta.get('generated', ''),
        })
    catalog = {'schema': 1, 'generated': date.today().isoformat(), 'standards': items}
    lines = [
        '# 已拆解标准目录', '',
        '> 本文件由 skill/scripts/build_catalog.py 自动生成，供核对工具读取标准名称与统计。',
        '> 拆解目录只留最终产物；新增/更新标准后重跑本脚本。', '',
        '```json', json.dumps(catalog, ensure_ascii=False, indent=2), '```', '',
        '| 标准号 | 名称 | 章数 | 条目 | 说明 | 截图 | 生成日期 |',
        '|---|---|---:|---:|---:|---:|---|',
    ]
    for x in items:
        lines.append('| %s | %s | %d | %d | %d | %d | %s |' % (
            x['id'], x['title'], x['chapters'], x['entries'],
            x['notes'], x['images'], x['generated']))
    lines.append('')
    return '\n'.join(lines), len(items)


def main():
    ap = argparse.ArgumentParser(description='生成拆解/标准目录.md')
    ap.add_argument('--root', required=True, help='拆解根目录（其下每个子目录是一个标准）')
    ap.add_argument('--out', help='输出文件（默认 <root>/标准目录.md）')
    ap.add_argument('--stdout', action='store_true', help='只打印到 stdout，不写文件')
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    if not os.path.isdir(root):
        print('目录不存在：' + root, file=sys.stderr)
        sys.exit(1)
    text, n = build(root)
    if a.stdout:
        sys.stdout.buffer.write(text.encode('utf-8'))
        return
    out = os.path.abspath(a.out) if a.out else os.path.join(root, CATALOG_NAME)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print('已生成 %s：%d 个标准' % (out, n))


if __name__ == '__main__':
    main()
