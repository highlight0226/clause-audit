# -*- coding: utf-8 -*-
r"""条款号语法：级数可配置、叶子归约、OCR 归一化。

probe.py 与 build_md.py 共用，避免两边正则再次写死成不同的级数。

约定：
  - 编号形如 6.2.2.1 或 13.1.2，段间允许空格/全角点（OCR 噪声）
  - 末尾的 (?![\dOo.]) 保证贪婪匹配到最长编号；父级编号（后面还跟点号）
    不会被当成条目 —— 这就是叶子归约，无需额外一遍扫描
  - 默认 3-3 级，保持 GB50174-2017 的既有行为完全不变
"""
import re
import unicodedata

DEFAULT_MIN_LEVEL = 3
DEFAULT_MAX_LEVEL = 3

# 编号段里允许 O/o：OCR 常把 0 认成字母，匹配后再归一化
_SEG = r'[0-9Oo０-９]{1,2}'
_DOT = r'\s*[.．]\s*'


def clause_body(min_level=DEFAULT_MIN_LEVEL, max_level=DEFAULT_MAX_LEVEL):
    """返回编号主体正则（从长到短排列，贪婪优先）"""
    alts = []
    for k in range(max_level, min_level - 1, -1):
        alts.append(_SEG + (_DOT + _SEG) * (k - 1))
    return '(?:' + '|'.join(alts) + ')'


def clause_re(min_level=DEFAULT_MIN_LEVEL, max_level=DEFAULT_MAX_LEVEL, prefix='', suffix=''):
    """条款号正则。

    group(1)=编号（含 OCR 噪声，用 norm_num 归一化），group(2)=编号后的余文。
    build_md.py 依赖 group(2) 取条目标题，probe.py 只用 group(1)。
    """
    tail = r'(?![0-9Oo０-９.．])'
    return re.compile(prefix + r'(' + clause_body(min_level, max_level) + r')' + tail + suffix)


def norm_num(text):
    """归一化编号里的 OCR 噪声：O/o→0、全角点→半角、去空格。"""
    return (unicodedata.normalize('NFKC', str(text or ''))
            .replace('．', '.')
            .replace('O', '0').replace('o', '0')
            .replace(' ', '').replace('\u3000', ''))


def level_of(num):
    """编号级数（段数）"""
    return len(re.findall(r'\d+', str(num or '')))


def is_prefix(a, b):
    """a 是否为 b 的父级编号（6.2 是 6.2.1 的父级）"""
    a, b = norm_num(a), norm_num(b)
    return bool(a) and b.startswith(a + '.')


def leaves(nums):
    """从编号集合里挑出叶子（没有任何人是它的子级）"""
    items = []
    for x in nums:
        n = norm_num(x)
        if n and n not in items:
            items.append(n)
    return [n for n in items if not any(is_prefix(n, m) for m in items if m != n)]


def expand_range(tok, max_level=DEFAULT_MAX_LEVEL):
    """展开合并说明范围：6.2.2.1～6.2.2.4 → [6.2.2.1, ..., 6.2.2.4]

    只展开「前缀相同、末段为数字」的二元范围；跨级或乱序返回原样。
    """
    tok = str(tok or '').strip()
    m = re.match(r'^(.+?)\.(\d{1,2})\s*[～~\-—－]\s*(.+?)\.(\d{1,2})$', tok)
    if not m:
        return [tok]
    p1, a, p2, b = norm_num(m.group(1)), int(m.group(2)), norm_num(m.group(3)), int(m.group(4))
    if p1 != p2 or b < a or b - a > 30:
        return [tok]
    out = [p1 + '.' + str(k) for k in range(a, b + 1)]
    return out if all(level_of(x) <= max_level for x in out) else [tok]
