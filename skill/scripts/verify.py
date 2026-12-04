# -*- coding: utf-8 -*-
"""
verify.py —— 拆解结果自检

检查项：
  1. md 里的相对链接是否都存在（图片）
  2. 截图目录里是否有没被任何 md 引用的孤儿图
  3. 正文条数与 核对记录.md 的条目数是否一致
  4. 核对记录的结论值是否只出现 符合/不符合/不适用/待核实
  5. 每个条目是否都挂了截图（缺图只告警，不算错误）

用法：
  python verify.py --root "标准文件与拆解/拆解/GB50174-2017" [--strict]
"""
import argparse
import os
import re
import sys

STATUS = re.compile(r'\*\*结论\*\*\s*[：:]\s*(\S+)')
LINK = re.compile(r'\]\(([^)]+\.(?:png|jpg|jpeg))\)')
HEAD = re.compile(r'^###\s+(\S+)', re.M)
REC_HEAD = re.compile(r'^##\s+(\S+)\s*$', re.M)


def check_chapter(cdir):
    errs, warns = [], []
    body = os.path.join(cdir, '正文条目.md')
    appx = os.path.join(cdir, '附录A条目.md')
    src = body if os.path.exists(body) else appx
    if not src:
        return ['缺正文条目.md / 附录A条目.md'], []

    text = open(src, encoding='utf-8').read()
    # 图片可能被正文、说明两处引用，合并统计
    all_text = text
    for extra in ('条文说明.md',):
        p2 = os.path.join(cdir, extra)
        if os.path.exists(p2):
            all_text += '\n' + open(p2, encoding='utf-8').read()
    links = LINK.findall(all_text)
    missing = [l for l in links if not os.path.exists(os.path.join(cdir, l))]
    if missing:
        errs.append('失效链接 %d 个：%s' % (len(missing), ', '.join(missing[:3])))

    used = set(os.path.basename(l) for l in links)
    orphans = []
    for sub in ('条文截图', '条文说明', '附录A表格'):
        d = os.path.join(cdir, sub)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn.lower().endswith(('.png', '.jpg')) and fn not in used:
                orphans.append(sub + '/' + fn)
    if orphans:
        warns.append('孤儿图 %d 张：%s' % (len(orphans), ', '.join(orphans[:3])))

    if src == appx:
        ids = [x.strip() for x in re.findall(r'(?m)^##\s+(.+?)\s*$', text)]
    else:
        ids = HEAD.findall(text)
    if not ids:
        errs.append('没解析到任何条目（正文 ### 或附录 ##）')

    rec_path = os.path.join(cdir, '核对记录.md')
    if os.path.exists(rec_path):
        rtext = open(rec_path, encoding='utf-8').read()
        rids = REC_HEAD.findall(rtext)
        done = set(ids) & set(rids)
        if ids and len(done) < len(ids):
            warns.append('记录缺 %d 条：%s' % (len(ids) - len(done),
                                              ', '.join(sorted(set(ids) - set(rids))[:5])))
        bad = [v for v in STATUS.findall(rtext) if v not in ('符合', '不符合', '不适用', '待核实')]
        if bad:
            errs.append('非法结论值：%s' % ', '.join(sorted(set(bad))))

    no_img = [] if src == appx else [i for i in ids if not any(i in l for l in links)]
    if no_img:
        warns.append('%d 条没有截图：%s' % (len(no_img), ', '.join(no_img[:5])))
    return errs, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--strict', action='store_true', help='有告警也返回非 0')
    args = ap.parse_args()

    if not os.path.isdir(args.root):
        print('目录不存在：%s' % args.root)
        return 2

    total_err = total_warn = 0
    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir) or not re.match(r'^\d{2}_', name):
            continue
        errs, warns = check_chapter(cdir)
        total_err += len(errs)
        total_warn += len(warns)
        flag = 'ERR ' if errs else ('WARN' if warns else ' OK ')
        print('[%s] %s' % (flag, name))
        for e in errs:
            print('       错误：' + e)
        for w in warns:
            print('       提示：' + w)

    print('\n合计：错误 %d，提示 %d' % (total_err, total_warn))
    if total_err or (args.strict and total_warn):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
