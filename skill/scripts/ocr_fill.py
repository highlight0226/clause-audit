# -*- coding: utf-8 -*-
"""
ocr_fill.py —— 用 OCR 从扫描版 PDF 提取条款正文文字（纯 CPU）。

场景：PDF 文字层无中文（矢量轮廓 / 乱码），条款正文以截图为主。
本脚本用 RapidOCR（ONNX 版 PP-OCRv6，纯 CPU）识别整页 PNG，
按 probe.py 的条款锚点（lines.json）把 OCR 行分配到各条款，
输出 {条款号: 正文文字} JSON，供 fill_reftext.py 填入 md。

设计：
  - OCR 只做「自动填字」，不替原文：填入时仍保留截图 + 「以截图为准」标注。
  - 后端可换：RapidOCR（默认，纯 CPU）/ PaddleOCR（有 GPU 时）。
  - 复用现成 lines.json 的锚点与坐标，不重复做版面分析。

安装（纯 CPU）：
  pip install rapidocr_onnxruntime
  # 若要从 PDF 直接渲染页面（可选）：pip install pymupdf

用法：
  # 已有整页 PNG（page-0001.png 命名，编号=页序+1，与 crop.py 一致）
  python ocr_fill.py --lines work/lines.json --pages work/pages \
      --png-dpi 144 --out work/ocr_text.json
  # 或直接从 PDF 渲染（需 pymupdf）
  python ocr_fill.py --lines work/lines.json --pdf 原文/xxx.pdf \
      --out work/ocr_text.json --dpi 300
  # 只跑某几页 / 某类（body/note）
  python ocr_fill.py ... --kind body --page-lo 3 --page-hi 40
"""
import argparse
import json
import os
import re
import sys

# 页面坐标（points，与 lines.json 一致）；OCR 在 PNG 上按 dpi 缩放到这个坐标系。
X0, X1 = 36.0, 372.0
TOP = 44.0
FOOTER = 535.0


def load_ocr(backend):
    """返回 (ocr对象, 版本标记)。新版 rapidocr 3.x 返回 RapidOCROutput；旧版返回 tuple。"""
    if backend == 'rapidocr':
        # 优先新版 rapidocr 3.x（支持 Python 3.13）
        try:
            from rapidocr import RapidOCR
            return RapidOCR(), 'new'
        except ImportError:
            pass
        try:
            from rapidocr_onnxruntime import RapidOCR
            return RapidOCR(), 'old'
        except ImportError:
            sys.exit('缺少 OCR 包，请 pip install rapidocr（新版，支持 py3.13）')
    if backend == 'paddleocr':
        try:
            from paddleocr import PaddleOCR
        except ImportError:
            sys.exit('缺少 paddleocr，请先按 PaddleOCR 文档安装')
        return PaddleOCR(use_angle_cls=True, lang='ch', use_gpu=False), 'paddle'
    sys.exit('未知后端：' + backend)


def run_ocr(ocr, img, ver):
    """统一返回 [(y_center, x_left, text), ...]，坐标在 PNG 像素系。"""
    out = []
    if ver == 'new':
        r = ocr(img)
        boxes, texts = getattr(r, 'boxes', None), getattr(r, 'txts', None)
        if boxes is None or texts is None:
            return out
        for box, text in zip(boxes, texts):
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            out.append((sum(ys) / len(ys), min(xs), str(text)))
    elif ver == 'old':
        result, _ = ocr(img)
        for box, text, score in (result or []):
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            out.append((sum(ys) / len(ys), min(xs), text))
    else:  # paddle
        result = ocr(img, cls=True)
        for line in (result or [[]])[0]:
            box, (text, score) = line[0], line[1]
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            out.append((sum(ys) / len(ys), min(xs), text))
    return out


def render_pages(pdf, pages_dir, dpi):
    """从 PDF 渲染整页 PNG 到 pages_dir，返回 {page: path}。page=0基，文件名 page-(p+1).png。"""
    try:
        import fitz
    except ImportError:
        sys.exit('缺少 pymupdf，请先 pip install pymupdf，或改用 --pages 提供 PNG')
    os.makedirs(pages_dir, exist_ok=True)
    doc = fitz.open(pdf)
    scale = dpi / 72.0
    paths = {}
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
        p = os.path.join(pages_dir, 'page-%04d.png' % (i + 1))
        pix.save(p)
        paths[i] = p
    doc.close()
    return paths


def page_png(pages_dir, page):
    return os.path.join(pages_dir, 'page-%04d.png' % (page + 1))


def assign_text(lines, anchors, kind, page_lo, page_hi, footer=FOOTER, x1=X1):
    """把 lines.json 的OCR行按锚点 y 分配到条款 → {num: 正文}。

    lines: {page: [(y,x,text,right), ...]}（points 坐标）
    anchors: [{num,page,y,x,kind}, ...]
    """
    by_page = {}
    for a in anchors:
        if kind and a.get('kind') != kind:
            continue
        p = a['page']
        if page_lo is not None and p < page_lo:
            continue
        if page_hi is not None and p > page_hi:
            continue
        by_page.setdefault(p, []).append(a)
    for p in by_page:
        by_page[p].sort(key=lambda a: a['y'])

    out = {}
    for p, ans in by_page.items():
        rows = lines.get(str(p), [])
        for i, a in enumerate(ans):
            y0 = a['y'] + 2            # 跳过编号行本身
            y1 = ans[i + 1]['y'] if i + 1 < len(ans) else footer
            # 收集条款区间内的 OCR 行，按 y 再按 x 排序后拼接
            seg = [(y, x, t) for (y, x, t, _) in rows
                   if y0 <= y < y1 and X0 <= x <= x1 and t.strip()]
            seg.sort(key=lambda r: (round(r[0] / 3), r[1]))   # 3pt 内视为同一行
            text = ''
            last_y = None
            for y, x, t in seg:
                if last_y is not None and y - last_y > 3:
                    text += '\n'
                elif text:
                    text += ' '
                text += t.strip()
                last_y = y
            if a['num'] in out:
                out[a['num']] += '\n' + text if text else ''
            else:
                out[a['num']] = text
    return {k: v.strip() for k, v in out.items() if v.strip()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lines', required=True, help='probe.py 产出的 lines.json')
    ap.add_argument('--extra-anchors', nargs='*', default=[],
                    help='额外锚点 JSON（如 letter_items.py 的 *-letter-anchors.json），与数字锚点合并切分')
    ap.add_argument('--fill-from-crops', default='',
                    help='拆解根目录：对有截图但没切到文字的条款，直接 OCR 其条款截图补齐')
    ap.add_argument('--pages', default='', help='整页 PNG 目录（page-0001.png）')
    ap.add_argument('--pdf', default='', help='PDF 路径（需 pymupdf，自动渲染到 --pages）')
    ap.add_argument('--out', required=True, help='输出 {编号:正文} JSON')
    ap.add_argument('--backend', default='rapidocr', choices=['rapidocr', 'paddleocr'])
    ap.add_argument('--dpi', type=int, default=300, help='--pdf 渲染时的 DPI')
    ap.add_argument('--png-dpi', type=int, default=72,
                    help='--pages 外部整页图的 DPI（OCR 像素坐标→points 用）；144dpi 的图传 144')
    ap.add_argument('--kind', default='', choices=['', 'body', 'note'])
    ap.add_argument('--page-lo', type=int, default=None)
    ap.add_argument('--page-hi', type=int, default=None)
    ap.add_argument('--footer', type=float, default=FOOTER,
                    help='正文下边界（points），超过视为页脚；GB/T 36448 用 770')
    ap.add_argument('--x1', type=float, default=X1,
                    help='正文右边界（points）；GB/T 36448 用 560')
    args = ap.parse_args()

    data = json.load(open(args.lines, encoding='utf-8'))
    anchors = data.get('anchors', [])
    # 合并字母列项锚点：数字锚点是父级（如 6.2.1），字母锚点是实际条目（6.2.1.a）
    # 两者同时参与 y 坐标切分，父级区间被字母锚点进一步细分
    base_n = len(anchors)
    for af in args.extra_anchors:
        extra = json.load(open(af, encoding='utf-8'))
        if isinstance(extra, dict):
            extra = extra.get('anchors', [])
        anchors = anchors + [a for a in extra if a.get('num')]
    anchors.sort(key=lambda a: (a['page'], a['y']))
    print('锚点合计 %d（数字 %d + 额外 %d）' % (len(anchors), base_n, len(anchors) - base_n))
    if args.pdf:
        pages = render_pages(args.pdf, args.pages or (args.out + '.pages'), args.dpi)
    elif args.pages:
        pset = set(int(a['page']) for a in anchors
                   if (not args.kind or a.get('kind') == args.kind))
        pages = {p: page_png(args.pages, p) for p in pset}
        pages = {p: f for p, f in pages.items() if os.path.exists(f)}
    else:
        sys.exit('请提供 --pages 或 --pdf')

    ocr, ocr_ver = load_ocr(args.backend)
    # OCR 在 PNG 上跑，坐标换算回 points（lines.json 的坐标系）
    ocr_lines = {}
    # pdf 渲染：像素 = points × dpi/72 → 换算系数 72/dpi
    # 外部 PNG：用 --png-dpi 声明其 DPI（默认 72 即像素与 points 1:1）
    scale = 72.0 / (args.dpi if args.pdf else args.png_dpi)
    for p, path in sorted(pages.items()):
        from PIL import Image
        import numpy as np
        img = Image.open(path).convert('RGB')
        arr = np.array(img)
        results = run_ocr(ocr, arr, ocr_ver)
        ocr_lines[str(p)] = [(y * scale, x * scale, t, x * scale + len(t) * 6)
                             for y, x, t in results]
        print('页 %d: OCR %d 行' % (p + 1, len(results)))

    textmap = assign_text(ocr_lines, anchors, args.kind, args.page_lo, args.page_hi, args.footer, args.x1)

    # 从条款截图补齐：probe 漏锚点的条款（如 6.5.1）在 lines.json 里没有锚点，
    # 但 md 里有单独的条款截图——直接 OCR 该截图，文字更准。
    if args.fill_from_crops:
        import re as _re
        from PIL import Image as _Image
        import numpy as _np
        added = 0
        for name in sorted(os.listdir(args.fill_from_crops)):
            cdir = os.path.join(args.fill_from_crops, name)
            if not os.path.isdir(cdir):
                continue
            for fn in os.listdir(cdir):
                if not (fn.startswith('1-') and fn.endswith('.md')):
                    continue
                md = open(os.path.join(cdir, fn), encoding='utf-8').read()
                cur = None
                for ln in md.split('\n'):
                    mh = _re.match(r'^###\s+(\S+)', ln)
                    if mh:
                        cur = mh.group(1)
                    mc = _re.search(r'原文截图：\[[^\]]*\]\(([^)]+)\)', ln)
                    if mc and cur and cur not in textmap and not textmap.get(cur, '').strip():
                        imgpath = os.path.join(cdir, mc.group(1).split('｜')[0].strip())
                        if not os.path.exists(imgpath):
                            continue
                        arr = _np.array(_Image.open(imgpath).convert('RGB'))
                        rows = run_ocr(ocr, arr, ocr_ver)
                        # 条款截图：按 y 排序拼接，去掉首行的条款号本身
                        rows.sort(key=lambda r: (round(r[0] / 3), r[1]))
                        txt = '\n'.join(t.strip() for _, _, t in rows if t.strip())
                        if txt:
                            textmap[cur] = txt
                            added += 1
        print('从条款截图补齐 %d 条' % added)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(textmap, f, ensure_ascii=False, indent=1)
    print('已提取 %d 条 → %s' % (len(textmap), args.out))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
