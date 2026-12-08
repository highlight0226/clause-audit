# -*- coding: utf-8 -*-
"""
batch_gbt.py —— GB/T 36448 批量拆解驱动（CID 乱码 PDF 的骨架模式）。

负责：
  1. 修正 OCR 错号锚点
  2. 为 6/7 章各组合并章裁图（两栏各自图片目录）
  3. 生成骨架 md（截图为准）+ 审核记录
  4. 生成 relations.md

用法：
  python batch_gbt.py --work D:/.../.tmp/gbt \
      --root D:/.../拆解/GBT36448-2018 --dry-run
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# OCR 错号勘误：错误编号 → 正确编号
FIX = {
    '6.5.11': '6.5.1',
    '6.10.21': '6.10.2',
    '6.10.41': '6.10.4',
    '6.10.52': '6.10.5',
    '6.10.62': '6.10.6',
}

# 11 个合并章：(目录名, 章标题, 第一栏前缀, 第二栏前缀, 第二栏类型)
# 第二栏类型 'same' = 数字条款直接对齐；'letter' = 字母列项映射到第一栏编号
# 'letter-both' = 两栏都用字母列项，第一栏用自身编号、第二栏换章号
GROUPS = [
    ('06.01_总体要求',      '总体要求',       '6.1',  '7.1',  'same'),
    ('06.02_集装箱箱体要求', '集装箱箱体要求',  '6.2',  '7.2',  'letter-both'),
    ('06.03_制冷要求',      '制冷要求',       '6.3',  '7.3',  'letter'),
    ('06.04_使用场地与环境要求', '使用场地与环境要求', '6.4', '7.4', 'letter-both'),
    ('06.05_供配电要求',    '供配电要求',     '6.5',  '7.5',  'letter'),
    ('06.06_防雷与接地要求', '防雷与接地要求',  '6.6',  '7.6',  'letter'),
    ('06.07_综合布线要求',  '综合布线要求',   '6.7',  '7.7',  'same'),
    ('06.08_综合监控系统要求', '综合监控系统要求', '6.8', '7.8', 'same'),
    ('06.09_消防要求',      '消防要求',       '6.9',  '7.9',  'letter'),
    ('06.10_总装要求',      '总装要求',       '6.10', '7.10', 'letter'),
    ('06.11_运输要求',      '运输要求',       '6.11', '',     'none'),
]

# 版式参数
CROP_ARGS = ['--footer', '770', '--x1', '560', '--dpi', '144']


def run(args):
    print(' '.join(str(x) for x in args))
    return subprocess.run([str(x) for x in args], check=False,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace')


def fix_lines(src, dst):
    data = json.load(open(src, encoding='utf-8'))
    for a in data['anchors']:
        if a['num'] in FIX:
            a['num'] = FIX[a['num']]
    json.dump(data, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--root', required=True)
    ap.add_argument('--pdf-dir', required=True, help='原文 PDF 所在目录（必须用相对文件名渲染）')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    work, root = args.work, args.root
    lines_fixed = os.path.join(work, 'lines_fixed.json')
    src_lines = os.path.join(work, 'lines_patched.json')
    if not os.path.exists(src_lines):
        src_lines = os.path.join(work, 'lines.json')
    data = fix_lines(src_lines, lines_fixed)
    # 合并所有字母列项锚点
    letter_anchors = []
    for sub in ('ch6letters', 'ch7letters', 'letters2'):
        d = os.path.join(work, sub)
        if os.path.isdir(d):
            import glob
            for f in glob.glob(os.path.join(d, '*-letter-anchors.json')):
                letter_anchors += json.load(open(f, encoding='utf-8'))
    all_anchors = data['anchors'] + letter_anchors
    merged = dict(data)
    merged['anchors'] = all_anchors
    merged_path = os.path.join(work, 'lines_merged.json')
    json.dump(merged, open(merged_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    import glob
    letter_map = {}
    # 基础映射：7.3/7.5/7.6/7.9/7.10/7.4.2 等显式引用
    p = os.path.join(work, 'letters2', 'all-map.json')
    if os.path.exists(p):
        letter_map.update(json.load(open(p, encoding='utf-8')))
    # 7.2.x / 7.4.1 的字母列项：按字母对应换章号（7.2.1.a → 6.2.1.a）
    for f in glob.glob(os.path.join(work, 'ch7letters', '*-letter-map.json')):
        d = json.load(open(f, encoding='utf-8'))
        for src in d:
            if src.startswith('7.2.') or src.startswith('7.4.1.'):
                letter_map[src] = src.replace('7.', '6.', 1)
    map_path = os.path.join(work, 'letter_map_merged.json')
    json.dump(letter_map, open(map_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    for name, title, p6, p7, typ in GROUPS:
        cdir = os.path.join(root, name)
        print('\n=== %s ===' % name)
        if args.dry_run:
            print('  (dry-run)')
            continue
        os.makedirs(cdir, exist_ok=True)
        # 不批量删除旧图（会触发安全阈值）；多余旧图由 verify 报孤儿提示，
        # 不影响数据正确性。crop 输出的同名图会直接覆盖。
        # 第一栏：6.x 数字条款（含可能的字母列项）
        crop1 = os.path.join(work, 'crops-%s-1.json' % p6.replace('.', '_'))
        out1 = os.path.join(cdir, '1-要求_图片')
        if typ == 'letter-both':
            nums1 = [a['num'] for a in letter_anchors if a['num'].startswith(p6 + '.')]
            # 加上没有字母列项的叶子数字条款（如 6.4.2.1～.4）
            leaf_num = [a['num'] for a in data['anchors']
                        if a['kind'] == 'body' and a['num'].startswith(p6 + '.')
                        and not any((x['num'].startswith(a['num'] + '.') or
                                     x['num'].startswith(a['num'] + '_'))
                                    for x in letter_anchors)]
            nums1 += leaf_num
        else:
            nums1 = [a['num'] for a in all_anchors
                     if a['kind'] == 'body' and (a['num'].startswith(p6 + '.') or a['num'] == p6)]
        if nums1:
            r = run([sys.executable, os.path.join(HERE, 'crop.py'),
                     '--lines', merged_path, '--pages', os.path.join(work, 'pages6'),
                     '--out', out1, '--kind', 'body',
                     '--only', ','.join(nums1), '--manifest', crop1] + CROP_ARGS)
            if r.returncode:
                print(r.stdout[-500:])
        # 第二栏
        if p7:
            crop2 = os.path.join(work, 'crops-%s-2.json' % p7.replace('.', '_'))
            out2 = os.path.join(cdir, '2-测试_图片')
            if typ in ('letter', 'letter-both'):
                nums2 = [a['num'] for a in letter_anchors if a['num'].startswith(p7 + '.')]
                mflag = ['--letter-map', map_path, '--map-chapter', '7:6']
            elif typ == 'mixed':
                nums2 = [a['num'] for a in all_anchors
                         if a['kind'] == 'body' and a['num'].startswith(p7 + '.')]
                nums2 += [a['num'] for a in letter_anchors if a['num'].startswith(p7 + '.')]
                mflag = ['--letter-map', map_path, '--map-chapter', '7:6']
            else:
                nums2 = [a['num'] for a in all_anchors
                         if a['kind'] == 'body' and (a['num'].startswith(p7 + '.') or a['num'] == p7)]
                mflag = ['--map-chapter', '7:6']
            if nums2:
                r = run([sys.executable, os.path.join(HERE, 'crop.py'),
                         '--lines', merged_path, '--pages', os.path.join(work, 'pages6'),
                         '--out', out2, '--kind', 'body',
                         '--only', ','.join(nums2), '--manifest', crop2] + CROP_ARGS)
                if r.returncode:
                    print(r.stdout[-500:])
            # 骨架 md（第一栏）
            run([sys.executable, os.path.join(HERE, 'build_skeleton.py'),
                 '--lines', merged_path, '--crops', crop1, '--out', cdir,
                 '--file', '1-要求.md', '--only', ','.join(nums1),
                 '--title', 'GB/T 36448-2018 · %s' % title])
            # 骨架 md（第二栏，映射编号）
            run([sys.executable, os.path.join(HERE, 'build_skeleton.py'),
                 '--lines', merged_path, '--crops', crop2, '--out', cdir,
                 '--file', '2-测试.md', '--only', ','.join(nums2), '--no-record',
                 '--title', 'GB/T 36448-2018 · %s 测试' % title] + mflag)
        else:
            crop1 = os.path.join(work, 'crops-%s-1.json' % p6.replace('.', '_'))
            run([sys.executable, os.path.join(HERE, 'build_skeleton.py'),
                 '--lines', merged_path, '--crops', crop1, '--out', cdir,
                 '--file', '1-要求.md', '--only', ','.join(nums1),
                 '--title', 'GB/T 36448-2018 · %s' % title])
    print('\n完成')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
