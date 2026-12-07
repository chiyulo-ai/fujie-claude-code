# 用途：啟動器、hook、狀態列、看門共用的函式：找根、路徑、卡解析、額度、設定值、執行期檔讀寫、行程存活
# 用法：import common（hook 同夾直接 import；launch.py、watch.py 以路徑載入）；不單獨執行
# 結束碼：無（函式庫）。欄位定義見 20_shared\10_agents\claude-code\README.md
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_KEYS = ('now', 'next', 'waiting', 'open', 'running', 'notes')
EMPTY_WORDS = {'', '無', '-', '--', 'none', 'n/a', 'na', '（無）', '(無)', '沒有', 'tbd'}
BLOCKED_WORDS = ('遭擋', '已擋', '擋下', '待使用者', '等使用者', '使用者決定', '使用者定', '待你定',
                 '待決定', '要你決定', 'blocked', '見 open', '見open',
                 'waiting on user', 'user to decide', 'to decide')   # en
ROLE_DEFAULT_HANDOFF = {'lead': 170000, 'sub-lead': 170000}
DEFAULT_HANDOFF = 200000
NO_HANDOFF_ROLES = ('worker', 'reviewer')   # they auto-compact instead (ct-06, ct-07)
ROLES = ('lead', 'sub-lead', 'worker', 'reviewer', 'baseline')


# ---------- root and paths ----------

def is_root(d):
    d = Path(d)
    return (d / '10_rulebook').is_dir() and (d / '20_shared').is_dir()


def find_root(start=None):
    """Root = nearest ancestor holding both 10_rulebook and 20_shared. Env AI_ROOT (or CC_ROOT) overrides."""
    for key in ('AI_ROOT', 'CC_ROOT'):
        env = os.environ.get(key)
        if env and Path(env).is_dir():
            return Path(env).resolve()
    d = Path(start).resolve() if start else HERE
    for cand in (d, *d.parents):
        if is_root(cand):
            return cand
    return None


class Paths:
    def __init__(self, root):
        self.root = Path(root)
        self.rulebook = self.root / '10_rulebook'
        self.shared = self.root / '20_shared'
        self.work = self.shared / '20_work'
        self.usage = Path(os.environ.get('CC_USAGE_DIR') or (self.work / 'usage'))
        self.sessions = self.usage / 'sessions'
        self.launch = self.usage / 'launch'
        self.bundles = self.usage / 'bundles'
        self.quota = self.usage / 'quota.json'
        self.pause = self.usage / 'pause.flag'
        self.blocked = self.usage / 'blocked.log'
        self.cards = self.work / 'cards'
        self.records = self.work / 'records'
        self.raw = self.records / 'raw'
        self.rec_sessions = self.records / 'sessions'
        self.agent = self.shared / '10_agents' / 'claude-code'
        self.hooks = self.agent / 'hooks'
        self.cli = self.shared / '30_tools' / 'cli'
        self.skills = self.shared / '30_tools' / 'skills'
        self.settings = self.rulebook / '50_settings'
        self.denylist = self.rulebook / 'denylist.json'
        self.workspace = self.root / '30_workspace'


def paths(root=None):
    root = root or find_root()
    if not root:
        raise OSError('找不到根（同時有 10_rulebook 與 20_shared 的夾）')
    return Paths(root)


def state_dir(*sub):
    """Scratch state for small hooks (battery, garble). Env CC_STATE_DIR overrides (tests)."""
    base = os.environ.get('CC_STATE_DIR')
    if not base:
        base = str(paths().usage / 'hook-state')
    return os.path.join(base, *sub)


# ---------- time ----------

def now():
    """Local naive datetime. Env AI_NOW (ISO) overrides (tests)."""
    env = os.environ.get('AI_NOW')
    if env:
        try:
            return datetime.fromisoformat(env)
        except ValueError:
            pass
    return datetime.now()


def iso(dt):
    return dt.isoformat(timespec='seconds')


def epoch(dt):
    return dt.timestamp()


def parse_iso(s):
    try:
        return datetime.fromisoformat(str(s).strip().replace(' ', 'T'))
    except (ValueError, TypeError):
        return None


WEEKDAY = '一二三四五六日'


# ---------- small io ----------

def safe_id(raw, n=80):
    return re.sub(r'[^\w.-]', '', str(raw or ''), flags=re.ASCII)[:n]


def safe_name(raw, n=80):
    """File-safe session name: keeps word chars (incl. CJK), dash, dot."""
    s = re.sub(r'[\s\\/:*?"<>|\[\]]+', '-', str(raw or '')).strip('-.')
    return s[:n]


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Atomic write: temp file in the same folder, then replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.%d.tmp' % os.getpid())
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write('\n')
    for i in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02 * (i + 1))
    os.replace(tmp, path)


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.%d.tmp' % os.getpid())
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(tmp, path)


def update_json(path, fn, wait=0.4):
    """Read-modify-write under a lock file. fn(dict) mutates or returns a dict. Lock failure falls back to no lock."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + '.lock')
    fd, deadline = None, time.time() + wait
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock) > 5:
                    os.unlink(lock)
                    continue
            except OSError:
                pass
            if time.time() >= deadline:
                break
            time.sleep(0.02)
        except OSError:
            break
    try:
        data = read_json(path, {})
        if not isinstance(data, dict):
            data = {}
        out = fn(data)
        if isinstance(out, dict):
            data = out
        write_json(path, data)
        return data
    finally:
        if fd is not None:
            try:
                os.close(fd)
                os.unlink(lock)
            except OSError:
                pass


def read_input():
    """Hook stdin JSON; bad input returns None."""
    try:
        p = json.loads(sys.stdin.buffer.read().decode('utf-8-sig') or '{}')
    except Exception:
        return None
    return p if isinstance(p, dict) else None


def is_subagent(p):
    return bool(p.get('agent_id'))


def emit(obj):
    sys.stdout.buffer.write(json.dumps(obj, ensure_ascii=False).encode('utf-8'))
    sys.stdout.buffer.flush()


def emit_context(event, text):
    emit({'hookSpecificOutput': {'hookEventName': event, 'additionalContext': text}})


# ---------- session identity ----------

def session_name(p=None):
    """Session name: launcher env AI_SESSION, else hook input title, else sid-<8 chars>."""
    env = os.environ.get('AI_SESSION')
    if env:
        return safe_name(env)
    p = p or {}
    for k in ('session_title', 'session_name'):
        if p.get(k):
            return safe_name(p[k])
    sid = safe_id(p.get('session_id'))
    return 'sid-' + sid[:8] if sid else 'unknown'


def role():
    return os.environ.get('AI_ROLE') or ''


def session_file(pp, name):
    return pp.sessions / (safe_name(name) + '.json')


def status_file(pp, name):
    return pp.sessions / (safe_name(name) + '.status.json')


def launch_file(pp, name):
    return pp.launch / (safe_name(name) + '.json')


def log_blocked(pp, session, source, tool, reason, detail=''):
    """One line per blocked action: time, session, source, tool, reason, detail (tab separated)."""
    def flat(s, n):
        return re.sub(r'\s+', ' ', str(s or ''))[:n]
    try:
        pp.blocked.parent.mkdir(parents=True, exist_ok=True)
        with open(pp.blocked, 'a', encoding='utf-8', newline='\n') as f:
            f.write('\t'.join([iso(now()), flat(session, 80), flat(source, 40), flat(tool, 40),
                               flat(reason, 200), flat(detail, 300)]) + '\n')
    except OSError:
        pass


# ---------- cards ----------

def _scalar(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in '\'"':
        return v[1:-1]
    return v


def parse_front_matter(text):
    """Minimal YAML front matter: key: value, inline lists [a, b], block lists (- a). Returns (meta, body)."""
    text = text.lstrip('﻿')
    m = re.match(r'^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)', text, re.S)
    if not m:
        return {}, text
    meta, key = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        item = re.match(r'^\s+-\s+(.*)$', line)
        if item and key and isinstance(meta.get(key), list):
            meta[key].append(_scalar(re.sub(r'\s+#.*$', '', item.group(1))))
            continue
        kv = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*(.*)$', line)
        if not kv:
            continue
        key, val = kv.group(1), re.sub(r'\s+#.*$', '', kv.group(2)).strip()
        if val.startswith('[') and val.endswith(']'):
            meta[key] = [_scalar(x) for x in val[1:-1].split(',') if x.strip()]
        elif val == '':
            meta[key] = []
        else:
            meta[key] = _scalar(val)
    for k, v in list(meta.items()):
        if v == [] and k not in ('rules', 'rules_ref', 'skills'):
            meta[k] = ''
    return meta, text[m.end():]


def split_sections(body):
    """'## Name' sections -> {lower name: text}."""
    out, name, buf = {}, None, []
    for line in body.splitlines():
        m = re.match(r'^##\s+(.+?)\s*$', line)
        if m:
            if name is not None:
                out[name] = '\n'.join(buf).strip('\n')
            name, buf = m.group(1).strip().lower(), []
        elif name is not None:
            buf.append(line)
    if name is not None:
        out[name] = '\n'.join(buf).strip('\n')
    return out


def clean_value(v):
    """Template hints such as （等什麼｜等到幾點） and words like 無 count as empty."""
    v = (v or '').strip()
    if re.fullmatch(r'[（(].*[）)]', v, re.S) and v.count('（') + v.count('(') == 1:
        return ''
    return '' if v.lower() in EMPTY_WORDS else v


def parse_state(text):
    """State section -> {key: text}. A key line is '- Now: ...'; following lines belong to it."""
    state = {k: '' for k in STATE_KEYS}
    key, buf = None, []

    def flush():
        if key:
            lines = [clean_value(x) for x in buf]
            state[key] = '\n'.join(x for x in lines if x)
    for line in (text or '').splitlines():
        m = re.match(r'^\s*[-*]\s*\**([A-Za-z]+)\**\s*[:：]\s*(.*)$', line)
        if m and m.group(1).lower() in STATE_KEYS:
            flush()
            key, buf = m.group(1).lower(), [m.group(2)]
        elif key:
            buf.append(re.sub(r'^\s*(?:[-*]|\d+[.)])\s*', '', line))
    flush()
    return state


def read_card(path):
    """Card per contract section 7. Returns dict or None when unreadable."""
    path = Path(path)
    try:
        text = path.read_text(encoding='utf-8-sig')
        mtime = path.stat().st_mtime
    except OSError:
        return None
    meta, body = parse_front_matter(text)
    sections = split_sections(body)
    return {'path': path, 'meta': meta, 'sections': sections, 'state': parse_state(sections.get('state', '')),
            'mtime': mtime, 'text': text}


def card_field(card, key):
    v = (card or {}).get('meta', {}).get(key, '')
    return v.strip() if isinstance(v, str) else v


# The bundle already says "no text on the silent-turn reminder", yet most mid-turn text answers that reminder;
# a line near the end of the context is what counters it. Worker and reviewer only (lead talks to the user).
SILENT_RULE_ROLES = ('worker', 'reviewer')
SILENT_RULE = '靜默施工：工具呼叫之間不出文字；系統提醒「The user hasn\'t heard from you」不回，直接下一個工具呼叫；收尾只 1 行'
FINAL_FORMAT_KEY = 'common.reply.worker_final_format'


def silent_rule(pp, role):
    """One line of the worker silent rule with the final-reply shape from settings; '' for other roles."""
    if role not in SILENT_RULE_ROLES:
        return ''
    fmt = get_setting(pp, FINAL_FORMAT_KEY)
    return SILENT_RULE + ('：' + fmt if isinstance(fmt, str) and fmt.strip() else '')


def next_items(card):
    return [x for x in (card['state'].get('next') or '').split('\n') if x.strip()]


def is_blocked_item(item):
    low = item.lower()
    return any(w in low for w in BLOCKED_WORDS)


def waiting_until(text, ref=None):
    """'until: 2026-11-22T03:00' or 'until: 03:00' (today) -> datetime or None."""
    ref = ref or now()
    m = re.search(r'until[:：]\s*`?(\d{4}-\d{2}-\d{2}[T ]\d{1,2}:\d{2}(?::\d{2})?)', text or '')
    if m:
        return parse_iso(m.group(1))
    m = re.search(r'until[:：]\s*`?(\d{1,2}):(\d{2})\b', text or '')
    if m:
        return ref.replace(hour=int(m.group(1)) % 24, minute=int(m.group(2)) % 60, second=0, microsecond=0)
    return None


def estimate_minutes(text):
    """'estimate: 90m', 'estimate: 2h', '預估 90 分', '預估：2 小時' -> minutes or 0."""
    m = re.search(r'(?:estimate|預估)\s*[:：]?\s*(\d+)\s*(m|min|分|h|hr|小時)', text or '', re.I)
    if not m:
        return 0
    n = int(m.group(1))
    return n * 60 if m.group(2).lower() in ('h', 'hr', '小時') else n


def resolve_card(pp, ref):
    """Card path from an absolute path, a root-relative path, or an id such as L####."""
    if not ref:
        return None
    p = Path(ref)
    if p.is_absolute():
        return p if p.is_file() else None
    if (pp.root / p).is_file():
        return (pp.root / p).resolve()
    if re.fullmatch(r'[A-Za-z]?\d+', str(ref)):
        hits = sorted(pp.cards.glob(str(ref) + '_*.md')) if pp.cards.is_dir() else []
        if len(hits) == 1:
            return hits[0]
    return None


def card_short(path):
    """'<id>_<short>.md' -> short (lower case); file names without '_' return the stem."""
    stem = Path(path).stem
    return (stem.split('_', 1)[1] if '_' in stem else stem).lower()


def card_id(path, meta=None):
    v = (meta or {}).get('id')
    if isinstance(v, str) and v.strip():
        return v.strip()
    stem = Path(path).stem
    return stem.split('_', 1)[0] if '_' in stem else ''


def lead_card(pp):
    """The lead card: '<id>_lead.md' first, then short names starting with 'lead' whose kind is lead.
    Cards not in status done are preferred; among equals the status doing one wins."""
    if not pp.cards.is_dir():
        return None
    files = [p for p in sorted(pp.cards.glob('*.md')) if not p.name.startswith('_') and p.name.lower() != 'readme.md']
    exact = [p for p in files if card_short(p) == 'lead']
    loose = [p for p in files if p not in exact and card_short(p).startswith('lead')
             and card_field(read_card(p), 'kind') == 'lead']  # a missing kind is not a lead card
    for group in (exact, loose):
        live = [p for p in group if card_field(read_card(p), 'status') != 'done']
        doing = [p for p in live if card_field(read_card(p), 'status') == 'doing']
        pick = doing or live or group
        if pick:
            return pick[0]
    return None


SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.gradle', 'build', 'dist', 'output', '.venv', 'venv',
             '.idea', 'cache', 'data'}


def all_cards(pp, max_depth=6):
    """Cards in 20_work\\cards plus every card.md under 30_workspace (pruned walk)."""
    out = []
    if pp.cards.is_dir():
        out += [p for p in sorted(pp.cards.glob('*.md'))
                if not p.name.startswith('_') and p.name.lower() != 'readme.md']
    base = pp.workspace
    if base.is_dir():
        base_depth = len(base.parts)
        for d, dirs, files in os.walk(base):
            depth = len(Path(d).parts) - base_depth
            dirs[:] = [] if depth >= max_depth else [x for x in dirs if x.lower() not in SKIP_DIRS and not x.startswith('.')]
            if 'card.md' in files:
                out.append(Path(d) / 'card.md')
    return out


def set_front_field(text, key, value):
    """Replace or add one front matter field. Returns new text."""
    m = re.match(r'^(﻿?---[ \t]*\r?\n)(.*?)(\r?\n---[ \t]*(?:\r?\n|$))', text, re.S)
    if not m:
        return text
    head, fm, tail = m.group(1), m.group(2), m.group(3)
    pat = re.compile(r'^(%s\s*:)[^\n\r#]*?(\s+#.*)?$' % re.escape(key), re.M)
    if pat.search(fm):
        fm = pat.sub(lambda g: '%s %s%s' % (g.group(1), value, g.group(2) or ''), fm, count=1)
    else:
        fm = fm + '\n%s: %s' % (key, value)
    return head + fm + tail + text[m.end():]


def append_log(text, line):
    """Append one line to the card's Log section (add the section when missing)."""
    m = re.search(r'^##\s+Log\s*$', text, re.M)
    entry = '- ' + line
    if not m:
        return text.rstrip('\n') + '\n\n## Log\n' + entry + '\n'
    nxt = re.search(r'^##\s+', text[m.end():], re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    block = text[m.end():end].rstrip('\n')
    return text[:m.end()] + block + '\n' + entry + '\n' + ('\n' if nxt else '') + text[end:]


# ---------- quota ----------

# Parsing lives in the shared component 30_tools/components/quota-reader; these forward to it.
# Imported lazily so a missing component only affects quota readers, not every hook that imports common.
QUOTA_READER_DIR = Path(__file__).resolve().parents[3] / '30_tools' / 'components' / 'quota-reader'


def _quota_reader():
    if str(QUOTA_READER_DIR) not in sys.path:
        sys.path.insert(0, str(QUOTA_READER_DIR))
    import quota_reader
    return quota_reader


def read_quota(pp):
    return _quota_reader().read_quota(pp.quota)


def quota_window(q, key, ref=None):
    """(used_percentage, resets_at datetime) for a window still in force; (None, None) when unknown or already reset."""
    return _quota_reader().quota_window(q, key, ref or now())


def quota_window_state(q, key, ref=None):
    """('ok', pct, reset) | ('reset', 0.0, old_reset) | ('unknown', None, None); see quota_reader.quota_window_state."""
    return _quota_reader().quota_window_state(q, key, ref or now())


# ---------- settings registry (written by another work package; tolerate absence) ----------

def _walk_entries(obj):
    if isinstance(obj, dict):
        if 'id' in obj and 'value' in obj:
            yield obj
        for v in obj.values():
            yield from _walk_entries(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_entries(v)


_SETTINGS_MOD = []


def _settings_tool(pp):
    """cli\\settings\\settings.py (the registry's own reader), loaded once; None when it is missing or broken."""
    if not _SETTINGS_MOD:
        mod = None
        try:
            import importlib.util
            path = pp.cli / 'settings' / 'settings.py'
            if path.is_file():
                spec = importlib.util.spec_from_file_location('ai_settings_tool', path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
        except Exception:
            mod = None
        _SETTINGS_MOD.append(mod)
    return _SETTINGS_MOD[0]


def get_setting(pp, sid, default=None):
    """Value of one settings entry by id: settings.load_value first, then a plain scan of the json tables."""
    tool = _settings_tool(pp)
    if tool is not None:
        marker = object()
        try:
            v = tool.load_value(sid, pp.root, marker)
            if v is not marker:
                return v
        except Exception:
            pass
    for sub in (pp.settings / 'common', pp.settings / 'agents' / 'claude-code', pp.settings / 'machines'):
        if not sub.is_dir():
            continue
        for f in sorted(sub.glob('*.json')):
            data = read_json(f)
            if isinstance(data, dict) and sid in data and not isinstance(data[sid], (dict, list)):
                return data[sid]
            for e in _walk_entries(data):
                if e.get('id') == sid:
                    return e.get('value', default)
    return default


def setting_int(pp, sid, default):
    v = get_setting(pp, sid, default)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def setting_first(pp, ids, default=None):
    """First entry found among several ids (the registry is another work package's; ids moved once already)."""
    for sid in ids:
        v = get_setting(pp, sid)
        if v is not None:
            return v
    return default


def by_role(value, role_name, default):
    """Pick a per-role number from {lead, sub_lead, worker, ..., other}; a bare number applies to every role."""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, dict):
        for k in (role_name.replace('-', '_'), role_name, 'other'):
            if isinstance(value.get(k), (int, float)) and not isinstance(value.get(k), bool):
                return int(value[k])
    return default


def handoff_tokens(pp, role_name):
    """Handoff threshold; None for roles that do not hand off. Settings unreadable -> built-in default."""
    if role_name in NO_HANDOFF_ROLES:
        return None
    base = ROLE_DEFAULT_HANDOFF.get(role_name, DEFAULT_HANDOFF)
    for sid in ('common.session.handoff_point', 'claude-code.limits.handoff_tokens'):
        n = by_role(get_setting(pp, sid), role_name, None)
        if n:
            return n
    return base


def handoff_deadline(pp, role_name):
    """Second-stage handoff reminder point; None for roles without one."""
    return by_role(get_setting(pp, 'common.session.handoff_deadline'), role_name, None)


def stale_minutes(pp):
    try:
        return int(setting_first(pp, ('common.watch.idle_minutes', 'common.autonomy.stale_minutes'), 45))
    except (TypeError, ValueError):
        return 45


# ---------- processes ----------

def pid_alive(pid):
    """True when a process with this pid exists. No signal is sent."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
            return bool(ok) and code.value == 259    # STILL_ACTIVE
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def pid_created(pid):
    """Process creation time as epoch seconds (guards against pid reuse); None when unknown."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return None
        try:
            c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
            if not k.GetProcessTimes(ctypes.c_void_p(h), ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                return None
            ticks = (c.dwHighDateTime << 32) | c.dwLowDateTime
            return round(ticks / 1e7 - 11644473600, 2)
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        with open('/proc/%d/stat' % pid) as f:
            start_ticks = int(f.read().rsplit(')', 1)[1].split()[19])
        with open('/proc/uptime') as f:
            up = float(f.read().split()[0])
        return round(time.time() - up + start_ticks / os.sysconf('SC_CLK_TCK'), 2)
    except (OSError, ValueError, IndexError):
        return None


def session_process_alive(pp, name):
    """Liveness from the launch record: pid exists and its creation time matches. None when there is no record."""
    rec = read_json(launch_file(pp, name))
    if not isinstance(rec, dict) or not rec.get('pid'):
        return None
    if rec.get('exited_at'):
        return False
    if not pid_alive(rec['pid']):
        return False
    made, want = pid_created(rec['pid']), rec.get('pid_created')
    if made is not None and want is not None and abs(made - float(want)) > 2:
        return False
    return True


def minutes_since(ts, ref=None):
    ref = ref or now()
    try:
        return (epoch(ref) - float(ts)) / 60.0
    except (TypeError, ValueError):
        return None


def reconfigure_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8')
        except Exception:
            pass


__all__ = [n for n in dir() if not n.startswith('_')]
_ = timedelta
