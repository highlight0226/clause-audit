# -*- coding: utf-8 -*-
"""
verify.py —— 拆解结果自检（schema 2 多栏）

检查项：
  1. 每章至少有 1 个编号只读栏（1-*.md），且有 0 号审核记录（0-*.md）
  2. 所有编号 md 里的图片链接是否存在
  3. 图片目录里是否有没被任何 md 引用的孤儿图
  4. 第一栏条目数与审核记录条目数是否一致
  5. 审核记录的结论值是否只出现 符合/不符合/不适用/待核实
  6. 第一栏每个条目是否都挂了截图（缺图只告警）
  7. annotations.md 里引用的条款号、栏号是否有效（文件存在时检查）
  8. 用 --index 时，顺带核对汇总 md 的 columns/record 与目录现状一致

用法：
  python verify.py --root "拆解/GB50174-2017" [--strict]
  python verify.py --root "拆解/GB50174-2017" --index GB50174-2017.md
"""
import argparse
import json
import os
import re
import sys

IMG_EXT = ('.png', '.jpg', '.jpeg')
COL_FILE = re.compile(r'^(\d+)-(.+)\.md$')
LINK = re.compile(r'\]\(([^)]+\.(?:png|jpg|jpeg))\)')
HEAD3 = re.compile(r'(?m)^###\s+(\S+)')
HEAD2 = re.compile(r'(?m)^##\s+(\S+)')
# 表格条目（schema 5）：标准 md 表格，每行 |序号|...| 算一个条目
TABLE_SUBHEAD = re.compile(r'^\|\s*\|\s*\|\s*\|基准要求\|增强要求\|先进要求\|\s*$', re.M)
# 表格行条目 id：纯数字序号（1/2/3）或 A-01-01 这类自动生成序号
MD_ENTRY = re.compile(r'^\|\s*((?:[A-Za-z][-.]?)?\d+(?:[-.]\d+)*)\s*\|', re.M)


def is_table_chapter(text, display=''):
    """表格章判定：汇总 md 的 display=table 优先；未声明时退回旧指纹（兼容老数据）。"""
    if display:
        return display == 'table'
    return bool(TABLE_SUBHEAD.search(text))
REC_HEAD = re.compile(r'(?m)^##\s+(\S+)\s*$')
STATUS = re.compile(r'\*\*结论\*\*\s*[：:]\s*(\S+)')


def read_text(path):
    return open(path, encoding='utf-8').read() if os.path.isfile(path) else ''


def guess_heading(text):
    if HEAD3.search(text):
        return '###'
    if HEAD2.search(text):
        return '##'
    return '###'


def scan_chapter(cdir):
    cols, record = [], ''
    for name in sorted(os.listdir(cdir)):
        m = COL_FILE.match(name)
        if not m:
            continue
        num = int(m.group(1))
        if num == 0:
            record = name
        elif num > 0:
            cols.append((num, name))
    cols.sort()
    return cols, record


def check_chapter(cdir, display=''):
    errs, warns = [], []
    cols, record = scan_chapter(cdir)
    if not cols:
        return ['没有编号只读栏（1-*.md）'], []
    if not record:
        errs.append('缺少 0 号审核记录（0-*.md）')

    texts = {}
    for num, name in cols:
        texts[num] = read_text(os.path.join(cdir, name))
    all_text = '\n'.join(texts.values())
    if record:
        all_text += '\n' + read_text(os.path.join(cdir, record))

    links = LINK.findall(all_text)
    missing = [l for l in links if not os.path.exists(os.path.join(cdir, l))]
    if missing:
        errs.append('失效链接 %d 个：%s' % (len(missing), ', '.join(missing[:3])))

    used = set(os.path.basename(l) for l in links)
    orphans = []
    for sub in sorted(os.listdir(cdir)):
        p = os.path.join(cdir, sub)
        if not os.path.isdir(p) or sub.startswith('.'):
            continue
        for fn in os.listdir(p):
            if fn.lower().endswith(IMG_EXT) and fn not in used:
                orphans.append(sub + '/' + fn)
    if orphans:
        warns.append('孤儿图 %d 张：%s' % (len(orphans), ', '.join(orphans[:3])))

    main_text = texts[cols[0][0]]
    is_table = is_table_chapter(main_text, display)
    if is_table:
        ids = MD_ENTRY.findall(main_text)
    else:
        ids = (HEAD2 if guess_heading(main_text) == '##' else HEAD3).findall(main_text)
    if not ids:
        errs.append('第一栏没解析到任何条目（### 或 ## 或 md 表格行）')
    de = ids if is_table else []

    # schema 4 CSV 表格：审核记录按行号索引，而非条款号。
    rec_ids = ids
    rel_path = os.path.join(cdir, 'relations.md')
    if os.path.exists(rel_path):
        rtxt = read_text(rel_path)
        cm = re.search(r'```csv\s*\n([\s\S]*?)\n```', rtxt)
        if cm:
            rec_ids = []
            for ln in cm.group(1).splitlines():
                if not ln.strip():
                    continue
                first = re.split(r'[|,\t]', ln)[0].strip()
                if first and first.lower() != 'row' and first != '行号':
                    rec_ids.append(first)

    if record:
        rtext = read_text(os.path.join(cdir, record))
        rids = REC_HEAD.findall(rtext)
        done = set(rec_ids) & set(rids)
        if rec_ids and len(done) < len(rec_ids):
            warns.append('审核记录缺 %d 条：%s' % (
                len(rec_ids) - len(done), ', '.join(sorted(set(rec_ids) - set(rids))[:5])))
        bad = [v for v in STATUS.findall(rtext)
               if v not in ('符合', '不符合', '不适用', '待核实')]
        if bad:
            errs.append('非法结论值：%s' % ', '.join(sorted(set(bad))))

    # 附录按整表分页、引用标准章按标准列表分条目：两者都没有逐条截图，不做缺图检查。
    if guess_heading(main_text) == '###' and display != 'refs' and not de:
        def has_img(i):
            if any(i in l for l in links):
                return True
            # 字母列项条目（6.2.a）：按约定共用父条款（6.2）的截图
            m = re.fullmatch(r'(\d+(?:\.\d+)*)\.[a-z]', i)
            if m and any(m.group(1) in l for l in links):
                return True
            return False
        no_img = [i for i in ids if not has_img(i)]
        if no_img:
            warns.append('%d 条没有截图：%s' % (len(no_img), ', '.join(no_img[:5])))

    ann = os.path.join(cdir, 'annotations.md')
    if os.path.isfile(ann):
        m = re.search(r'```json\s*\n([\s\S]*?)\n```', read_text(ann))
        if not m:
            errs.append('annotations.md 没有可解析的 JSON 块')
        else:
            try:
                data = json.loads(m.group(1))
                valid_sides = set(str(n) for n, _ in cols)
                for mark in data.get('marks', []):
                    if str(mark.get('side')) not in valid_sides:
                        errs.append('标注 side 无效：%s（条款 %s）' % (mark.get('side'), mark.get('id')))
                    if mark.get('id') not in ids:
                        warns.append('标注指向的条款号不存在：%s' % mark.get('id'))
            except Exception as e:
                errs.append('annotations.md JSON 解析失败：%s' % e)

    return errs, warns


def check_index(root, index_path):
    errs = []
    txt = read_text(index_path)
    m = re.search(r'```json\s*\n([\s\S]*?)\n```', txt)
    if not m:
        return ['汇总 md 没有可解析的 JSON 块']
    try:
        meta = json.loads(m.group(1))
    except Exception as e:
        return ['汇总 md JSON 解析失败：%s' % e]
    if meta.get('schema') != 2:
        errs.append('汇总 md schema 不是 2')
    for c in meta.get('chapters', []):
        cdir = os.path.join(root, c.get('dir', ''))
        if not os.path.isdir(cdir):
            errs.append('%s：目录不存在' % c.get('dir'))
            continue
        cols, record = scan_chapter(cdir)
        declared = [(int(x.get('num')), x.get('file')) for x in c.get('columns', [])]
        if sorted(declared) != sorted(cols):
            errs.append('%s：columns 与目录不一致（声明 %s，实际 %s）' % (
                c.get('dir'), declared, cols))
        if c.get('record') != record:
            errs.append('%s：record 不一致（声明 %s，实际 %s）' % (
                c.get('dir'), c.get('record'), record))
    return errs


def main():
    ap = argparse.ArgumentParser(description='拆解结果自检（schema 2 多栏）')
    ap.add_argument('--root', required=True, help='拆解目录')
    ap.add_argument('--index', default='', help='顺带核对汇总 md 与目录一致')
    ap.add_argument('--strict', action='store_true', help='有告警也返回非 0')
    args = ap.parse_args()

    if not os.path.isdir(args.root):
        print('目录不存在：%s' % args.root)
        return 2

    # 带 --index 时读各章 display，引用标准章跳过缺图检查
    displays = {}
    if args.index:
        try:
            _meta = json.loads(re.search(r'```json\s*\n([\s\S]*?)\n```', read_text(args.index)).group(1))
            displays = {c.get('dir'): c.get('display', '') for c in _meta.get('chapters', [])}
        except Exception:
            pass
    total_err = total_warn = 0
    for name in sorted(os.listdir(args.root)):
        cdir = os.path.join(args.root, name)
        if not os.path.isdir(cdir) or not re.match(r'^\d{2}(?:\.\d{2})?_', name):
            continue
        errs, warns = check_chapter(cdir, displays.get(name, ''))
        total_err += len(errs)
        total_warn += len(warns)
        flag = 'ERR ' if errs else ('WARN' if warns else ' OK ')
        print('[%s] %s' % (flag, name))
        for e in errs:
            print('       错误：' + e)
        for w in warns:
            print('       提示：' + w)

    if args.index:
        ierrs = check_index(args.root, args.index)
        total_err += len(ierrs)
        print('[%s] 汇总 md 一致性' % ('ERR ' if ierrs else ' OK '))
        for e in ierrs:
            print('       错误：' + e)

    print('\n合计：错误 %d，提示 %d' % (total_err, total_warn))
    if total_err or (args.strict and total_warn):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
