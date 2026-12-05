#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把章节目录里的截图目录改成「<栏号>-<栏文件名主干>_图片」的形式。

旧约定：条文截图/、条文说明/、附录A表格/ 等按内容命名的目录，章级只有一个 imageDir。
新约定：每栏一个目录，名字与编号 md 一一对应，如 1-正文条目_图片/、2-条文说明_图片/。

做的事：
  1. 按每栏 md 里图片链接的实际前缀，推断该栏当前的目录名；
  2. 把目录重命名成新名字（同名冲突则报错，不覆盖）；
  3. 把该栏 md 里的链接前缀批量替换；
  4. 同步汇总 md 的 imageDir（章级 + 每栏 columns[].imageDir）；
  5. 同步 check.md 里 images[].items[].path 的前缀（校对图片/ 暂存路径不动）。

用法：
  python migrate_imgdir.py --root <标准目录> [--index <汇总md>] [--dry-run]

注意：只改目录名与 md 里的链接，不动图片文件本身；校对图片/ 作为暂存区保持原名。
"""
import argparse
import json
import os
import re
import sys

IMG_EXT = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp')
COL_FILE = re.compile(r'^(\d+)-(.+)\.md$')
CH_DIR = re.compile(r'^(\d+)_(.+)$')
LINK = re.compile(r'\]\(([^)]+)/([^)/]+)\)')
PROOF_DIR = '校对图片'


def read_text(path):
    if not path or not os.path.isfile(path):
        return ''
    with open(path, 'r', encoding='utf-8', newline='') as f:
        return f.read()


def write_text(path, text):
    """按原文件的换行风格写回，避免把 CRLF 改成 LF。"""
    with open(path, 'rb') as f:
        raw = f.read()
    crlf = b'\r\n' in raw
    if crlf:
        text = text.replace('\r\n', '\n').replace('\n', '\r\n')
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def find_columns(cdir):
    """扫章节里的编号 md，返回 [(num, file, stem)]，num != 0。"""
    cols = []
    for name in sorted(os.listdir(cdir)):
        m = COL_FILE.match(name)
        if not m or int(m.group(1)) == 0:
            continue
        cols.append((int(m.group(1)), name, m.group(2)))
    cols.sort()
    return cols


def link_prefixes(text):
    """返回该 md 里所有图片链接的目录前缀（排除暂存目录）。"""
    seen = []
    for m in LINK.finditer(text):
        pre = m.group(1)
        if pre == PROOF_DIR or pre.startswith(PROOF_DIR + '/'):
            continue
        if not m.group(2).lower().endswith(IMG_EXT):
            continue
        if pre not in seen:
            seen.append(pre)
    return seen


def plan_chapter(cdir):
    """返回 [(old_dir, new_dir, md_file)] 与问题列表。"""
    steps, issues = [], []
    for num, fname, stem in find_columns(cdir):
        text = read_text(os.path.join(cdir, fname))
        pres = link_prefixes(text)
        new_dir = fname[:-3] + '_图片'      # 保留栏号前缀：1-正文条目_图片
        if not pres:
            continue
        if len(pres) > 1:
            issues.append('%s 的 %s 引用了多个图片目录：%s（需人工确认）'
                          % (os.path.basename(cdir), fname, ', '.join(pres)))
            continue
        old_dir = pres[0]
        if '/' in old_dir:
            issues.append('%s 的 %s 图片在子目录 %s 里（需人工确认）'
                          % (os.path.basename(cdir), fname, old_dir))
            continue
        if old_dir == new_dir:
            continue
        if not os.path.isdir(os.path.join(cdir, old_dir)):
            issues.append('%s 的 %s 引用了 %s，但目录不存在'
                          % (os.path.basename(cdir), fname, old_dir))
            continue
        if os.path.isdir(os.path.join(cdir, new_dir)):
            issues.append('%s 里已存在 %s，与 %s 冲突（需人工处理）'
                          % (os.path.basename(cdir), new_dir, old_dir))
            continue
        steps.append((old_dir, new_dir, fname))
    return steps, issues


def migrate_chapter(cdir, dry):
    steps, issues = plan_chapter(cdir)
    name = os.path.basename(cdir)
    for old, new, fname in steps:
        print('  %s: %s/ -> %s/  (%s)' % (name, old, new, fname))
        if dry:
            continue
        os.rename(os.path.join(cdir, old), os.path.join(cdir, new))
        p = os.path.join(cdir, fname)
        text = read_text(p)
        write_text(p, text.replace('](%s/' % old, '](%s/' % new))
    for msg in issues:
        print('  ! ' + msg)
    return steps, issues


def migrate_check(cdir, mapping, dry):
    """把 check.md 里 items[].path 的旧前缀换成新前缀。"""
    p = os.path.join(cdir, 'check.md')
    if not os.path.isfile(p):
        return
    text = read_text(p)
    m = re.search(r'(?:^|\n)\s*```json\s*\n([\s\S]*?)\n```', text)
    if not m:
        return
    try:
        data = json.loads(m.group(1))
    except Exception:
        print('  ! %s 的 check.md JSON 无法解析，跳过' % os.path.basename(cdir))
        return
    changed = False
    for rec in data.get('images') or []:
        for it in rec.get('items') or []:
            path = it.get('path') or ''
            if '/' not in path:
                continue
            pre, rest = path.split('/', 1)
            if pre in mapping:
                it['path'] = mapping[pre] + '/' + rest
                changed = True
    if not changed:
        return
    print('  %s: check.md 的图片路径已同步' % os.path.basename(cdir))
    if dry:
        return
    block = json.dumps(data, ensure_ascii=False, indent=2)
    write_text(p, text[:m.start(1)] + block + text[m.end(1):])


def migrate_index(index_path, plan_map, dry):
    """同步汇总 md：章级 imageDir + 每栏 columns[].imageDir。

    plan_map: {章目录名: {栏号: 新目录名（不带斜杠）}}，由迁移计划提供，
    这样试运行时也能算出正确结果，不依赖目录是否已经改名。
    """
    if not os.path.isfile(index_path):
        print('  ! 找不到汇总 md：%s' % index_path)
        return
    text = read_text(index_path)
    m = re.search(r'(?:^|\n)\s*```json\s*\n([\s\S]*?)\n```', text)
    if not m:
        print('  ! 汇总 md 里没有 JSON 块')
        return
    data = json.loads(m.group(1))
    changed = False
    for ch in data.get('chapters') or []:
        names = plan_map.get(ch.get('dir') or '')
        if not names:
            continue
        for col in ch.get('columns') or []:
            nd = names.get(int(col.get('num') or 0))
            if nd and col.get('imageDir') != nd + '/':
                col['imageDir'] = nd + '/'
                changed = True
        first = names[min(names)] + '/'
        if ch.get('imageDir') != first:
            ch['imageDir'] = first
            changed = True
    if not changed:
        print('  汇总 md 无需更新')
        return
    print('  汇总 md：imageDir 已按栏更新')
    if dry:
        return
    block = json.dumps(data, ensure_ascii=False, indent=2)
    write_text(index_path, text[:m.start(1)] + block + text[m.end(1):])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True, help='标准目录，如 拆解/GB50174-2017')
    ap.add_argument('--index', default='', help='汇总 md 路径，默认 <root>/<标准号>.md')
    ap.add_argument('--dry-run', action='store_true', help='只打印计划，不落盘')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print('目录不存在：%s' % root)
        return 1
    index = args.index or os.path.join(root, os.path.basename(root.rstrip('\\/')) + '.md')

    print('== %s =%s' % ('试运行（不落盘）' if args.dry_run else '开始迁移', ''))
    total, problems, plan_map = 0, 0, {}
    for name in sorted(os.listdir(root)):
        cdir = os.path.join(root, name)
        if not os.path.isdir(cdir) or not CH_DIR.match(name):
            continue
        steps, issues = migrate_chapter(cdir, args.dry_run)
        if steps:
            plan_map[name] = {int(COL_FILE.match(f).group(1)): new for _, new, f in steps}
            mapping = {old: new for old, new, _ in steps}
            migrate_check(cdir, mapping, args.dry_run)
        total += len(steps)
        problems += len(issues)

    migrate_index(index, plan_map, args.dry_run)
    print('\n共 %d 个目录%s，%d 个问题' % (total, '待迁移' if args.dry_run else '已迁移', problems))
    return 0 if problems == 0 else 2


if __name__ == '__main__':
    sys.exit(main())
