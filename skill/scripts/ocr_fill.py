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
      --out work/ocr_text.json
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
    """返回 ocr 可调用对象：ocr(img_bgr) -> (result, elapse)，result=[[box,text,score],...]"""
    if backend == 'rapidocr':
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            sys.exit('缺少 rapidocr_onnxruntime，请先 pip install rapidocr_onnxruntime（纯 CPU）')
        return RapidOCR()
    if backend == 'paddleocr':
        try:
            from paddleocr import PaddleOCR
        except ImportError:
            sys.exit('缺少 paddleocr，请先按 PaddleOCR 文档安装')
        return PaddleOCR(use_angle_cls=True, lang='ch', use_gpu=False)
    sys.exit('未知后端：' + backend)


def run_ocr(ocr, img, backend):
    """统一返回 [(y_center, x_left, text), ...]，坐标在 PNG 像素系。"""
    out = []
    if backend == 'rapidocr':
        result, _ = ocr(img)
        for box, text, score in (result or []):
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            out.append((sum(ys) / len(ys), min(xs), text))
    else:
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


def assign_text(lines, anchors, kind, page_lo, page_hi):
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
            y1 = ans[i + 1]['y'] if i + 1 < len(ans) else FOOTER
            # 收集条款区间内的 OCR 行，按 y 再按 x 排序后拼接
            seg = [(y, x, t) for (y, x, t, _) in rows
                   if y0 <= y < y1 and X0 <= x <= X1 and t.strip()]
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
    ap.add_argument('--pages', default='', help='整页 PNG 目录（page-0001.png）')
    ap.add_argument('--pdf', default='', help='PDF 路径（需 pymupdf，自动渲染到 --pages）')
    ap.add_argument('--out', required=True, help='输出 {编号:正文} JSON')
    ap.add_argument('--backend', default='rapidocr', choices=['rapidocr', 'paddleocr'])
    ap.add_argument('--dpi', type=int, default=300)
    ap.add_argument('--kind', default='', choices=['', 'body', 'note'])
    ap.add_argument('--page-lo', type=int, default=None)
    ap.add_argument('--page-hi', type=int, default=None)
    args = ap.parse_args()

    data = json.load(open(args.lines, encoding='utf-8'))
    anchors = data.get('anchors', [])
    if args.pdf:
        pages = render_pages(args.pdf, args.pages or (args.out + '.pages'), args.dpi)
    elif args.pages:
        pset = set(int(a['page']) for a in anchors
                   if (not args.kind or a.get('kind') == args.kind))
        pages = {p: page_png(args.pages, p) for p in pset}
        pages = {p: f for p, f in pages.items() if os.path.exists(f)}
    else:
        sys.exit('请提供 --pages 或 --pdf')

    ocr = load_ocr(args.backend)
    # OCR 在 PNG 上跑，坐标换算回 points（lines.json 的坐标系）
    ocr_lines = {}
    scale = 72.0 / args.dpi if args.pdf else None
    for p, path in sorted(pages.items()):
        from PIL import Image
        import numpy as np
        img = Image.open(path).convert('RGB')
        arr = np.array(img)
        results = run_ocr(ocr, arr, args.backend)
        if scale:  # PDF 渲染的 PNG：换算到 points
            ocr_lines[str(p)] = [(y * scale, x * scale, t, x * scale + len(t) * 6)
                                 for y, x, t in results]
        else:
            # 外部 PNG：假设与 lines.json 同为 points（crop.py 的整页图一般是 300dpi）
            ocr_lines[str(p)] = [(y, x, t, x + len(t) * 6) for y, x, t in results]
        print('页 %d: OCR %d 行' % (p + 1, len(results)))

    textmap = assign_text(ocr_lines, anchors, args.kind, args.page_lo, args.page_hi)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(textmap, f, ensure_ascii=False, indent=1)
    print('已提取 %d 条 → %s' % (len(textmap), args.out))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
