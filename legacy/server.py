# -*- coding: utf-8 -*-
"""
标准条文核对工具 · 本地服务（可随文件夹复制使用）
- 数据源：任意目录中的拆解产物，每个子目录 = 一本标准
    数据根/<标准号>/NN_章名/{正文条目.md, 条文说明.md, 核对记录.md, 条文截图/}
- 目录解析优先级：--data-root > STDCHECK_DATA_ROOT > config.json >
    包内 data/拆解 > 包内 拆解 > 上级 标准文件与拆解/拆解 > 当前目录/拆解
- 可在首页切换数据根目录；切换只改内存，勾选「记住」才写回 config.json
- 只做两件事：把 md 解析成 JSON 给前端；把核对记录写回对应 核对记录.md
- 无第三方依赖，仅标准库
运行：python server.py [端口] [--port 端口] [--data-root 路径] [--std 标准号] [--open] [--save-root]
"""
import argparse
import json
import os
import re
import sys
import tempfile
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, 'web')
CONFIG = os.path.join(HERE, 'config.json')

MIME = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
        '.js': 'application/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8',
        '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
        '.svg': 'image/svg+xml', '.md': 'text/plain; charset=utf-8',
        '.pdf': 'application/pdf'}


# ---------------- 标准与目录 ----------------
STATUSES = ['符合', '不符合', '不适用', '待核实']
CHAP_RE = re.compile(r'^(\d{1,3})_(.+)$')
ENTRY_RE = re.compile(r'.+条目\.md$')


def load_config():
    try:
        with open(CONFIG, 'r', encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_config(patch):
    cfg = load_config()
    cfg.update(patch)
    fd, tmp = tempfile.mkstemp(dir=HERE, suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(tmp, CONFIG)


def _abs_user(path):
    return os.path.normpath(os.path.abspath(os.path.expanduser((path or '').strip())))


def data_root_candidates():
    """按优先级列出可能的数据根目录（不去重前保留顺序）"""
    out = []
    env = os.environ.get('STDCHECK_DATA_ROOT', '').strip()
    if env:
        out.append(_abs_user(env))
    cfg = load_config().get('data_root', '')
    if cfg:
        out.append(_abs_user(os.path.join(HERE, cfg) if not os.path.isabs(cfg) else cfg))
    out += [os.path.join(HERE, 'data', '拆解'),
            os.path.join(HERE, '拆解'),
            os.path.normpath(os.path.join(HERE, '..', '标准文件与拆解', '拆解')),
            os.path.join(os.getcwd(), '拆解')]
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(p)
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def resolve_data_root():
    """显式配置优先；显式路径不存在时继续找下一个候选"""
    for p in data_root_candidates():
        if os.path.isdir(p):
            return p
    return os.path.join(HERE, 'data', '拆解')   # 占位，等待用户在页面里指定


DATA = resolve_data_root()
SINGLE_STD = ''
_ACTIVE_STD = ''
_CHAP = {}
_SEARCH = {}


def clear_caches():
    _CHAP.clear()
    _SEARCH.clear()


def set_data_root(path, persist=False):
    """切换数据目录；既能传包含多本标准的目录，也能直接传某一本标准的目录"""
    p = _abs_user(path)
    if not p or not os.path.isdir(p):
        raise ValueError('目录不存在：%s' % (p or '（空）'))
    global DATA, SINGLE_STD, _ACTIVE_STD
    DATA = p
    SINGLE_STD = os.path.basename(p) if looks_like_standard(p) else ''
    _ACTIVE_STD = ''
    clear_caches()
    if persist:
        save_config({'data_root': p})
    return p


def root_info():
    paths = {s: doc_dir(s) for s in stds()}
    return {'current': DATA,
            'mode': 'standard' if SINGLE_STD else ('container' if paths else 'empty'),
            'single': SINGLE_STD,
            'parent': os.path.dirname(DATA) if SINGLE_STD else '',
            'standard_paths': paths,
            'config': CONFIG if os.path.exists(CONFIG) else '',
            'candidates': [{'path': p, 'exists': os.path.isdir(p)}
                           for p in data_root_candidates()]}


def _is_chapter_dir(path):
    if not os.path.isdir(path):
        return False
    try:
        return any(ENTRY_RE.match(n) for n in os.listdir(path))
    except OSError:
        return False


def looks_like_standard(path):
    """目录本身是不是一本标准（直接含 NN_章名 子目录）"""
    if not os.path.isdir(path):
        return False
    try:
        return any(_is_chapter_dir(os.path.join(path, n)) for n in os.listdir(path))
    except OSError:
        return False


if not SINGLE_STD and looks_like_standard(DATA):
    SINGLE_STD = os.path.basename(DATA)


def stds():
    """选中一本标准时只返回它；否则列出数据根目录下的所有标准"""
    if SINGLE_STD and looks_like_standard(DATA):
        return [SINGLE_STD]
    if not os.path.isdir(DATA):
        return []
    out = []
    for name in sorted(os.listdir(DATA)):
        p = os.path.join(DATA, name)
        if (not os.path.isdir(p)) or name.startswith(('_', '.')):
            continue
        try:
            if any(_is_chapter_dir(os.path.join(p, n)) for n in os.listdir(p)):
                out.append(name)
        except OSError:
            continue
    return out


def pick_std(v):
    """优先 URL/表单指定的标准，其次启动参数，再退到第一个"""
    lst = stds()
    if v in lst:
        return v
    if _ACTIVE_STD in lst:
        return _ACTIVE_STD
    return lst[0] if lst else ''


def doc_dir(std=None):
    s = std or pick_std('')
    if SINGLE_STD and s == SINGLE_STD:
        return DATA
    return os.path.join(DATA, s)


def has_origin(std):
    for base in (os.path.join(DATA, '..', '原文'),
                 os.path.join(HERE, 'data', '原文'),
                 os.path.join(HERE, '原文'),
                 os.path.join(os.getcwd(), '原文')):
        if os.path.isfile(os.path.join(base, std + '.pdf')):
            return True
    return False


def nice(t):
    return re.sub(r'附录\s*([A-Za-z0-9]+)\s*_', lambda m: '附录 %s ' % m.group(1), t or '')


def parse_status(text):
    """记录首行的 **结论**：X —— 只认四种值，其他一律视为未填"""
    m = re.search(r'\*\*结论\*\*\s*[：:]\s*(不符合|不适用|待核实|符合)', text or '')
    return m.group(1) if m else ''


def chapter_body_file(path):
    """正文章用 正文条目.md；附录章用 附录X条目.md 等任意 *条目.md"""
    try:
        names = os.listdir(path)
    except OSError:
        return ''
    if '正文条目.md' in names:
        return '正文条目.md'
    cands = sorted(n for n in names if ENTRY_RE.match(n))
    return cands[0] if cands else ''


def chapters(std=None):
    out = []
    root = doc_dir(std)
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        m = CHAP_RE.match(name)
        if not m or not os.path.isdir(p):
            continue
        body = chapter_body_file(p)
        if not body:
            continue
        out.append({'dir': name, 'num': m.group(1), 'title': m.group(2),
                    'appendix': body != '正文条目.md', 'body_file': body})
    return out


def chap_map(std=None):
    std = std or pick_std('')
    key = (DATA, std)
    if key not in _CHAP:
        _CHAP[key] = {c['dir']: c for c in chapters(std)}
    return _CHAP[key]


# ---------------- 解析 ----------------
def split_table(lines, i):
    rows = []
    while i < len(lines) and lines[i].startswith('|'):
        ln = lines[i]
        if not re.match(r'^\|[\s\-:|]+\|$', ln.strip()):
            rows.append([c.strip() for c in ln.strip().strip('|').split('|')])
        i += 1
    return rows, i


RANGE = re.compile(r'^(\d{1,2}\.\d{1,2})\.(\d{1,2})\s*[～~\-—－]\s*(\d{1,2}\.\d{1,2})\.(\d{1,2})$')


def expand_ids(tok):
    """合并标题展开：13.1.2～13.1.4 / 13.1.2、13.1.3 / 13.1.2~13.1.4"""
    tok = (tok or '').strip()
    parts = [x.strip() for x in re.split(r'[、，,]', tok) if x.strip()]
    if len(parts) > 1:
        out = []
        for x in parts:
            out.extend(expand_ids(x))
        return out
    m = RANGE.match(tok)
    if not m:
        return [tok]
    sec_a, a, sec_b, b = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
    if sec_a != sec_b or b < a or b - a > 30:
        return [tok]
    return ['%s.%d' % (sec_a, k) for k in range(a, b + 1)]


def parse_entries(text):
    """正文条目.md / 条文说明.md → {title, meta, sections, entries}"""
    lines = text.splitlines()
    title = lines[0].lstrip('# ').strip() if lines else ''
    meta, sections, entries = [], [], []
    cur, cur_sec = None, None
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith('# ') and not ln.startswith('## '):
            i += 1
            continue
        if ln.startswith('## '):
            m = re.match(r'^##\s+(\S+)\s*(.*)$', ln)
            if m:
                cur_sec = m.group(1)
                sections.append({'num': cur_sec, 'name': m.group(2).strip()})
            i += 1
            continue
        if ln.startswith('### '):
            m = re.match(r'^###\s+(\S+)\s*(.*)$', ln)
            if m:
                cur = {'id': m.group(1), 'ids': expand_ids(m.group(1)),
                       'title': ln[4:].strip(),
                       'section': cur_sec, 'blocks': [], 'images': []}
                entries.append(cur)
            i += 1
            continue
        if ln.startswith('> '):
            meta.append(ln[2:].strip())
            i += 1
            continue
        if ln.startswith('|') and cur:
            rows, i = split_table(lines, i)
            if rows:
                cur['blocks'].append({'t': 'table', 'rows': rows})
            continue
        if ln.startswith('**表 ') and cur:
            cur['blocks'].append({'t': 'cap', 'v': ln.strip().strip('*').strip()})
            i += 1
            continue
        if ln.startswith('原文截图：') and cur:
            for nm, path in re.findall(r'\[([^\]]+)\]\(([^)]+)\)', ln):
                cur['images'].append({'name': nm, 'path': path})
            m = re.search(r'（PDF\s*([^）]*)）', ln)
            cur['page'] = (m.group(1).strip() if m else '')
            i += 1
            continue
        if cur:
            links = re.findall(r'\[([^\]]+)\]\(([^)]+\.png)\)', ln)
            if links and ln.strip().startswith(('- [', '[')):
                for nm, path in links:
                    cur['images'].append({'name': nm, 'path': path})
                i += 1
                continue
        if ln.strip() and cur:
            cur['blocks'].append({'t': 'p', 'v': ln.strip()})
        i += 1
    return {'title': title, 'meta': meta, 'sections': sections, 'entries': entries}


def parse_appendix(text):
    title = text.splitlines()[0].lstrip('# ').strip()
    entries, meta = [], []
    cur = None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith('## '):
            name = ln[3:].strip()
            cur = {'id': name, 'title': name, 'section': name, 'blocks': [], 'images': []}
            entries.append(cur)
            i += 1
            continue
        if ln.startswith('> '):
            meta.append(ln[2:].strip())
            i += 1
            continue
        if ln.startswith('- [') and cur:
            for nm, path in re.findall(r'\[([^\]]+)\]\(([^)]+)\)', ln):
                cur['images'].append({'name': nm, 'path': path})
            m = re.search(r'（PDF\s*([^）]*)）', ln)
            if m:
                cur['blocks'].append({'t': 'p', 'v': 'PDF ' + m.group(1).strip()})
            i += 1
            continue
        if ln.startswith('|') and cur:
            rows, i = split_table(lines, i)
            if rows:
                cur['blocks'].append({'t': 'table', 'rows': rows})
            continue
        if ln.strip() and cur:
            cur['blocks'].append({'t': 'p', 'v': ln.strip()})
        i += 1
    return {'title': title, 'meta': meta, 'sections': [], 'entries': entries}


def parse_record(text):
    recs, cur = {}, None
    for ln in text.splitlines():
        m = re.match(r'^##\s+(\S+)\s*$', ln)
        if m:
            cur = m.group(1)
            recs[cur] = []
        elif cur is not None:
            recs[cur].append(ln)
    return {k: '\n'.join(v).strip() for k, v in recs.items()}


def read(path):
    if not os.path.exists(path):
        return ''
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def sort_key(k):
    parts = re.findall(r'\d+', k)
    return ([int(x) for x in parts], k) if parts else ([10 ** 6], k)


def block_text(blocks):
    """段落 + 表格单元格拉平成纯文本，供检索用"""
    out = []
    for b in blocks or []:
        if b['t'] == 'p':
            out.append(b['v'])
        elif b['t'] == 'table':
            for row in b.get('rows', []):
                out.append(' '.join(c for c in row if c))
    return '\n'.join(out)


_SEARCH = {}


def search_index(std=None):
    """全章索引，按文件 mtime 失效重建；每个数据根 + 标准各存一份"""
    std = std or pick_std('')
    key = (DATA, std)
    slot = _SEARCH.setdefault(key, {'sig': None, 'rows': []})
    root = doc_dir(std)
    sig = []
    for c in chapters(std):
        d = os.path.join(root, c['dir'])
        for fn in (c['body_file'], '条文说明.md', '核对记录.md'):
            p = os.path.join(d, fn)
            if os.path.exists(p):
                st = os.stat(p)
                sig.append((p, st.st_mtime_ns, st.st_size))
    sig = tuple(sig)
    if slot['sig'] == sig:
        return slot['rows']

    rows = []
    for c in chapters(std):
        d = os.path.join(root, c['dir'])
        if c['appendix']:
            body = parse_appendix(read(os.path.join(d, c['body_file'])))
            notes = {}
        else:
            body = parse_entries(read(os.path.join(d, '正文条目.md')))
            notes = {}
            for ne in parse_entries(read(os.path.join(d, '条文说明.md')))['entries']:
                for k in ne.get('ids') or [ne['id']]:
                    notes[k] = ne
        recs = parse_record(read(os.path.join(d, '核对记录.md')))
        secs = {x['num']: x['name'] for x in body.get('sections', [])}
        for e in body['entries']:
            n = notes.get(e['id'])
            rows.append({
                'dir': c['dir'], 'num': c['num'], 'ctitle': nice(c['title']),
                'id': e['id'],
                'name': e['title'][len(e['id']):].strip() if e['title'].startswith(e['id'])
                        else e['title'].strip(),
                'section': e.get('section') or '',
                'secname': secs.get(e.get('section') or '', ''),
                'body': block_text(e['blocks']),
                'note': block_text(n['blocks']) if n else '',
                'status': parse_status(recs.get(e['id'], '')),
            })
    slot['sig'], slot['rows'] = sig, rows
    return rows


def snippet(text, terms, width=46):
    low = (text or '').lower()
    pos = -1
    for t in terms:
        p = low.find(t)
        if p >= 0 and (pos < 0 or p < pos):
            pos = p
    if pos < 0:
        return (text or '')[:width * 2].replace('\n', ' ')
    a, b = max(0, pos - width), min(len(text), pos + width)
    s = text[a:b].replace('\n', ' ')
    return ('…' if a > 0 else '') + s + ('…' if b < len(text) else '')


def write_record(path, header, recs):
    out = [header, '']
    for k in sorted(recs, key=sort_key):
        v = recs[k].strip()
        if not v:
            continue
        out.append('## ' + k)
        out.append('')
        out.append(v)
        out.append('')
    data = '\n'.join(out).rstrip() + '\n'
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
        f.write(data)
    os.replace(tmp, path)


def chapter_payload(dirname, std=None):
    std = std or pick_std('')
    c = chap_map(std).get(dirname)
    if not c:
        return None
    d = os.path.join(doc_dir(std), dirname)
    if c['appendix']:
        body = parse_appendix(read(os.path.join(d, c['body_file'])))
        note = {'title': '', 'meta': [], 'sections': [], 'entries': []}
    else:
        body = parse_entries(read(os.path.join(d, c['body_file'])))
        note = parse_entries(read(os.path.join(d, '条文说明.md')))
    recs = parse_record(read(os.path.join(d, '核对记录.md')))
    notes = {}
    for ne in note['entries']:
        for k in ne.get('ids') or [ne['id']]:
            notes[k] = ne
    entries = []
    for e in body['entries']:
        n = notes.get(e['id'])
        entries.append({'id': e['id'], 'title': e['title'], 'section': e['section'],
                        'blocks': e['blocks'], 'images': e['images'], 'page': e.get('page', ''),
                        'note': None if not n else {'blocks': n['blocks'], 'images': n['images'],
                                                    'page': n.get('page', ''),
                                                    'ids': n.get('ids') or [n['id']],
                                                    'range': n['id']},
                        'record': recs.get(e['id'], ''),
                        'status': parse_status(recs.get(e['id'], ''))})
    return {'std': std, 'dir': dirname, 'num': c['num'], 'title': c['title'],
            'appendix': c['appendix'],
            'body_title': body['title'], 'meta': body['meta'],
            'note_meta': note['meta'], 'sections': body['sections'], 'entries': entries,
            'record_header': '# 核对记录 · %s %s' % (c['num'], nice(c['title'])),
            'filled': sum(1 for e in entries if e['record'].strip())}


# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = 'StdCheck/2.0'

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _body_json(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n).decode('utf-8'))

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)
        qs = urllib.parse.parse_qs(u.query)
        std = pick_std((qs.get('std') or [''])[0])
        if path in ('/', '/index.html'):
            return self._file(os.path.join(WEB, 'index.html'))
        if re.match(r'^/[\w.-]+\.html$', path):
            cand = os.path.join(WEB, path.lstrip('/'))
            if os.path.isfile(cand):
                return self._file(cand)
        if path.startswith('/static/'):
            return self._file(os.path.join(WEB, path[8:]))
        if path == '/api/root':
            return self._json(root_info())
        if path == '/api/standards':
            out = [{'id': s, 'chapters': len(chapters(s)), 'has_origin': has_origin(s),
                    'path': doc_dir(s)} for s in stds()]
            return self._json({'current': std, 'items': out})
        if path == '/api/index':
            root = doc_dir(std)
            out = []
            for c in chapters(std):
                d = os.path.join(root, c['dir'])
                rec = parse_record(read(os.path.join(d, '核对记录.md')))
                body = (parse_appendix(read(os.path.join(d, c['body_file'])))
                        if c['appendix'] else
                        parse_entries(read(os.path.join(d, c['body_file']))))
                total = len(body['entries'])
                st = {'符合': 0, '不符合': 0, '不适用': 0, '待核实': 0}
                for e in body['entries']:
                    s = parse_status(rec.get(e['id'], ''))
                    if s:
                        st[s] += 1
                marked = sum(1 for e in body['entries'] if rec.get(e['id'], '').strip())
                filled = st['符合'] + st['不符合'] + st['不适用']   # 待核实不计入已判定
                note = 0
                if not c['appendix']:
                    note = len(parse_entries(read(os.path.join(d, '条文说明.md')))['entries'])
                out.append({'dir': c['dir'], 'num': c['num'], 'title': c['title'],
                            'appendix': c['appendix'], 'total': total, 'note': note,
                            'filled': filled, 'marked': marked, 'status': st})
            return self._json(out)
        if path == '/api/search':
            q = (qs.get('q') or [''])[0].strip()
            if not q:
                return self._json({'q': q, 'total': 0, 'results': [], 'chapters': []})
            terms = [t.lower() for t in q.split()]
            hits, chap = [], {}
            for r in search_index(std):
                hay = (r['id'] + ' ' + r['name'] + '\n' + r['body'] + '\n' + r['note']).lower()
                if not all(t in hay for t in terms):
                    continue
                src = r['note'] if all(t in r['note'].lower() for t in terms) and r['note'] else r['body']
                hits.append({'dir': r['dir'], 'num': r['num'], 'ctitle': r['ctitle'],
                             'id': r['id'], 'name': r['name'], 'secname': r['secname'],
                             'status': r['status'],
                             'snippet': snippet(src or r['body'], terms)})
                chap[r['dir']] = chap.get(r['dir'], 0) + 1
            return self._json({'q': q, 'total': len(hits), 'results': hits[:80],
                               'chapters': [{'dir': k, 'n': v} for k, v in chap.items()]})
        if path == '/api/chapter':
            d = (qs.get('dir') or [''])[0]
            payload = chapter_payload(d, std)
            if not payload:
                return self._json({'error': 'not found'}, 404)
            return self._json(payload)
        if path.startswith('/doc/'):
            rest = path[5:]
            head, _, rel = rest.partition('/')
            if rel and head in stds():
                base = doc_dir(head)
            else:
                base, rel = doc_dir(std), rest
            full = os.path.normpath(os.path.join(base, rel))
            base_n = os.path.normcase(os.path.normpath(base))
            full_n = os.path.normcase(full)
            if full_n != base_n and not full_n.startswith(base_n + os.sep):
                return self._send(403, 'forbidden', 'text/plain')
            return self._file(full)
        return self._send(404, 'not found', 'text/plain')

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path not in ('/api/record', '/api/root'):
            return self._json({'error': 'not found'}, 404)
        try:
            data = self._body_json()
        except Exception:
            return self._json({'error': 'bad json'}, 400)
        if u.path == '/api/root':
            try:
                set_data_root(data.get('path') or '', bool(data.get('persist')))
            except ValueError as e:
                return self._json({'error': str(e)}, 400)
            std = pick_std(data.get('std') or '')
            return self._json({'ok': True, 'root': DATA, 'current': std,
                               'standards': [{'id': s, 'chapters': len(chapters(s))}
                                             for s in stds()]})
        std = pick_std(data.get('std') or '')
        dirname, item, text = data.get('dir'), data.get('id'), data.get('text', '')
        c = chap_map(std).get(dirname)
        if not c or not item:
            return self._json({'error': 'bad params'}, 400)
        path = os.path.join(doc_dir(std), dirname, '核对记录.md')
        recs = parse_record(read(path))
        recs[item] = (text or '').strip()
        write_record(path, '# 核对记录 · %s %s' % (c['num'], nice(c['title'])), recs)
        return self._json({'ok': True, 'id': item,
                           'status': parse_status(recs[item]),
                           'filled': sum(1 for v in recs.values() if v.strip())})

    def _file(self, full):
        if not os.path.isfile(full):
            return self._send(404, 'not found', 'text/plain')
        ext = os.path.splitext(full)[1].lower()
        with open(full, 'rb') as f:
            body = f.read()
        self.send_response(200)
        self.send_header('Content-Type', MIME.get(ext, 'application/octet-stream'))
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description='标准条文核对工具（数据目录可配置）')
    ap.add_argument('port', nargs='?', type=int, default=None, help='端口，默认 8765')
    ap.add_argument('--port', dest='port_opt', type=int, default=None, help='端口（命名参数）')
    ap.add_argument('--data-root', dest='data_root', help='拆解产物根目录')
    ap.add_argument('--std', help='默认打开的标准号')
    ap.add_argument('--open', action='store_true', default=None, help='启动后打开浏览器')
    ap.add_argument('--save-root', action='store_true', help='把 --data-root 写入 config.json')
    a = ap.parse_args(argv)

    cfg = load_config()
    if a.data_root:
        try:
            set_data_root(a.data_root, a.save_root)
        except ValueError as e:
            print('数据目录无效：%s' % e)
            return 2
    elif a.save_root:
        save_config({'data_root': DATA})
    global _ACTIVE_STD
    _ACTIVE_STD = a.std or ''

    port = a.port_opt or a.port or int(cfg.get('port') or 8765)
    open_browser = a.open if a.open is not None else bool(cfg.get('open_browser', False))
    lst = stds()
    if _ACTIVE_STD not in lst:
        _ACTIVE_STD = lst[0] if lst else ''

    srv = None
    for p in range(port, port + 20):
        try:
            srv = ThreadingHTTPServer(('127.0.0.1', p), Handler)
            port = p
            break
        except OSError:
            continue
    if not srv:
        print('端口被占用，未能启动')
        return 1
    url = 'http://127.0.0.1:%d/' % port
    print('核对工具已启动： %s' % url)
    print('数据目录：%s%s' % (DATA, '（单标准：%s）' % SINGLE_STD if SINGLE_STD else ''))
    if lst:
        print('已拆解标准：%s' % '、'.join(lst))
        print('章节数：%s' % '，'.join('%s %d 章' % (s, len(chapters(s))) for s in lst))
    else:
        print('该目录下未发现拆解产物；可在首页「数据目录」中指定其他目录。')
    print('（按 Ctrl+C 停止）')
    if open_browser:
        import threading, webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\n已停止')
    return 0


if __name__ == '__main__':
    main()
