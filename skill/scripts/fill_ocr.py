# -*- coding: utf-8 -*-
"""
fill_ocr.py —— 把 OCR 提取的文字填入 md 正文行（自动填字）。

与 fill_reftext.py 的区别：
  - fill_reftext.py 填「参考文字：」行，明确定位参考、以截图为准；
  - fill_ocr.py 把 OCR 文字作为**正文内容**填入（占位正文），用于文字层乱码时
    替代文字层 / 正确率高时预校正。仍保留截图行与「以截图为准」标注，
    校对模式可逐条修正（check.md 覆盖层接受后才写回正文）。

填入位置：### <编号> 之后、原文截图行之前；幂等重跑（先清旧 OCR 正文）。
正文为纯文本，不加任何行内标记；靠文件头的说明行识别这是 OCR 填入的文件，
重跑时清除「编号行后、截图行前」的正文段再重填。以截图为准的提醒放在文件头。

用法：
  python fill_ocr.py --root 拆解/GBT36448-2018 --text work/ocr_text.json \
      [--columns 1] [--map work/id_map.json] [--dry-run]
"""
import argparse
import json
import os
import re

HEAD = re.compile(r'^(#{2,4})\s+(\S+)')
NOTE = '> 正文由 OCR 自动填字，**尚未逐条核对，以截图为准**；校对模式可逐条修正'


def fill(path, textmap, idmap):
    if not os.path.exists(path):
        return 0
    src = open(path, encoding='utf-8').read()
    lines = src.split('\n')
    was_ocr = NOTE in src   # 文件头有说明 = 这是 OCR 填入的文件，重跑要先清旧正文

    # 文件头加说明（幂等）
    if not was_ocr and any(k in textmap for k in textmap):
        for i, ln in enumerate(lines):
            if ln.startswith('# '):
                lines.insert(i + 1, '')
                lines.insert(i + 2, NOTE)
                break

    # 逐条处理：清掉「编号行后、截图行前」的旧正文段，再插入新正文
    out, i, filled = [], 0, 0
    while i < len(lines):
        out.append(lines[i])
        m = HEAD.match(lines[i])
        if not m or m.group(1) != '###':
            i += 1
            continue
        eid = m.group(2)
        key = idmap.get(eid, eid)
        j = i + 1
        while j < len(lines) and not HEAD.match(lines[j]):
            j += 1
        block = lines[i + 1:j]

        # 定位截图行；清除其前的正文段（保守：只删非空且不是截图/元信息的连续段）
        shot = next((k for k, x in enumerate(block) if x.startswith('原文截图：')), len(block))
        if was_ocr and shot > 0:
            # 从后往前删掉截图行之前的所有非空文本段（OCR 正文），保留空行结构由后续重建
            newblock = []
            for x in block[:shot]:
                if x.startswith('<!-- OCR -->'):
                    continue   # 旧版标记行（兼容：首次去掉标记时重跑会清掉）
                if x.strip() and not x.startswith('>') and not x.startswith('<!--'):
                    continue   # 旧 OCR 正文（纯文本）
                newblock.append(x)
            block = newblock + block[shot:]
            # 去掉 block 开头因清正文残留的多余空行
            while block and not block[0].strip():
                block.pop(0)

        if key in textmap and textmap[key].strip():
            shot = next((k for k, x in enumerate(block) if x.startswith('原文截图：')), len(block))
            text = textmap[key].strip()
            # 去掉正文开头重复的条款号（"6.10.1\n正文" 或 "6.3.1 正文"）；列项标记 a）保留
            first, sep, rest = text.partition('\n')
            if sep and re.fullmatch(re.escape(key), first.strip()):
                text = rest.strip()
            else:
                mnum = re.match(r'^' + re.escape(key) + r'\s+(.+)$', text, re.S)
                if mnum:
                    text = mnum.group(1).strip()
            if text:
                block.insert(shot, text)
                block.insert(shot + 1, '')
                filled += 1
        out.extend(block)
        i = j
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(out))
    return filled


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--text', required=True, help='{编号:正文} JSON')
    ap.add_argument('--columns', default='1', help='要填入的栏号，逗号分隔，默认 1')
    ap.add_argument('--map', default='', help='编号映射 JSON：md编号 → ocr编号（如 7.3.a→6.3.1）')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    textmap = json.load(open(args.text, encoding='utf-8'))
    idmap = json.load(open(args.map, encoding='utf-8')) if args.map else {}
    cols = [c.strip() for c in args.columns.split(',') if c.strip()]
    total = 0
    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir):
            continue
        for fn in os.listdir(cdir):
            if not re.match(r'^(' + '|'.join(re.escape(c) for c in cols) + r')-.*\.md$', fn):
                continue
            p = os.path.join(cdir, fn)
            if args.dry_run:
                src = open(p, encoding='utf-8').read()
                n = sum(1 for ln in src.split('\n')
                        if HEAD.match(ln) and idmap.get(HEAD.match(ln).group(2), HEAD.match(ln).group(2)) in textmap)
                if n:
                    print('%-28s %-14s 可填 %d 条' % (name, fn, n))
                total += n
            else:
                f = fill(p, textmap, idmap)
                if f:
                    print('%-28s %-14s 填入 %d 条' % (name, fn, f))
                total += f
    print(('可填' if args.dry_run else '共填入') + ' %d 条正文' % total)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
