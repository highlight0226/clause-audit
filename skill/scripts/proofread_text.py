# -*- coding: utf-8 -*-
"""
proofread_text.py —— 生成「疑似错字报告」（只报告，不改原文）。

用途：方案 A（公开电子版文字）填完后、或方案 D（OCR 自动填字）跑完后，
文字里常有错字。本脚本做**离线规则初筛**，列出疑似错字供逐条确认；
不直接改 md——换字必须有截图/文义证据，符合「不替原文猜字」铁律。

两种文字来源：
  - --text work/public_text.json       方案 A（{编号:正文} JSON）
  - --root 拆解/<标准号> --source ocr  方案 D（md 文件头有 OCR 说明，提取编号后、截图行前的正文段）
  - --root 拆解/<标准号> --source ref  方案 A 已填入（md 里「参考文字：」行）

检测规则（可扩充 DICT）：
  1. 已知错字词：穴余/冗余、焦装箱/集装箱、5001x/500lx …
  2. 单位误写：数字+l x 混淆、℃ 负号、量纲缺失
  3. CID 乱码残留：全角拉丁字母（犌犅／犜）连续串
  4. 中文串里夹异常 ASCII/全角标点
  5. 重复字、句末缺标点（弱信号，仅提示）

输出：报告 md（编号｜原文片段｜疑似问题｜建议｜依据），并可导出 LLM 审稿 prompt。

用法：
  python proofread_text.py --text work/public_text.json --out work/疑似错字报告.md
  python proofread_text.py --root 拆解/GBT36448-2018 --source ocr --out work/疑似错字报告.md
  python proofread_text.py --text ... --out ... --llm-prompt work/审稿prompt.txt
"""
import argparse
import json
import os
import re

# 已知错字/易混词： (错形, 建议, 依据)
DICT = [
    ('并有穴余', '并有冗余', '文义确证'),
    ('焦装箱', '集装箱', '文义确证'),
    ('AB C三级', 'A、B、C三级', '对应等级表述'),
    ('配由参数', '配电参数', '文义确证'),
    ('5001x', '500lx', 'lx 照度单位'),
    ('501x', '50lx', 'lx 照度单位'),
    ('一40℃', '-40℃', '负号误认'),
    ('己实现', '已实现', '形近字'),
    ('未端', '末端', '形近字'),
    ('按装', '安装', '形近字'),
    ('既使', '即使', '形近字'),
    ('显视器', '显示器', '形近字'),
    ('传去', '传感器/传输', '形近字，需核对'),
]
# CID 乱码特征：扩展区全角拉丁字母（U+FF21-FF3A 全角、或 CID 映射的 犌犅犜 等）
CID_RE = re.compile(r'[犌犅犜狅犻狊狉犲狌．／]|\uff21-\uff3a')
# 数字+异常单位
UNIT_ISSUE = re.compile(r'\d\s*[lI1]\s*x|\d\s*１\s*x|\d\s*O\s*[mM]', re.I)
# 中文里的孤立 ASCII 字母（排除单位、标准号等常见合法情形）
LONE_ALPHA = re.compile(r'[\u4e00-\u9fff]([A-Za-z])[\u4e00-\u9fff]')


def load_text(args):
    """返回 [(编号, 文字)]。"""
    if args.text:
        d = json.load(open(args.text, encoding='utf-8'))
        return [(k, str(v)) for k, v in d.items()]
    out = []
    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir):
            continue
        for fn in os.listdir(cdir):
            if not fn.endswith('.md'):
                continue
            lines = open(os.path.join(cdir, fn), encoding='utf-8').read().split('\n')
            if args.source == 'ocr':
                # OCR 正文为纯文本、无行内标记：靠文件头说明识别，取编号后、截图行前的正文段
                if not any('正文由 OCR 自动填字' in x for x in lines[:8]):
                    continue
                for i, ln in enumerate(lines):
                    m = re.match(r'^#{2,4}\s+(\S+)', ln)
                    if not m:
                        continue
                    j = i + 1
                    while j < len(lines) and not re.match(r'^#{2,4}\s+\S+', lines[j]):
                        j += 1
                    block = lines[i + 1:j]
                    shot = next((k for k, x in enumerate(block) if x.startswith('原文截图：')), len(block))
                    seg = [x for x in block[:shot] if x.strip() and not x.startswith('>')]
                    seg = [x[len('<!-- OCR -->'):] if x.startswith('<!-- OCR -->') else x for x in seg]
                    if seg:
                        out.append((name + '/' + fn + ':' + m.group(1), '\n'.join(seg)))
            else:
                cur = None
                for ln in lines:
                    m = re.match(r'^#{2,4}\s+(\S+)', ln)
                    if m:
                        cur = m.group(1)
                    if ln.startswith('参考文字：'):
                        out.append((name + '/' + fn + ':' + str(cur), ln[len('参考文字：'):]))
    return out


def check(num, text):
    """返回 [(问题, 建议, 依据)]。"""
    hits = []
    for bad, good, why in DICT:
        if bad in text:
            hits.append((bad, good, why))
    # 未被词典命中的异常单位才提示，避免 5001x 被词典和规则重复标记
    rest = text
    for b, _, _ in DICT:
        rest = rest.replace(b, '')   # 逐个剔除词典命中，不能拼成组合串整体替换
    m = UNIT_ISSUE.search(rest)
    if m:
        hits.append((m.group(), '检查单位写法（如 lx）', '量纲疑点'))
    # 标准号里的「一」误代破折号：GB/T 2887一2011 → GB/T 2887—2011
    for m in re.finditer(r'GB\s*[/／]\s*T?\s*\d+\s*一\s*\d{4}', text):
        hits.append((m.group(), '用破折号 — 连接年份', '标准号格式'))
    # 列表项缺右括号：`b 安全防护…`
    for m in re.finditer(r'(?<![a-zA-Z])([a-h])\s+[\u4e00-\u9fff]', text):
        hits.append((m.group(), '列表项应写 x）', '格式疑点'))
    # 科学计数缺指数：1.8×10粒
    for m in re.finditer(r'×\s*10\s*(?=[粒个只台])', text):
        hits.append((m.group() + '…', '×10 后缺上标指数，须看截图（不可猜）', '缺字'))
    # 数值后缺单位：不小于1。/ 不大于0.5%
    for m in re.finditer(r'(?:不小于|不大于)\s*\d+(?:\.\d+)?\s*[。；，,]', text):
        hits.append((m.group(), '数值后缺单位，须看截图（不可猜）', '缺字'))
    if CID_RE.search(text):
        seg = CID_RE.findall(text)
        hits.append((''.join(seg[:8]), 'CID 乱码残留，须按截图重录', 'CID 字体无文字层'))
    for a in LONE_ALPHA.findall(text):
        if a.lower() not in ('a', 'b', 'c', 'm', 'v', 'k', 'w', 'h'):
            hits.append((a, '孤立字母，核对是否丢字', '形近/丢字母'))
    # 重复字（叠字/常见词组边界除外：集装箱箱体、箱箱门等是合法相邻）
    OK_DUP = '个个步步渐渐缓缓明明历历箱箱步步深深远远层层面面'
    for m in re.finditer(r'([\u4e00-\u9fff])\1', text):
        if m.group(1) not in OK_DUP:
            hits.append((m.group(), '连续重复字，核对', '弱信号'))
    # 去重保序
    seen = set(); out = []
    for h in hits:
        if h[0] not in seen:
            seen.add(h[0]); out.append(h)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', default='', help='方案A：{编号:正文} JSON')
    ap.add_argument('--root', default='', help='拆解目录（配 --source）')
    ap.add_argument('--source', default='', choices=['', 'ocr', 'ref'], help='从 md 提取 OCR/参考文字行')
    ap.add_argument('--out', required=True, help='报告输出 md')
    ap.add_argument('--llm-prompt', default='', help='另导出交给 LLM 审稿的 prompt 文本')
    args = ap.parse_args()
    if not args.text and not (args.root and args.source):
        ap.error('需给 --text，或 --root + --source')

    items = load_text(args)
    flagged = []
    for num, text in items:
        hits = check(num, text)
        if hits:
            flagged.append((num, text, hits))

    lines = ['# 疑似错字报告', '',
             '> 本报告只标记，**不改动任何原文**。每条须对照截图确认后再改；',
             '> 限值与等级字母（A/B/C）不要凭模型猜测。', '',
             '共检查 %d 条，疑似 %d 条。' % (len(items), len(flagged)), '',
             '| 编号 | 原文片段 | 疑似问题 | 建议 | 依据 | 确认? |',
             '|---|---|---|---|---|---|']
    for num, text, hits in flagged:
        snippet = re.sub(r'\s+', ' ', text[:60]).strip() + ('…' if len(text) > 60 else '')
        for bad, good, why in hits:
            lines.append('| %s | %s | `%s` | %s | %s |  |' % (num, snippet, bad, good, why))
    lines += ['', '## 说明', '',
              '- 规则命中只是**疑似**，不是定论；尤其「重复字」「孤立字母」是弱信号。',
              '- 方案 A 文字来自公开电子版（本身多为 OCR 产物），方案 D 文字来自本地 OCR；两种来源都可能有错。',
              '- OCR 校正后建议再跑一次本报告：两个独立信源都指向同一处错，可信度更高。',
              '- 确认后的修正：少量直接在校对模式逐条改（写 check.md）；成批可扩充 `fill_reftext.py` 的 FIXES。']

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
    print('检查 %d 条，疑似 %d 条 → %s' % (len(items), len(flagged), args.out))

    if args.llm_prompt:
        p = ['你是标准校对助手。下面是从国家标准提取的条文，请找出**疑似 OCR 错字**，',
             '逐条输出：编号｜原文片段｜疑似错字｜建议改法｜理由。',
             '注意：不要猜测限值数字和 A/B/C 等级字母；不确定的标注「需看截图」。',
             '只输出疑似项，没有就写「无」。', '']
        for num, text in items:
            p.append('[%s] %s' % (num, text))
        open(args.llm_prompt, 'w', encoding='utf-8', newline='\n').write('\n'.join(p) + '\n')
        print('LLM prompt →', args.llm_prompt)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
