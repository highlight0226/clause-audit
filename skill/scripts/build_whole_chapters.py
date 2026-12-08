# -*- coding: utf-8 -*-
"""
build_whole_chapters.py —— GB/T 36448 普通章（整表/术语/引用）生成。

- 第1章 范围：整表（按页截图）
- 第2章 规范性引用文件：按标准拆条目（refs 模式），文字层乱码故骨架
- 第3章 术语和定义：3.1~3.5 按条款拆
- 第4章 等级 / 第5章 分类：整表
- 附录 A/B/C：整表按页截图
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CROP_ARGS = ['--footer', '770', '--x1', '560', '--dpi', '144']

# (目录名, 标题, 类型, PDF页序范围)
CHAPTERS = [
    ('01_范围', '范围', 'whole', (3, 3)),
    ('02_规范性引用文件', '规范性引用文件', 'whole', (3, 3)),
    ('03_术语和定义', '术语和定义', 'clauses', (3, 4)),
    ('04_集装箱式数据中心等级', '集装箱式数据中心等级', 'whole', (4, 4)),
    ('05_集装箱式数据中心分类', '集装箱式数据中心分类', 'whole', (4, 4)),
    ('附录A_集装箱式数据中心构成', '集装箱式数据中心构成', 'whole', (17, 17)),
    ('附录B_安装部署要求', '安装部署要求', 'whole', (18, 18)),
    ('附录C_保温层热阻计算', '保温层热阻计算', 'whole', (19, 19)),
]


def run(args):
    r = subprocess.run([str(x) for x in args], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True,
                       encoding='utf-8', errors='replace')
    if r.returncode:
        print(r.stdout[-400:])
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--root', required=True)
    args = ap.parse_args()
    work, root = args.work, args.root
    lines = os.path.join(work, 'lines_merged.json')

    for name, title, typ, (lo, hi) in CHAPTERS:
        cdir = os.path.join(root, name)
        os.makedirs(cdir, exist_ok=True)
        imgdir = os.path.join(cdir, '1-正文条目_图片')
        os.makedirs(imgdir, exist_ok=True)
        print('\n=== %s ===' % name)

        if typ == 'clauses':
            # 术语：3.1~3.5，用锚点裁图
            crop = os.path.join(work, 'crops-%s.json' % name[:2])
            nums = ['3.1', '3.2', '3.3', '3.4', '3.5']
            run([sys.executable, os.path.join(HERE, 'crop.py'),
                 '--lines', lines, '--pages', os.path.join(work, 'pages6'),
                 '--out', imgdir, '--kind', 'body', '--only', ','.join(nums),
                 '--manifest', crop] + CROP_ARGS)
            run([sys.executable, os.path.join(HERE, 'build_skeleton.py'),
                 '--lines', lines, '--crops', crop, '--out', cdir,
                 '--file', '1-正文条目.md', '--only', ','.join(nums),
                 '--title', 'GB/T 36448-2018 · ' + title])
        else:
            # 整表：按页切整页截图，md 每页一条
            from PIL import Image
            entries = []
            for p in range(lo, hi + 1):
                src = os.path.join(work, 'pages6', 'page-%04d.png' % (p + 1))
                if not os.path.exists(src):
                    continue
                im = Image.open(src)
                w, h = im.size
                s = 144 / 72.0
                box = (int(36 * s), int(44 * s), int(560 * s), int(770 * s))
                out = os.path.join(imgdir, 'p%d.png' % (p + 1))
                im.crop(box).save(out)
                entries.append({'id': 'p%d' % (p + 1), 'page': p + 1})
            md = ['# GB/T 36448-2018 · ' + title, '',
                  '> 文字层不可识别，条款原文以截图为准', '',
                  '## 整表', '']
            for e in entries:
                md += ['### %s' % e['id'], '',
                       '原文截图：[p%d](1-正文条目_图片/p%d.png)（PDF 第 %d 页）' %
                       (e['page'], e['page'], e['page']), '']
            open(os.path.join(cdir, '1-正文条目.md'), 'w',
                 encoding='utf-8', newline='\n').write('\n'.join(md))
            rec = ['# 审核记录 · ' + title, '']
            for e in entries:
                rec += ['## %s' % e['id'], '', '**结论**：待核实', '']
            open(os.path.join(cdir, '0-审核记录.md'), 'w',
                 encoding='utf-8', newline='\n').write('\n'.join(rec))
            print('整表 %d 页' % len(entries))
    print('\n完成')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
