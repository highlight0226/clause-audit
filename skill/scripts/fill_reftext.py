# -*- coding: utf-8 -*-
"""
fill_reftext.py —— 把公开电子版文字填入骨架 md 作为「参考文字」。

PDF 文字层无中文（中文为矢量轮廓），骨架 md 只有条款号+截图。
本脚本把公开电子版文字按条款号填入，明确标注「参考文字·以截图为准」，
不改截图、不替原文猜字：OCR 错字原样保留，核对时以截图为准。

用法：
  python fill_reftext.py --root 拆解/GBT36448-2018 --text work/public_text.json
"""
import argparse
import json
import os
import re

HEAD = re.compile(r'^(#{2,4})\s+(\S+)\s*$')
NOTE = '> 参考文字来自公开电子版，**已改正明显 OCR 错字，仍以截图为准**'

# 明显 OCR 错字修正表（只改能从截图/文义确证的，不确定的保留原文）
FIXES = [
    ('并有穴余', '并有冗余'),                    # 截图确证
    ('焦装箱', '集装箱'),                        # 文义确证
    ('AB C三级', 'A、B、C三级'),                  # 对应 6.5.2
    ('配由参数', '配电参数'),                    # 文义确证
    ('5001x', '500lx'),                         # lx 照度单位
    ('501x', '50lx'),                           # lx 照度单位
    ('一40℃', '-40℃'),                          # 负号误认
    ('的水平距离应不小于1', '的水平距离应不小于1.5m'),  # 截图确证
]


def fix_ocr(text):
    for a, b in FIXES:
        text = text.replace(a, b)
    return text


def fill(path, textmap, col_files):
    if not os.path.exists(path):
        return 0, 0
    src = open(path, encoding='utf-8').read()
    lines = src.split('\n')
    # 清除旧的参考文字行与旧说明行（幂等重跑）
    lines = [x for x in lines
             if not x.startswith('参考文字：')
             and not x.startswith('> 参考文字来自公开电子版')]
    src = '\n'.join(lines)
    # 找到 note 行：若不存在则在标题下插入
    out, i, filled = [], 0, 0
    while i < len(lines):
        out.append(lines[i])
        if lines[i].startswith('# ') and i + 1 < len(lines) and NOTE not in src:
            out.append('')
            out.append(NOTE)
        i += 1
    lines = out
    # 逐条填充：在 ### <id> 后、截图行前插入参考文字
    out, i = [], 0
    total = 0
    while i < len(lines):
        out.append(lines[i])
        m = HEAD.match(lines[i])
        if not m or m.group(1) != '###':
            i += 1
            continue
        eid = m.group(2)
        # 收集该条目到下一个标题之间的行
        j = i + 1
        while j < len(lines) and not HEAD.match(lines[j]):
            j += 1
        block = lines[i + 1:j]
        if eid in textmap and not any('参考文字：' in x for x in block):
            # 在截图行前插入
            pos = next((k for k, x in enumerate(block) if x.startswith('原文截图：')), len(block))
            txt = fix_ocr(textmap[eid])
            block.insert(pos, '参考文字：' + txt)
            block.insert(pos + 1, '')
            filled += 1
        out.extend(block)
        i = j
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(out))
    return filled, len(textmap)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--text', required=True)
    args = ap.parse_args()
    textmap = json.load(open(args.text, encoding='utf-8'))
    total_filled = 0
    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir):
            continue
        # 只填第一栏（要求）；第二栏虽用同一编号对齐，但内容是「测试方法」，
        # 填要求文字会误导，待有第7章参考文字后再单独填。
        for fn in ('1-要求.md', '1-正文条目.md'):
            p = os.path.join(cdir, fn)
            if not os.path.exists(p):
                continue
            f, _ = fill(p, textmap, fn)
            if f:
                print('%-28s %-14s 填入 %d 条' % (name, fn, f))
                total_filled += f
    print('共填入 %d 条参考文字' % total_filled)


if __name__ == '__main__':
    main()
