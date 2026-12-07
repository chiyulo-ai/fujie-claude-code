# 用途：每回合 1 行（UserPromptSubmit hook）：時刻、日期、5 小時與 7 天額度（quota.json 有額外視窗就逐個附上）、電腦負載（CPU、可用記憶體、claude session 數，超門檻加提示；用電池時 CPU 改看 cpu_pct_battery、電量 ≤ battery_floor 也算超）、本 session 第幾次呼叫與對話用量；lead 在 cc-update 該跑未跑時附 1 段提醒；把這一則原文存到 records\raw\<session>\；依「暫停」「收工」「開工」設或清暫停旗標；worker、reviewer 每回合附靜默施工 1 句
# 用法：由角色設定檔的 hooks.UserPromptSubmit 呼叫；stdin 收 JSON（prompt 欄是使用者原文）；stdout 印 additionalContext
# 結束碼：恆 0；任何錯誤靜默放行
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

PAUSE_WORDS = ('暫停', '收工')
RESUME_WORDS = ('開工',)
NEGATIONS = '不別勿沒未無免'
FLAG_ROLES = ('lead', 'sub-lead', '')     # the user talks to these; workers get machine messages
MSG_ID_RE = re.compile(rb'"id":\s*"(msg_[0-9A-Za-z]+)"')   # one id per API call; tool ids are toolu_
LOAD_KEY = 'claude-code.hooks.load_limits'
DEFAULT_LOAD_LIMITS = {'cpu_pct': 85, 'mem_free_pct': 15, 'sessions': 12,   # fallback when the setting is unreadable
                       'cpu_pct_battery': 30, 'battery_unplug_seconds': 120, 'battery_charge_w_min': 40,
                       'battery_charge_skip_pct': 80}
# the battery stop level is the value battery_watch.py warns at, so it is read from that one entry
BATTERY_FLOOR_KEY = 'machines.laptop.battery_floor'
DEFAULT_BATTERY_FLOOR = 20
BATTERY_STATE = ('battery', 'state.json')  # under common.state_dir; written by battery_watch.py (its WMI read takes ~1 s)
BATTERY_STATE_MAX_AGE = 180                # seconds; an older battery_watch sample counts as unread
POWER_EVENT_QUERY = "*[System[Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=105)]]"
CPU_SAMPLE_SECONDS = 0.1                  # two samples this far apart; keeps the whole load read under 200 ms
CLAUDE_EXE = 'claude.exe'
CC_UPDATE_TOOL = ('cc-update', 'cc_update.py')   # under pp.cli; the due rule lives there


def quota_text(pp, ref):
    q = common.read_quota(pp)
    if not q:
        return '額度未知'
    parts = []
    for key, label in (('five_hour', '5h'), ('seven_day', '7d')):
        state, pct, reset = common.quota_window_state(q, key, ref)
        if state == 'unknown':
            parts.append('%s 未知' % label)
            continue
        if state == 'reset':
            parts.append('%s 0%%（推得：%s 已重設，新視窗未開始）' % (label, reset.strftime('%H:%M')))
            continue
        fmt = '%H:%M' if reset.date() == ref.date() else '%m-%d %H:%M'
        parts.append('%s %d%% 重設 %s' % (label, round(pct), reset.strftime(fmt)))
    if all(x.endswith('未知') for x in parts):
        return '額度未知'
    extra = q.get('extra_windows')
    for key in sorted(extra) if isinstance(extra, dict) else ():
        pct, reset = common.quota_window(extra, key, ref)
        if pct is not None:
            parts.append('%s %d%%' % (key, round(pct)))
    age = common.minutes_since(q.get('captured_epoch'), ref)
    if age is not None and age >= 15:
        parts.append('讀數 %d 分前' % age)
    return '｜'.join(parts)


# ---------- machine load (stdlib only; each reader returns None when it cannot read) ----------

def _cpu_times():
    """(idle, total) cumulative CPU time; None when unreadable."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            return None
        val = [(t.dwHighDateTime << 32) | t.dwLowDateTime for t in (idle, kern, user)]
        return val[0], val[1] + val[2]                  # kernel time already includes idle
    with open('/proc/stat', encoding='utf-8') as f:
        nums = [int(x) for x in f.readline().split()[1:]]
    return nums[3] + (nums[4] if len(nums) > 4 else 0), sum(nums[:8])


def cpu_percent(sample=CPU_SAMPLE_SECONDS):
    a = _cpu_times()
    time.sleep(sample)
    b = _cpu_times()
    if not a or not b or b[1] <= a[1]:
        return None
    return max(0.0, min(100.0, 100.0 * (1 - (b[0] - a[0]) / (b[1] - a[1]))))


def memory_free():
    """(available bytes, available %); None when unreadable."""
    if os.name == 'nt':
        import ctypes

        class MemStatus(ctypes.Structure):
            _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                        ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                        ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                        ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                        ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
        st = MemStatus()
        st.dwLength = ctypes.sizeof(MemStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) or not st.ullTotalPhys:
            return None
        return st.ullAvailPhys, 100.0 * st.ullAvailPhys / st.ullTotalPhys
    info = {}
    with open('/proc/meminfo', encoding='utf-8') as f:
        for ln in f:
            k, _, v = ln.partition(':')
            info[k] = int(v.split()[0]) * 1024
    if not info.get('MemTotal') or 'MemAvailable' not in info:
        return None
    return info['MemAvailable'], 100.0 * info['MemAvailable'] / info['MemTotal']


def _processes():
    """[(pid, parent pid, lower-case exe name)] of every process."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        class Entry(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                        ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                        ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                        ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                        ('szExeFile', ctypes.c_wchar * 260)]
        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        snap = k.CreateToolhelp32Snapshot(0x2, 0)       # TH32CS_SNAPPROCESS
        if not snap or snap == ctypes.c_void_p(-1).value:
            raise OSError('snapshot failed')
        out, e = [], Entry()
        e.dwSize = ctypes.sizeof(Entry)
        try:
            ok = k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
            while ok:
                out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile.lower()))
                ok = k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
        finally:
            k.CloseHandle(ctypes.c_void_p(snap))
        return out
    out = []
    for d in os.listdir('/proc'):
        if not d.isdigit():
            continue
        try:
            with open('/proc/%s/stat' % d, encoding='utf-8', errors='replace') as f:
                s = f.read()
            name, rest = s[s.index('(') + 1:s.rindex(')')], s[s.rindex(')') + 2:].split()
            out.append((int(d), int(rest[1]), name.lower()))
        except (OSError, ValueError, IndexError):
            continue                                    # process ended while listing
    return out


def claude_sessions(procs=None):
    """claude processes whose parent is not itself claude (child helpers are not separate sessions)."""
    procs = _processes() if procs is None else procs
    names = (CLAUDE_EXE, 'claude')
    mine = {pid for pid, _, name in procs if name in names}
    return sum(1 for pid, ppid, name in procs if name in names and ppid not in mine)


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


# ---------- power (Windows only, anything else reads as "no battery") ----------

def _power_status():
    """(ac 0/1, battery % or None) from GetSystemPowerStatus; None when unreadable, unknown or no battery."""
    if os.name != 'nt':
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [('ac', ctypes.c_ubyte), ('flag', ctypes.c_ubyte), ('pct', ctypes.c_ubyte),
                    ('saver', ctypes.c_ubyte), ('life', ctypes.c_ulong), ('full', ctypes.c_ulong)]
    s = Status()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) or s.ac not in (0, 1) or s.flag & 128:
        return None                        # flag 128 = no battery, 255 = unknown
    return s.ac, (None if s.pct == 255 else s.pct)


def unplugged_seconds(now=None):
    """Seconds since the last switch to battery: newest System log Kernel-Power 105 event with AcOnline false
    (about 35 ms); None when unreadable or the newest event is not a switch to battery."""
    out = subprocess.run(['wevtutil', 'qe', 'System', '/q:' + POWER_EVENT_QUERY, '/c:1', '/rd:true', '/f:xml'],
                         capture_output=True, timeout=2).stdout.decode('utf-8', 'replace')
    return event_age(out, now)


def event_age(xml, now=None):
    """Seconds since a Kernel-Power 105 event whose AcOnline is false; None otherwise. SystemTime in the XML is UTC."""
    t = re.search(r"SystemTime=['\"](\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", xml or '')
    ac = re.search(r"Name=['\"]AcOnline['\"]>(\w+)<", xml or '')
    if not t or not ac or ac.group(1).lower() != 'false':
        return None
    at = datetime.strptime(t.group(1), '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
    return max(0.0, (time.time() if now is None else now) - at)


def charge_mw(path, now=None):
    """Net charge in mW from battery_watch's newest sample (plugged in, at most BATTERY_STATE_MAX_AGE old); else None."""
    d = common.read_json(path, {})
    s = (d.get('samples') or [None])[-1] if isinstance(d, dict) else None
    if not isinstance(s, dict) or not s.get('online') or not isinstance(s.get('t'), (int, float)):
        return None
    if (time.time() if now is None else now) - s['t'] > BATTERY_STATE_MAX_AGE:
        return None
    return s['net'] if isinstance(s.get('net'), (int, float)) else None


def read_power():
    """{'ac', 'pct', 'unplug', 'net'}; None when there is no battery reading."""
    st = _power_status()
    if not st:
        return None
    ac, pct = st
    path = os.environ.get('CC_BATTERY_STATE') or common.state_dir(*BATTERY_STATE)   # same override as battery_watch
    return {'ac': ac, 'pct': pct, 'unplug': _safe(unplugged_seconds) if ac == 0 else None,
            'net': _safe(lambda: charge_mw(path)) if ac == 1 else None}


def on_battery(power, limits):
    """Reason text when the machine counts as on battery, else ''. Unplugged for battery_unplug_seconds or more (an
    unknown length counts), or plugged in with a net charge under battery_charge_w_min; a net of 0 is a full, idle
    battery and an unknown net counts as plugged in. Plugged in at battery_charge_skip_pct % or more counts as plugged
    in whatever the net (charging slows near full)."""
    if not isinstance(power, dict):
        return ''
    if power.get('ac') == 0:
        sec = power.get('unplug')
        if not isinstance(sec, (int, float)):
            return '斷電'
        return '斷電 %d 分' % (sec // 60) if sec >= limits['battery_unplug_seconds'] else ''
    pct = power.get('pct')
    if isinstance(pct, (int, float)) and pct >= limits['battery_charge_skip_pct']:
        return ''
    net = power.get('net')
    if isinstance(net, (int, float)) and net != 0 and net < limits['battery_charge_w_min'] * 1000:
        return '充電 %.1fW' % (net / 1000)
    return ''


def read_load():
    """{'cpu': %, 'mem': (bytes, %), 'sessions': n, 'power': {...}}; a key is None when that reading failed."""
    return {'cpu': _safe(cpu_percent), 'mem': _safe(memory_free), 'sessions': _safe(claude_sessions),
            'power': _safe(read_power)}


def load_limits(pp):
    v = common.get_setting(pp, LOAD_KEY) if pp else None
    out = dict(DEFAULT_LOAD_LIMITS)
    if isinstance(v, dict):
        for k in out:
            x = v.get(k)
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                out[k] = x
    floor = common.get_setting(pp, BATTERY_FLOOR_KEY) if pp else None
    ok = isinstance(floor, (int, float)) and not isinstance(floor, bool)
    out['battery_floor'] = floor if ok else DEFAULT_BATTERY_FLOOR
    return out


def load_text(load, limits):
    """'CPU 23%｜記憶體可用 5.2GB（33%）｜claude 10 個', plus a hint when a limit is reached; unread parts are left out.
    On battery the CPU limit is cpu_pct_battery, '用電池（<why>）<pct>%' is added, and pct <= battery_floor is over."""
    parts, over = [], []
    cpu, mem, n = load.get('cpu'), load.get('mem'), load.get('sessions')
    why = on_battery(load.get('power'), limits)
    if isinstance(cpu, (int, float)):
        parts.append('CPU %d%%' % round(cpu))
        if cpu >= limits['cpu_pct_battery' if why else 'cpu_pct']:
            over.append('CPU')
    if isinstance(mem, tuple) and len(mem) == 2:
        parts.append('記憶體可用 %.1fGB（%d%%）' % (mem[0] / 1024 ** 3, round(mem[1])))
        if mem[1] <= limits['mem_free_pct']:
            over.append('記憶體')
    if isinstance(n, int):
        parts.append('claude %d 個' % n)
        if n >= limits['sessions']:
            over.append('session 數')
    if why:
        pct = load['power'].get('pct')
        parts.append('用電池（%s）%s' % (why, '' if pct is None else '%d%%' % pct))
        if pct is not None and pct <= limits['battery_floor']:
            over.append('電量')
    if over:
        parts.append('負載高（%s）：先不開新 worker' % '、'.join(over))
    return '｜'.join(parts)


def calls_so_far(path):
    """API calls made so far in this session = distinct assistant message ids in the transcript; None if unreadable."""
    if not isinstance(path, str) or not path:
        return None
    try:
        with open(path, 'rb') as f:
            return len(set(MSG_ID_RE.findall(f.read())))
    except OSError:
        return None


def session_text(pp, session, transcript):
    """'本 session 第 N 次呼叫｜對話 <用量>k／交棒 <門檻>k'; parts that cannot be read are left out."""
    parts = []
    n = calls_so_far(transcript)
    if n is not None:
        parts.append('本 session 第 %d 次呼叫' % (n + 1))
    rec = common.read_json(common.status_file(pp, session), {}) or {}
    tok = rec.get('context_tokens')            # written by usage_statusline.py after each response
    if isinstance(tok, (int, float)) and not isinstance(tok, bool):
        limit = common.handoff_tokens(pp, common.role() or 'other')
        if limit:
            parts.append('對話 %dk／交棒 %dk' % (round(tok / 1000), round(limit / 1000)))
        else:
            parts.append('對話 %dk' % round(tok / 1000))
    return '｜'.join(parts)


def line(pp, ref, load=None):
    text = '現在 %s（%s）%s｜%s' % (ref.strftime('%Y-%m-%d'), common.WEEKDAY[ref.weekday()], ref.strftime('%H:%M'),
                                quota_text(pp, ref))
    try:
        extra = load_text(read_load() if load is None else load, load_limits(pp))
    except Exception:
        extra = ''
    return text + ('｜' + extra if extra else '')


def cc_update_note(pp, ref, role):
    """Reminder text for the on-duty lead when today's cc-update run is missing; '' otherwise or on any error."""
    if role != 'lead':
        return ''
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location('cc_update', str(pp.cli.joinpath(*CC_UPDATE_TOOL)))
        cc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cc)
        return cc.remind_text(pp.root / cc.DATA_DIR_REL, ref)
    except Exception:
        return ''


def words(pp, sid, default):
    v = common.get_setting(pp, sid) if pp else None
    return tuple(x for x in v if isinstance(x, str) and x) if isinstance(v, list) and v else default


def flag_action(prompt, pp=None):
    """'pause', 'resume' or None. The keyword that appears last wins; a negated keyword (不暫停) is ignored.
    Machine-wrapped messages (starting with '<') never count."""
    text = (prompt or '').strip()
    if not text or text.startswith('<'):
        return None
    last = (-1, None)
    table = ((words(pp, 'common.autonomy.pause_words', PAUSE_WORDS), 'pause'),
             (words(pp, 'common.autonomy.resume_words', RESUME_WORDS), 'resume'))
    for group, act in table:
        for w in group:
            for m in re.finditer(re.escape(w), text):
                before = text[max(0, m.start() - 2):m.start()]
                if any(ch in NEGATIONS for ch in before):
                    continue
                if m.start() > last[0]:
                    last = (m.start(), act)
    return last[1]


def save_raw(pp, session, prompt, ref, session_id=''):
    d = pp.raw / common.safe_name(session)
    d.mkdir(parents=True, exist_ok=True)
    base = ref.strftime('%Y%m%d-%H%M%S')
    path, n = d / (base + '.md'), 1
    while path.exists():
        n += 1
        path = d / ('%s_%d.md' % (base, n))      # '_' sorts after '.', so files stay in order
    head = '---\ntype: Raw Prompt\ntitle: %s %s\nstatus: raw\ntime: %s\nsession: %s\nsession_id: %s\n---\n' % (
        session, ref.strftime('%H:%M:%S'), common.iso(ref), session, session_id or '')
    common.write_text(path, head + prompt + ('' if prompt.endswith('\n') else '\n'))
    return path


def main():
    p = common.read_input()
    if not p or common.is_subagent(p):
        return
    pp = common.paths()
    ref, session = common.now(), common.session_name(p)
    prompt = p.get('prompt') if isinstance(p.get('prompt'), str) else ''
    notes = []
    try:
        if prompt.strip():
            save_raw(pp, session, prompt, ref, p.get('session_id'))
    except OSError:
        pass
    try:
        if common.role() in FLAG_ROLES:
            act = flag_action(prompt, pp)
            if act == 'pause':
                common.write_text(pp.pause, '%s\t%s\t使用者訊息含暫停或收工\n' % (common.iso(ref), session))
                notes.append('已設暫停旗標：收工閘門與看門都放行，說「開工」才清掉')
            elif act == 'resume' and pp.pause.exists():
                os.replace(pp.pause, pp.pause.with_name('pause.cleared'))   # rename, not delete
                notes.append('已清暫停旗標')
    except OSError:
        pass
    try:
        common.update_json(common.session_file(pp, session), lambda d: d.update(
            session=session, session_id=p.get('session_id') or d.get('session_id'), role=common.role() or d.get('role'),
            last_prompt_at=common.iso(ref)))
    except OSError:
        pass
    text = line(pp, ref)
    try:
        extra = session_text(pp, session, p.get('transcript_path'))
    except Exception:
        extra = ''
    if extra:
        text += '｜' + extra
    remind = cc_update_note(pp, ref, common.role())
    if remind:
        text += '｜' + remind
    rule = common.silent_rule(pp, common.role())   # worker / reviewer, every turn
    if rule:
        text += '｜' + rule
    if pp.pause.exists() and not notes:
        text += '｜暫停旗標在'
    if notes:
        text += '｜' + '；'.join(notes)
    common.emit_context('UserPromptSubmit', text)


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
