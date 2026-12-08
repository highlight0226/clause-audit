# -*- coding: utf-8 -*-
r"""多形式多级编号语法层。

把「条款号」抽象成段序列，每段有类型和值，从而统一处理：
    6.2.2.1     数字多级
    7.3.a       数字 + 字母列项
    A.1         附录 + 数字
    ① ②         圈号
    （1）        括号数字
    6.2.1～6.2.3 范围

对外接口（与 clause_num.py 平行，可单独使用）：
    parse_id(text)      → ClauseId | None     从文本开头识别编号
    parse_any(text)     → ClauseId | None     在文本任意位置找编号
    norm_id(id)         → 规范字符串（作 join 主键）
    compare_id(a,b)     → 排序
    parent_id(id)       → 父级
    chain_id(id)        → 从根到自身
    is_prefix_id(a,b)   → a 是否为 b 的祖先
    leaf_ids(ids)       → 叶子归约
    expand_id_range(t)  → 范围展开
    build_tree(ids)     → 目录树

设计约定：
  - 段类型 num / alpha / roman / cn / circled / bracket
  - 归一化：num/roman/cn/circled → 整数；alpha → 小写字母；bracket 保留括号语义
  - norm 用 '.' 连接段的 key：num→'6'，alpha→'a'，roman→'r4'，cn→'c4'，circled→'o4'
  - raw 原样保留，显示用；norm 只用于比较与 join
"""
import re
import unicodedata
from dataclasses import dataclass
from typing import Optional, Tuple, List, Sequence


@dataclass(frozen=True)
class Seg:
    kind: str
    value: object
    raw: str

    @property
    def key(self) -> str:
        if self.kind == 'num':
            return str(self.value)
        if self.kind == 'alpha':
            return str(self.value).lower()
        if self.kind == 'bracket':
            return 'b' + str(self.value)
        return {'roman': 'r', 'cn': 'c', 'circled': 'o'}.get(self.kind, 'x') + str(self.value)

    def __str__(self):
        return self.raw


@dataclass(frozen=True)
class ClauseId:
    segs: Tuple[Seg, ...]
    raw: str = ''

    @property
    def norm(self) -> str:
        return '.'.join(s.key for s in self.segs)

    @property
    def depth(self) -> int:
        return len(self.segs)

    def __str__(self):
        return self.raw or self.norm

    def __hash__(self):
        return hash(self.norm)

    def __eq__(self, other):
        return isinstance(other, ClauseId) and self.norm == other.norm


# 段 token：按优先级排列，避免字母被罗马数字吞掉
_CIRCLED_MAP = {c: i + 1 for i, c in enumerate('①②③④⑤⑥⑦⑧⑨⑩')}
_ROMAN_MAP = {'Ⅰ': 1, 'Ⅱ': 2, 'Ⅲ': 3, 'Ⅳ': 4, 'Ⅴ': 5, 'Ⅵ': 6,
              'Ⅶ': 7, 'Ⅷ': 8, 'Ⅸ': 9, 'Ⅹ': 10,
              'ⅰ': 1, 'ⅱ': 2, 'ⅲ': 3, 'ⅳ': 4, 'ⅴ': 5, 'ⅵ': 6,
              'ⅶ': 7, 'ⅷ': 8, 'ⅸ': 9, 'ⅹ': 10}
_CN_DIGIT = {'零': 0, '〇': 0, '一': 1, '二': 2, '三': 3, '四': 4,
             '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '两': 2}
_CN_UNIT = {'十': 10, '百': 100}


def cn_to_int(s: str) -> Optional[int]:
    """中文数字转整数：十二 → 12，二十五 → 25。"""
    total, cur = 0, 0
    for ch in s:
        if ch in _CN_DIGIT:
            cur = _CN_DIGIT[ch]
        elif ch in _CN_UNIT:
            unit = _CN_UNIT[ch]
            total += (cur or 1) * unit
            cur = 0
        else:
            return None
    return total + cur if total or cur else None


_SEG_TOKEN = re.compile(
    r'^(?:'
    r'(?P<circled>[①②③④⑤⑥⑦⑧⑨⑩])'
    r'|(?P<roman>[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅰⅱⅲⅳⅴⅵⅶⅷⅸⅹ]+)'
    r'|(?P<num>\d{1,3})'
    r'|(?P<alpha>[A-Za-z])'
    r'|(?P<cn>[零〇一二三四五六七八九十百两]{1,6}(?=[、.．)）]|$))'
    r')'
)
_SEP = re.compile(r'^[.．。、\s\-－—_]+')
_BRACKET_HEAD = re.compile(r'^[（(]')
_BRACKET_TAIL = re.compile(r'^[)）]')
_RANGE_SEP = re.compile(r'\s*[～~—－]\s*|\s+-\s+')


def _seg_from_match(m) -> Optional[Seg]:
    if m.group('circled'):
        c = m.group('circled')
        return Seg('circled', _CIRCLED_MAP[c], c)
    if m.group('roman'):
        s = m.group('roman')
        v = 0
        for ch in s:
            v = v * 10 + _ROMAN_MAP[ch] if ch in ('Ⅹ', 'ⅹ') and v else v + _ROMAN_MAP[ch]
        return Seg('roman', v or _ROMAN_MAP[s[0]], s)
    if m.group('num'):
        s = m.group('num')
        return Seg('num', int(s), s)
    if m.group('cn'):
        s = m.group('cn')
        v = cn_to_int(s)
        return Seg('cn', v, s) if v is not None else None
    if m.group('alpha'):
        s = m.group('alpha')
        return Seg('alpha', s.lower(), s)
    return None


def _consume(text: str, segs: List[Seg], allow_bracket: bool = True) -> Tuple[List[Seg], str]:
    """从 text 开头反复消费 段 + 分隔符。"""
    s = text
    if allow_bracket and _BRACKET_HEAD.match(s):
        s = s[_BRACKET_HEAD.match(s).end():]
        segs.append(Seg('bracket', 0, '('))
    while s:
        m = _SEG_TOKEN.match(s)
        if not m:
            break
        seg = _seg_from_match(m)
        if not seg:
            break
        segs.append(seg)
        s = s[m.end():]
        # 右括号：若此前有未闭合的左括号，则闭合它；否则作为段后缀吞掉。
        if allow_bracket and _BRACKET_TAIL.match(s):
            opens = [i for i, x in enumerate(segs)
                     if x.kind == 'bracket' and x.raw == '(']
            closes = sum(1 for x in segs if x.kind == 'bracket' and x.raw == ')')
            if len(opens) > closes:
                segs.append(Seg('bracket', 0, ')'))
            s = s[1:]
        sep = _SEP.match(s)
        if not sep:
            break
        s = s[sep.end():]
        # 编号后跟中文正文，中文数字段容易误吃正文首字；只在数字段后允许中文段。
        if segs[-1].kind == 'cn' and len(segs) > 1:
            break
    return segs, s


def parse_id(text: str) -> Optional[ClauseId]:
    """从文本开头识别编号，返回 (ClauseId, 余文) 中的 ClauseId。"""
    if not text:
        return None
    s = str(text).replace('．', '.').replace('０', '0').replace('１', '1') \
        .replace('２', '2').replace('３', '3').replace('４', '4').replace('５', '5') \
        .replace('６', '6').replace('７', '7').replace('８', '8').replace('９', '9')
    segs, _ = _consume(s, [])
    if not segs or len(segs) > 12:
        return None
    # 括号必须成对
    if sum(1 for x in segs if x.kind == 'bracket' and x.raw == '(') != \
       sum(1 for x in segs if x.kind == 'bracket' and x.raw == ')'):
        return None
    return ClauseId(tuple(segs), str(text).strip()[:40])


def match_id(text: str) -> Optional[Tuple[ClauseId, str]]:
    """从文本开头识别编号，返回 (编号, 余文)。"""
    if not text:
        return None
    s = str(text).replace('．', '.').replace('０', '0').replace('１', '1') \
        .replace('２', '2').replace('３', '3').replace('４', '4').replace('５', '5') \
        .replace('６', '6').replace('７', '7').replace('８', '8').replace('９', '9')
    segs, rest = _consume(s, [])
    if not segs or len(segs) > 12:
        return None
    if sum(1 for x in segs if x.kind == 'bracket' and x.raw == '(') != \
       sum(1 for x in segs if x.kind == 'bracket' and x.raw == ')'):
        return None
    return ClauseId(tuple(segs), s[:len(s) - len(rest)].strip()), rest


def parse_any(text: str) -> Optional[ClauseId]:
    """在文本任意位置找第一个编号（用于从正文抽取交叉引用）。"""
    s = str(text).replace('．', '.')
    for i in range(len(s)):
        if not (s[i].isdigit() or s[i].isalpha() or s[i] in '（(' or s[i] in _CIRCLED_MAP or s[i] in _ROMAN_MAP):
            continue
        if i and (s[i - 1].isalnum() or s[i - 1] == '.'):
            continue
        got = match_id(s[i:])
        if got and got[0].depth >= 2:
            return got[0]
    return None


def norm_id(x) -> str:
    if isinstance(x, ClauseId):
        return x.norm
    got = parse_id(str(x))
    return got.norm if got else str(x).strip()


def compare_id(a, b) -> List:
    """按段类型与值排序，段数短的在前。"""
    ka = parse_id(a) if not isinstance(a, ClauseId) else a
    kb = parse_id(b) if not isinstance(b, ClauseId) else b
    ka, kb = ka or ClauseId((), str(a)), kb or ClauseId((), str(b))
    for sa, sb in zip(ka.segs, kb.segs):
        if sa.kind != sb.kind:
            return [-1 if sa.kind < sb.kind else 1]
        if sa.value != sb.value:
            return [-1 if sa.value < sb.value else 1]
    return [-1 if ka.depth < kb.depth else (1 if ka.depth > kb.depth else 0)]


def parent_id(x) -> Optional[ClauseId]:
    got = parse_id(x) if not isinstance(x, ClauseId) else x
    if not got or got.depth < 2:
        return None
    return ClauseId(got.segs[:-1], got.raw.rsplit('.', 1)[0])


def chain_id(x) -> List[ClauseId]:
    got = parse_id(x) if not isinstance(x, ClauseId) else x
    if not got:
        return []
    return [ClauseId(got.segs[:i], got.raw) for i in range(1, got.depth + 1)]


def is_prefix_id(a, b) -> bool:
    ga = parse_id(a) if not isinstance(a, ClauseId) else a
    gb = parse_id(b) if not isinstance(b, ClauseId) else b
    if not ga or not gb or ga.depth >= gb.depth:
        return False
    return ga.segs == gb.segs[:ga.depth]


def leaf_ids(ids: Sequence) -> List[ClauseId]:
    """叶子归约：没有任何编号是某编号的后代。"""
    parsed = [(parse_id(x) if not isinstance(x, ClauseId) else x) for x in ids]
    parsed = [x for x in parsed if x and x.norm]
    uniq = []
    for x in parsed:
        if x.norm not in {u.norm for u in uniq}:
            uniq.append(x)
    return [x for x in uniq if not any(is_prefix_id(x, y) for y in uniq if y.norm != x.norm)]


def expand_id_range(tok: str) -> List[str]:
    """展开 6.2.1～6.2.3 这类末段数字范围。"""
    s = str(tok or '').strip()
    m = _RANGE_SEP.search(s)
    if not m:
        return [s]
    left, right = s[:m.start()].strip(), s[m.end():].strip()
    a, b = parse_id(left), parse_id(right)
    if not a or not b or a.segs[:-1] != b.segs[:-1]:
        return [s]
    sa, sb = a.segs[-1], b.segs[-1]
    if sa.kind != sb.kind or not isinstance(sa.value, int) or not isinstance(sb.value, int):
        return [s]
    if sb.value < sa.value or sb.value - sa.value > 50:
        return [s]
    prefix = ''.join(str(x.raw) + '.' for x in a.segs[:-1])
    return [prefix + str(v) for v in range(sa.value, sb.value + 1)]


def build_tree(ids: Sequence, names: Optional[dict] = None) -> List[dict]:
    """生成目录树：[{id,norm,name,children,leaf}]。"""
    names = names or {}
    parsed = [(parse_id(x) if not isinstance(x, ClauseId) else x) for x in ids]
    parsed = [x for x in parsed if x and x.norm]
    root, index = [], {}
    for x in sorted(parsed, key=lambda c: compare_id(c, c)):
        pass
    parsed.sort(key=lambda c: [(_kind_order(s.kind), s.value if isinstance(s.value, int) else str(s.value))
                               for s in c.segs])
    for x in parsed:
        node = {'id': str(x), 'norm': x.norm, 'name': names.get(x.norm, ''),
                'children': [], 'leaf': True, 'depth': x.depth}
        index[x.norm] = node
        if x.depth > 1:
            p = parent_id(x)
            pn = index.get(p.norm) if p else None
            if pn:
                pn['children'].append(node)
                pn['leaf'] = False
                continue
        root.append(node)
    return root


def _kind_order(kind: str) -> int:
    return {'bracket': 0, 'num': 1, 'alpha': 2, 'circled': 3, 'cn': 4, 'roman': 5}.get(kind, 9)


def flatten_tree(tree: Sequence[dict]) -> List[dict]:
    out = []
    def walk(nodes, depth=1):
        for n in nodes:
            out.append({**n, 'level': depth})
            walk(n['children'], depth + 1)
    walk(tree)
    return out


# ---------------------------------------------------------------------------
# 子级编号方案：同一父级下可以用不同形式（6.2.1 下 a/b/c，6.2.2 下 6.2.2.1）
# ---------------------------------------------------------------------------

SCHEME_KINDS = {'num', 'alpha', 'roman', 'cn', 'circled', 'bracket'}
# 父级编号 → 子级形式。声明后，孤立子项（如 a）会被补全成 父级+子项。
CHILD_SCHEMES = {}


def set_child_scheme(parent, scheme, child_prefix=''):
    """声明某父级下的子项编号形式。

    parent: '6.2.1'；scheme: alpha/num/...；child_prefix: 子项前缀（多为 ''）
    """
    if scheme not in SCHEME_KINDS:
        raise ValueError('未知子级编号形式：%s' % scheme)
    key = norm_id(parent)
    CHILD_SCHEMES[key] = {'scheme': scheme, 'prefix': child_prefix.strip()}


def load_schemes(path):
    """从 JSON 载入方案表：{"6.2.1":"alpha","6.2.2":"num"}。"""
    import json
    data = json.load(open(path, encoding='utf-8'))
    CHILD_SCHEMES.clear()
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, dict):
                set_child_scheme(k, v.get('scheme', 'num'), v.get('prefix', ''))
            else:
                set_child_scheme(k, v)
    return dict(CHILD_SCHEMES)


def child_id(parent, token):
    """按父级声明把子项 token 补全成完整 ClauseId。

    parent='6.2.1', token='a' → 6.2.1.a（depth 4）
    parent='6.2.2', token='6.2.2.1' → 原样（已是完整编号）
    """
    p = parse_id(parent) if not isinstance(parent, ClauseId) else parent
    if not p:
        return parse_id(token)
    t = str(token or '').strip()
    # 已经是带父级前缀的完整编号，直接返回
    got = parse_id(t)
    if got and got.depth > p.depth:
        return got
    if got and got.depth == p.depth and got.segs == p.segs:
        return got
    scheme = CHILD_SCHEMES.get(p.norm, {}).get('scheme')
    prefix = CHILD_SCHEMES.get(p.norm, {}).get('prefix', '')
    if prefix and t.startswith(prefix):
        t = t[len(prefix):]
    if not scheme:
        return parse_id(p.norm + '.' + t) if t else None
    seg = None
    if scheme == 'num' and t.isdigit():
        seg = Seg('num', int(t), t)
    elif scheme == 'alpha' and len(t) == 1 and t.isalpha():
        seg = Seg('alpha', t.lower(), t)
    elif scheme == 'circled' and t in _CIRCLED_MAP:
        seg = Seg('circled', _CIRCLED_MAP[t], t)
    elif scheme == 'roman' and all(c in _ROMAN_MAP for c in t):
        v = sum(_ROMAN_MAP[c] for c in t)
        seg = Seg('roman', v, t)
    elif scheme == 'cn':
        v = cn_to_int(t)
        if v is not None:
            seg = Seg('cn', v, t)
    if seg is None:
        return parse_id(p.norm + '.' + t) if t else None
    return ClauseId(p.segs + (seg,), (p.raw + '.' + t).strip())


def detect_sibling_scheme_conflicts(items):
    """检测兄弟条款的子项编号形式不一致。

    典型：6.2.1 下是 a/b/c，6.2.2 下却是 6.2.2.1 —— 两者是兄弟，
    各自内部统一，但同一层的子项写法不同，容易被当成同一体系处理。

    返回 [{parent, children:{child_id:kind}}]
    """
    parsed = [(parse_id(x) if not isinstance(x, ClauseId) else x) for x in items]
    parsed = [x for x in parsed if x and x.depth >= 3]
    by_grand = {}
    for x in parsed:
        p = parent_id(x)
        if not p:
            continue
        gp = parent_id(p)
        if not gp:
            continue
        by_grand.setdefault(gp.norm, {}).setdefault(p.norm, set()).add(x.segs[-1].kind)
    out = []
    for gn, kids in by_grand.items():
        patterns = {}
        for cn, kinds in kids.items():
            key = tuple(sorted(kinds))
            patterns.setdefault(key, []).append(cn)
        if len(patterns) > 1:
            out.append({'parent': gn,
                        'patterns': [{'kinds': list(k), 'children': v[:8]}
                                     for k, v in patterns.items()]})
    return out


def detect_mixed_children(items):
    """检测同一父级下是否混用多种子级编号形式。

    返回 [{parent, kinds:[...], samples:{kind:[id,...]}}]
    """
    parsed = [(parse_id(x) if not isinstance(x, ClauseId) else x) for x in items]
    parsed = [x for x in parsed if x and x.depth >= 2]
    by_parent = {}
    for x in parsed:
        p = parent_id(x)
        if not p:
            continue
        kind = x.segs[-1].kind
        by_parent.setdefault(p.norm, {'parent': p, 'samples': {}})['samples'].setdefault(kind, []).append(str(x))
    out = []
    for pn, info in by_parent.items():
        kinds = sorted(info['samples'])
        if len(kinds) > 1:
            out.append({'parent': pn,
                        'parent_raw': str(info['parent']),
                        'kinds': kinds,
                        'samples': {k: v[:5] for k, v in info['samples'].items()}})
    return out
