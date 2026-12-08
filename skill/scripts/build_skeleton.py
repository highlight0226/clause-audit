# -*- coding: utf-8 -*-
"""
build_skeleton.py —— 为 CID 乱码 PDF 生成「截图为准」的骨架 md。

当 PDF 文字层不可读时，不猜字：每条条目只写条款号 + 原文截图 + PDF 页码，
正文标注「文字层不可识别，以截图为准」。这是 skill 铁律的自动实现。

用法：
  python build_skeleton.py --lines work/lines.json --crops work/crops.json \
      --out 拆解/标准号/章目录 --col 1 --file 1-要求.md \
      --title "GB/T 36448-2018 · 6.3 制冷要求" \
      --note "文字层为 CID 乱码，条款原文以截图为准"
"""
import argparse
import json
import os
import re

from clause_id import parse_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lines', required=True, help='probe/catalog 的 lines.json（含 anchors）')
    ap.add_argument('--crops', required=True, help='crop.py 的 manifest JSON')
    ap.add_argument('--out', required=True, help='章目录')
    ap.add_argument('--col', default='1')
    ap.add_argument('--file', default='1-要求.md')
    ap.add_argument('--record-file', default='0-审核记录.md')
    ap.add_argument('--title', default='')
    ap.add_argument('--note', default='文字层不可识别，条款原文以截图为准')
    ap.add_argument('--imgdir', default='')
    ap.add_argument('--heading', default='###', choices=['###', '##'])
    ap.add_argument('--only', default='', help='只输出这些条款号，逗号分隔')
    ap.add_argument('--prefix', default='', help='只输出该前缀的条款号，如 6.3')
    ap.add_argument('--no-record', action='store_true', help='不写审核记录（第二栏专用，记录以第一栏为准）')
    ap.add_argument('--letter-map', default='', help='字母列项编号映射 JSON')
    ap.add_argument('--map-chapter', default='', help='章号映射 FROM:TO，如 7:6')
    args = ap.parse_args()

    letter_map = json.load(open(args.letter_map, encoding='utf-8')) if args.letter_map else {}
    map_ch = None
    if args.map_chapter:
        f, t = args.map_chapter.split(':', 1)
        map_ch = (f, t)

    def mapped(num):
        """字母列项 → 目标编号；再换章号。"""
        num = letter_map.get(num, num)
        if map_ch and num.startswith(map_ch[0] + '.'):
            num = map_ch[1] + num[len(map_ch[0]):]
        return num

    data = json.load(open(args.lines, encoding='utf-8'))
    anchors = data.get('anchors', [])
    only = set(x.strip() for x in args.only.split(',') if x.strip())
    if only:
        anchors = [a for a in anchors if a['num'] in only]
    if args.prefix:
        anchors = [a for a in anchors if a['num'].startswith(args.prefix + '.')
                   or a['num'] == args.prefix]
    crops = json.load(open(args.crops, encoding='utf-8'))
    by_id = {}
    for c in crops:
        by_id.setdefault(c['num'], []).extend(c.get('files', []))

    imgdir = args.imgdir or re.sub(r'\.md$', '', args.file) + '_图片'
    os.makedirs(args.out, exist_ok=True)

    # 按编号排序
    nums = sorted({a['num'] for a in anchors},
                  key=lambda x: [s.value if isinstance(s.value, int) else str(s.value)
                                 for s in parse_id(x).segs] if parse_id(x) else [x])
    lines = ['# ' + (args.title or '条款'), '']
    lines.append('> ' + args.note)
    lines.append('> 截图目录：`%s/`；页码为 PDF 页序。' % imgdir)
    lines.append('')
    for num in nums:
        out_num = mapped(num)
        lines.append('%s %s' % (args.heading, out_num))
        lines.append('')
        files = by_id.get(num, [])
        if files:
            links = ' | '.join('[%s](%s/%s.png)' % (f['name'], imgdir, f['name']) for f in files)
            pages = sorted({f['page'] for f in files})
            pg = '、'.join(str(p + 1) for p in pages)
            lines.append('原文截图：%s（PDF 第 %s 页）' % (links, pg))
        else:
            lines.append('原文截图：（缺图，需补）')
        lines.append('')
    with open(os.path.join(args.out, args.file), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))

    # 审核记录：与条目一一对应；第二栏不写，记录以第一栏为准
    if not args.no_record:
        rec = ['# 审核记录 · ' + (args.title or ''), '']
        for num in nums:
            rec += ['## %s' % mapped(num), '', '**结论**：待核实', '']
        with open(os.path.join(args.out, args.record_file), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(rec))

    print('生成 %s：%d 条 → %s' % (args.file, len(nums), args.out))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
