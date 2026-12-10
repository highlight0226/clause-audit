# -*- coding: utf-8 -*-
"""
table_survey.py —— 扫描标准里的表格，评估复杂度与 RapidTable 适用性（只评估，不提取）。

用途：面对一堆表格截图，先告诉用户：
  - 有哪些表（位置 / 页码 / 截图）
  - 每张表复杂度（简单 / 中等 / 复杂）
  - 用 RapidTable 处理是否合适（给出理由）
  - 由用户逐张决定怎么处理（自动提取 / 人工整理 / 保持截图）

不修改任何原文；只写一份评估报告 Markdown。

依赖（可选，缺则降级为基础评估）：
  pip install rapidocr rapid_table onnxruntime

用法：
  # 自动扫描拆解目录里的表格候选（附录章 + 标记「整表」的章）
  python table_survey.py --root 拆解/GB50174-2017 --out work/表格评估.md

  # 显式指定图片（逐张评估）
  python table_survey.py --images a.png b.png --out work/表格评估.md

  # 不跑 OCR/结构分析，只按文件与 md 信息做基础评估
  python table_survey.py --root ... --out ... --no-infer
"""
import argparse
import glob
import os
import re
import sys

# 表格候选标记：章 md 里出现这些词即视为可能含表格
TABLE_HINTS = ('整表', '表 ', '表格', '续表')
# 粘字特征：一个单元格里出现两组以上「数字+单位」（800m ... 100m 粘成一格）
UNIT_RE = re.compile(r'\d+(?:\.\d+)?\s*(?:m|mm|cm|km|℃|lx|V|A|kW|%)', re.I)


def find_candidates(root):
    """扫描拆解目录，返回 [(章名, 图片路径, 页码或None, 文字层可读?)]"""
    out = []
    for name in sorted(os.listdir(root)):
        cdir = os.path.join(root, name)
        if not os.path.isdir(cdir):
            continue
        mds = glob.glob(os.path.join(cdir, '*.md'))
        text = '\n'.join(open(f, encoding='utf-8').read() for f in mds)
        hinted = any(h in text for h in TABLE_HINTS)
        for img in sorted(glob.glob(os.path.join(cdir, '*_图片', '*.png'))):
            base = os.path.basename(img)
            pg = re.search(r'第\s*(\d+)\s*页', text[max(0, text.find(base) - 200):text.find(base) + 200]) if base in text else None
            # 只有「整表」标记的章 或 图片名含表/附录 才算表格候选
            if hinted and ('整表' in text or '附录' in name or '表' in base):
                out.append((name, img, pg.group(1) if pg else '', '文字层不可识别' in text))
    return out


def infer(img):
    """调用 RapidOCR + RapidTable，返回结构指标。失败返回 None。"""
    try:
        from rapidocr import RapidOCR
        from rapid_table import RapidTable, RapidTableInput, ModelType
    except ImportError:
        return None
    try:
        ocr = RapidOCR()
        res = ocr(img)
        engine = RapidTable(RapidTableInput(model_type=ModelType.SLANETPLUS))
        out = engine(img, ocr_results=[(res.boxes, res.txts, res.scores)])
        html = out.pred_htmls[0]
        rows = html.count('<tr>')
        cells = html.count('<td')
        rs = len(re.findall(r'rowspan="?\d', html))
        cs = len(re.findall(r'colspan="?\d', html))
        # 粘字检测：逐单元格检查（去标签后全文检查会被单元格边界干扰）
        cells_text = re.findall(r'<td[^>]*>(.*?)</td>', html, re.S)
        glue = any(len(UNIT_RE.findall(re.sub(r'<[^>]+>', '', c))) >= 2 for c in cells_text)
        return {'rows': rows, 'cells': cells, 'rowspan': rs,
                'colspan': cs, 'glue': glue, 'ocr_lines': len(res.txts)}
    except Exception as e:
        return {'error': str(e)[:120]}


def assess(meta, inf):
    """给复杂度与适用性建议。返回 (复杂度, 适合度, 理由)。"""
    name, img, page, garbled = meta
    if inf is None:
        return ('未知', '未评估', '未安装 rapidocr/rapid_table，仅基础信息')
    if 'error' in inf:
        return ('未知', '不可用', '结构识别失败：' + inf['error'])
    rs, cs = inf['rowspan'], inf['colspan']
    glue = inf['glue']
    if inf['rows'] <= 2 or inf['cells'] <= 4:
        return ('非表格', '不适合', '未识别出表格结构，可能是示意图/照片；请人工确认，勿用 RapidTable')
    if rs + cs == 0 and not glue:
        return ('简单', '适合', '无合并单元格、无粘字，结构可自动提取')
    if glue:
        return ('复杂', '谨慎', f'检测到粘字（限值数字可能粘连），合并格 {rs}+{cs} 个；结构可用但文字必须人工核对截图')
    if rs + cs >= 5:
        return ('复杂', '谨慎', f'合并单元格多（行{rs}+列{cs}），骨架可用；文字按截图核对')
    return ('中等', '可用', f'少量合并（行{rs}+列{cs}），无粘字；建议人工抽检后采用')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='', help='拆解目录（自动扫描表格候选）')
    ap.add_argument('--images', nargs='*', default=[], help='显式指定图片，逐张评估')
    ap.add_argument('--out', required=True, help='输出评估报告 md')
    ap.add_argument('--no-infer', action='store_true', help='不跑 OCR/结构分析')
    args = ap.parse_args()

    cands = []
    if args.images:
        for p in args.images:
            # 章名 = 图片 directories 的上两级（.../<章>/<栏>_图片/图.png）
            chap = os.path.basename(os.path.dirname(os.path.dirname(p))) or os.path.basename(os.path.dirname(p))
            cands.append((chap, p, '', False))
    elif args.root:
        cands = find_candidates(args.root)
    else:
        sys.exit('请提供 --root 或 --images')

    rows = []
    for i, meta in enumerate(cands, 1):
        name, img, page, garbled = meta
        inf = None if args.no_infer else infer(img)
        level, fit, why = assess(meta, inf)
        rows.append((i, name, page, img, level, fit, why, inf))
        print('%2d. %-28s 页%-4s %-4s %-4s %s' % (i, name, page or '-', level, fit, os.path.basename(img)))

    lines = ['# 表格评估报告', '',
             '> 本报告只评估，**不改动任何原文**。请逐张决定处理方式：',
             '> - **A 自动提取**：用 RapidTable 结构 + OCR 文字，人工抽检',
             '> - **B 人工整理**：参考截图手工录入文字表（合并单元格可靠）',
             '> - **C 保持截图**：不做结构化，核对时看整表图', '',
             '| # | 章节 | 页 | 截图 | 复杂度 | RapidTable | 理由 | 你的决定(A/B/C) |',
             '|---|---|---|---|---|---|---|---|']
    for i, name, page, img, level, fit, why, inf in rows:
        lines.append('| %d | %s | %s | %s | %s | %s | %s |  |' % (
            i, name, page or '-', os.path.basename(img), level, fit, why))
    lines += ['', '## 说明', '',
              '- 复杂度基于 RapidTable 实际跑一遍的结构统计（rowspan/colspan 数量、粘字检测）。',
              '- **粘字**指相邻两格的限值被 OCR 连成一串（如 `不宜小于800m不宜小于100m`），是自动提取的主要风险。',
              '- RapidTable 擅长识别合并单元格结构，但对中文密集小字的文字填充不可靠；任何自动提取结果都需对照截图。',
              '- 未安装依赖时用 `--no-infer` 只做基础评估。']

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
    print('\n报告 →', args.out, '（共 %d 张）' % len(rows))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
