# -*- coding: utf-8 -*-
"""
crop.py —— 按条款锚点裁图（一条一图，跨页拆 _p1/_p2）

输入：
  --lines   probe.py 产出的 lines.json
  --pages   整页 PNG 目录，文件名 page-0001.png，编号 = structure 页序 + 1
  --out     输出目录

用法：
  python crop.py --lines work/lines.json --pages work/pages --out out/13_消防与安全/1-正文条目_图片 \
                 --kind body --from 45 --to 50

关键点：
  - 上下边界取"相邻锚点 y 的中点偏上"（GAP），不能用固定偏移：
    run.y 是字形顶面，固定偏移会切进上一条的字身。
  - 裁完再过一遍墨迹 bbox，把上下空白去掉。
  - 跨页：本页末行以 。；：!? 结尾就不续页，否则接下一页并命名 _p1/_p2。
"""
import argparse
import json
import os
import re
import sys

from PIL import Image

X0, X1 = 36.0, 372.0     # 横向裁剪范围（points）
TOP = 44.0               # 正文上边界
FOOTER = 535.0           # 正文下边界（再往下是页脚页码）
GAP = 4.0                # 锚点上方留白
INK = 200                # 灰度阈值：小于该值算有墨
PAD = 4                  # 墨迹外扩像素
NO_CONTINUE = False      # 禁用跨页续页（条款都在本页写完的标准用）


def load_pages(lines):
    return {int(k): v for k, v in lines['pages'].items()}


def page_png(pages_dir, page):
    return os.path.join(pages_dir, 'page-%04d.png' % (page + 1))


def scale(dpi):
    return dpi / 72.0


def ink_crop(img, s):
    """裁掉四周空白；返回 None 表示这一块没有内容"""
    g = img.convert('L')
    w, h = g.size
    px = g.load()
    left, right, top, bottom = w, -1, h, -1
    for y in range(h):
        row = False
        for x in range(0, w, 2):
            if px[x, y] < INK:
                row = True
                if x < left:
                    left = x
                if x > right:
                    right = x
        if row:
            if top == h:
                top = y
            bottom = y
    if right < 0:
        return None
    return img.crop((max(0, left - PAD), max(0, top - PAD),
                     min(w, right + PAD + 1), min(h, bottom + PAD + 1)))


def last_line(rows, page):
    cand = [r for r in rows.get(page, []) if r[0] < FOOTER and r[2].strip()]
    if not cand:
        return ''
    return sorted(cand)[-1][2].strip()


def segments(anchor, nxt, rows):
    """返回 [(page, y0, y1), ...]"""
    p0, y0 = anchor['page'], anchor['y']
    if nxt is None:
        return [(p0, y0 - GAP, FOOTER)]
    p1, y1 = nxt['page'], nxt['y'] - GAP
    if p1 == p0:
        return [(p0, y0 - GAP, y1)]

    segs = [(p0, y0 - GAP, FOOTER)]
    # NO_CONTINUE：条款都在本页写完时禁用跨页续页，避免把下一页的下一条标题裁进来
    if not NO_CONTINUE and not re.search(r'[。；：!?！？]$', last_line(rows, p0)):
        for mid in range(p0 + 1, p1):
            segs.append((mid, TOP, FOOTER))
        segs.append((p1, TOP, y1))
    return segs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lines', required=True)
    ap.add_argument('--pages', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--dpi', type=int, default=200)
    ap.add_argument('--kind', choices=['body', 'note'], default='body')
    ap.add_argument('--from', dest='lo', type=int)
    ap.add_argument('--to', dest='hi', type=int)
    ap.add_argument('--only', help='只裁这些条款号，逗号分隔')
    ap.add_argument('--manifest', default='')
    ap.add_argument('--footer', type=float, default=0,
                    help='正文下边界 points；0 表示用默认 535（GB50174），'
                         '版式不同的标准按页脚位置覆盖，如 790')
    ap.add_argument('--top', type=float, default=0, help='正文上边界 points，0 表示默认 44')
    ap.add_argument('--x1', type=float, default=0, help='正文右边界 points，0 表示默认 372')
    ap.add_argument('--no-continue', action='store_true',
                    help='禁用跨页续页：每条只裁本页锚点到页底，避免误把下一页的下一条标题接进来')
    ap.add_argument('--skip', default='', metavar='NUMS',
                    help='这些编号只作裁切边界、不输出截图（逗号分隔，如父级标题 2.2,2.3,2.4）')
    args = ap.parse_args()

    global FOOTER, TOP, X1, NO_CONTINUE
    if args.footer:
        FOOTER = args.footer
    if args.top:
        TOP = args.top
    if args.x1:
        X1 = args.x1
    NO_CONTINUE = args.no_continue

    data = json.load(open(args.lines, encoding='utf-8'))
    rows = load_pages(data)
    anchors = [a for a in data['anchors'] if a['kind'] == args.kind]
    anchors.sort(key=lambda a: (a['page'], a['y']))

    if args.lo is not None:
        anchors = [a for a in anchors if args.lo <= a['page'] <= (args.hi or args.lo)]
    only = set(x.strip() for x in args.only.split(',')) if args.only else None
    if only:
        anchors = [a for a in anchors if a['num'] in only]

    os.makedirs(args.out, exist_ok=True)
    s = scale(args.dpi)
    manifest, missing = [], []
    skipset = set(x.strip() for x in args.skip.split(',') if x.strip())

    for i, a in enumerate(anchors):
        # skip 的编号只作裁切边界（给上一条限定下界），不输出截图
        if a['num'] in skipset:
            continue
        nxt = None
        for b in anchors[i + 1:]:
            nxt = b
            break
        segs = segments(a, nxt, rows)
        files = []
        for j, (p, y0, y1) in enumerate(segs, 1):
            src = page_png(args.pages, p)
            if not os.path.exists(src):
                missing.append((a['num'], p))
                continue
            im = Image.open(src)
            box = (int(X0 * s), int(max(0, y0) * s), int(X1 * s), int(min(y1, 842) * s))
            crop = ink_crop(im.crop(box), s)
            if crop is None:
                continue
            name = a['num'] if len(segs) == 1 else '%s_p%d' % (a['num'], j)
            crop.save(os.path.join(args.out, name + '.png'))
            files.append({'name': name, 'page': p})
        # 只剩一段时去掉 _p1 后缀
        if len(files) == 1 and files[0]['name'] != a['num']:
            old = os.path.join(args.out, files[0]['name'] + '.png')
            new = os.path.join(args.out, a['num'] + '.png')
            os.replace(old, new)
            files[0]['name'] = a['num']
        manifest.append({'num': a['num'], 'kind': args.kind, 'pages': [f['page'] for f in files],
                         'files': files})
        print('%-10s p%-4d %s' % (a['num'], a['page'] + 1, ', '.join(f['name'] for f in files)))

    if args.manifest:
        with open(args.manifest, 'w', encoding='utf-8') as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
    print('\n裁图 %d 条，输出 %s' % (len(manifest), args.out))
    if missing:
        print('缺页：%s' % missing[:5])
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
