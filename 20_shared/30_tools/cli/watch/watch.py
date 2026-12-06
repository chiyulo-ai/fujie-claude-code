# 用途：看門。不用模型：找出「在做、自動推進、有負責人」的卡，看負責的 session 行程在不在、多久沒有工具呼叫（Waiting 的 until 過後滿設定分鐘且之後沒呼叫也算）；不符就先停原行程，再經啟動器重開。worker 啟動滿 10 分卡仍 todo 就從卡重開 1 次；lead 卡在 deadline 前 30 分、到點與每 lead_wake_minutes 分各喚醒 1 次（卡 L####）。每天 20:00 後第 1 次另收結案的 worker、reviewer：關行程（視窗跟著關）並封存左欄
# 用法：python watch.py [--apply] [--card <卡號或路徑>] [--close-done]（預設乾跑只列會做什麼；--apply 才停行程、重開、收尾；--close-done 不等 20:00 現在就跑收尾）
# 結束碼：0 沒事或已處理｜1 乾跑發現要處理的、或超過重開上限未動｜2 處理失敗
import argparse
import importlib.util
import os
import re
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

SESSION_STOP_PY = Path(__file__).resolve().parent.parent / 'session-stop' / 'session_stop.py'

TOOL = 'watch'
HERE = Path(__file__).resolve().parent
MAX_RESTARTS = 3            # per session within RESTART_WINDOW_H; beyond that the watch leaves it alone
RESTART_WINDOW_H = 6
FRESH_AFTER_MIN = 60        # a second restart within this many minutes starts from the card instead of --resume
DAILY_KEY = 'common.session.daily_close'
DAILY_DEFAULT = {'at': '20:00', 'done_grace_minutes': 20, 'roles': ['worker', 'reviewer']}   # maintainer 2026-11-24
DAILY_STATE = '_daily_close'   # watch.state.json: date of the last applied pass
WAITING_OVERDUE_KEY = 'common.watch.waiting_overdue_minutes'
WAITING_OVERDUE_DEFAULT = 10   # maintainer 2026-11-27 item 6 (card L####)
GONE_WAIT_S = 10
DAILY_MAX = 8                  # per run: the scheduled task is killed after 5 minutes; the rest go in the next run
# card L#### (user 2026-12-03): wake the lead so it runs up to the set time
DEADLINE_PRE_MIN = 30          # F4: once 30 minutes before the deadline, once at it
DEADLINE_DUE_LATE_MIN = 60     # the 'due' wake still fires this long after the deadline (missed runs)
DEADLINE_STATE = '_deadline'
DEADLINE_RE = re.compile(r'deadline[:：]\s*`?(\d{4}-\d{2}-\d{2}[T ]\d{1,2}:\d{2}|\d{1,2}:\d{2})(?!\d)')
LEAD_WAKE_KEY = 'common.autonomy.lead_wake_minutes'
LEAD_WAKE_DEFAULT = 40         # F8, maintainer 2026-12-03
LEAD_WAKE_STATE = '_lead_wake'
LEAD_BUSY_MIN = 5              # a tool call this recent means the lead is working: do not stop it to wake it
NOT_STARTED_MIN = 10           # F5: a worker whose card is still todo this long after launch has not started
NOT_STARTED_STATE = '_not_started'


def find_root(start=HERE):
    for cand in (Path(start), *Path(start).parents):
        if (cand / '10_rulebook').is_dir() and (cand / '20_shared').is_dir():
            return cand
    return None


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_common(root):
    return load_module('ai_common', Path(root) / '20_shared' / '10_agents' / 'claude-code' / 'hooks' / 'common.py')


# ---------- replaceable system calls ----------

def scan_alive(pp, name):
    """Fallback when there is no launch record: look for a claude process whose command line names the session."""
    try:
        ss = load_module('ai_session_stop', pp.cli / 'session-stop' / 'session_stop.py')
        hits = [p for p in ss.list_processes() if ss.is_claude(p) and ss.session_name(p['cmd']) == name]
        return bool(hits), [p['pid'] for p in hits]
    except Exception:
        # F032 (L####): unknown is not "gone"; restarting here would put 2 sessions on 1 card.
        return None, []


def default_alive(common, pp, name):
    """(alive?, pids)."""
    state = common.session_process_alive(pp, name)
    if state is None:
        return scan_alive(pp, name)
    rec = common.read_json(common.launch_file(pp, name), {}) or {}
    return bool(state), ([int(rec['pid'])] if state and rec.get('pid') else [])


def default_stop(pids):
    for pid in pids:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=30)
        else:
            # F175 (L####): like taskkill /T, also end children (MCP servers, shells) via session-stop's tree kill.
            ss = load_module('ai_session_stop', SESSION_STOP_PY)
            ss.kill_tree(ss.list_processes(), pid)


def default_launch(pp, args):
    launcher = pp.agent / 'launch' / 'launch.py'
    r = subprocess.run([sys.executable, str(launcher)] + args, capture_output=True, timeout=120, cwd=str(pp.root))
    return r.returncode, (r.stdout + r.stderr).decode('utf-8', 'replace').strip()


def default_archive(pp, sid, name):
    """Hide the session from the claude.ai sidebar with archive.py's two steps. Returns (ok, detail)."""
    ar = load_module('ai_archive', pp.cli / 'archive' / 'archive.py')
    base = ar.claude_cmd()
    if not base:
        return False, '找不到 claude（PATH 裡沒有）'
    ok, detail = ar.archive_one(pp.root, base, ar.clean_env(pp.root), sid, name)
    ar.write_log(pp.root, [sid, name, 'OK' if ok else 'FAIL', detail])
    return ok, detail


def default_note(common, pp, card_path, line):
    """Append one Log line to the card."""
    try:
        cmod = load_module('ai_card', pp.cli / 'card' / 'card.py')

        def fn(ct):
            ct.append('Log', line)
        cmod.edit_card(Path(card_path), fn, True)
    except Exception:
        card = common.read_card(card_path)
        if card:
            common.write_text(Path(card_path), common.append_log(card['text'], line))


# ---------- daily close ----------

def daily_conf(common, pp):
    """Setting values over defaults; 'on' is False while the setting is not registered (scheduled pass stays off)."""
    v = common.get_setting(pp, DAILY_KEY)
    conf = dict(DAILY_DEFAULT, on=isinstance(v, dict))
    if isinstance(v, dict):
        conf.update({k: v[k] for k in DAILY_DEFAULT if k in v})
    return conf


def daily_due(conf, state, ref):
    if not conf.get('on'):
        return False
    try:
        hh, mm = (int(x) for x in str(conf['at']).split(':'))
    except ValueError:
        hh, mm = 20, 0
    return ref >= ref.replace(hour=hh, minute=mm, second=0, microsecond=0) and state.get(DAILY_STATE) != ref.date().isoformat()


def held_sessions(common, pp):
    """Sessions that must stay: owner or previous of a lead card, or of any card that is not done."""
    held = set()
    for path in common.all_cards(pp):
        card = common.read_card(path)
        if not card:
            continue
        if common.card_field(card, 'kind') == 'lead' or str(card['meta'].get('status', '')).lower() != 'done':
            held |= {common.safe_name(common.card_field(card, k)) for k in ('owner', 'previous') if common.card_field(card, k)}
    return held


def close_candidates(common, pp, ref, conf, alive_fn):
    """Live launcher-started sessions of the allowed roles whose card is done and untouched for the grace period."""
    found, skipped = [], []
    held = held_sessions(common, pp)
    launch_dir = pp.usage / 'launch'
    files = sorted(launch_dir.glob('*.json')) if launch_dir.is_dir() else []
    for f in files:
        if f.name.endswith(('.settings.json', '.spec.json')):
            continue
        rec = common.read_json(f, {}) or {}
        session = rec.get('session') or f.stem
        if rec.get('role') not in conf['roles'] or not rec.get('card'):
            continue
        card = common.read_card(rec['card'])
        if not card or str(card['meta'].get('status', '')).lower() != 'done':
            continue
        alive, pids = alive_fn(common, pp, session)
        if not alive or not pids:
            continue
        age = common.minutes_since(card['mtime'], ref)
        if age is not None and age < conf['done_grace_minutes']:
            skipped.append((session, '卡 %d 分前還有改動，未滿 %d 分' % (age, conf['done_grace_minutes'])))
            continue
        if session in held:
            skipped.append((session, '還是別張卡或 lead 卡的 owner、previous'))
            continue
        sid = (common.read_json(common.session_file(pp, session), {}) or {}).get('session_id') or ''
        found.append(dict(session=session, card=card['path'], pids=pids, sid=sid, role=rec.get('role')))
    return found, skipped


def daily_close(common, pp, ref, apply, alive_fn, stop_fn, archive_fn, note_fn):
    """Returns (need, failed, lines, complete)."""
    conf = daily_conf(common, pp)
    found, skipped = close_candidates(common, pp, ref, conf, alive_fn)
    lines, need, failed = [], 0, 0
    for session, why in skipped:
        lines.append('[%s] SKIP 收尾｜%s｜%s' % (TOOL, session, why))
    complete = True
    if apply and len(found) > DAILY_MAX:
        lines.append('[%s] OK 收尾：%d 個，這次做前 %d 個，其餘下一輪' % (TOOL, len(found), DAILY_MAX))
        found, complete = found[:DAILY_MAX], False
    for c in found:
        shown = c['card'].name
        if not apply:
            need += 1
            lines.append('[%s] WARN 收尾｜%s｜%s｜會關 pid %s（視窗跟著關）%s（乾跑，未動）' % (
                TOOL, shown, c['session'], c['pids'], '並封存左欄' if c['sid'] else '；沒有 session_id，不封存'))
            continue
        try:
            stop_fn(c['pids'])
            deadline = time.time() + GONE_WAIT_S
            while alive_fn(common, pp, c['session'])[0] and time.time() < deadline:
                time.sleep(0.5)
            if alive_fn(common, pp, c['session'])[0]:
                failed += 1
                lines.append('[%s] FAIL 收尾｜%s｜%s｜停後仍在：pid %s' % (TOOL, shown, c['session'], c['pids']))
                continue
            arch = '沒有 session_id，未封存'
            if c['sid']:
                ok, detail = archive_fn(pp, c['sid'], c['session'])
                arch = '已封存左欄' if ok else '封存失敗：%s' % detail[:150]
                failed += 0 if ok else 1
            note_fn(common, pp, c['card'], '%s 看門每日收尾：已關 session %s（pid %s）；%s' % (
                ref.strftime('%Y-%m-%d %H:%M'), c['session'], c['pids'], arch))
            lines.append('[%s] %s 收尾｜%s｜%s｜已關；%s' % (TOOL, 'OK' if '失敗' not in arch else 'FAIL', shown, c['session'], arch))
        except Exception as e:      # one session must not stop the rest
            failed += 1
            lines.append('[%s] FAIL 收尾｜%s｜%s｜%s' % (TOOL, shown, c['session'], e))
    if not found and not skipped:
        lines.append('[%s] OK 收尾：沒有結案滿 %s 分還開著的 %s' % (TOOL, conf['done_grace_minutes'], '、'.join(conf['roles'])))
    return need, failed, lines, complete


# ---------- decisions ----------

def quota_exhausted(common, pp, ref):
    """(True, reset time) while the 5-hour or 7-day window is used up and has not reset yet."""
    q = common.read_quota(pp)
    stop_pct = common.setting_int(pp, 'common.quota.five_hour_stop', 99)
    for key in ('five_hour', 'seven_day'):
        pct, reset = common.quota_window(q, key, ref)
        if pct is not None and pct >= stop_pct:
            return True, reset
    return False, None


def waiting_overdue_minutes(common, pp):
    return common.setting_int(pp, WAITING_OVERDUE_KEY, WAITING_OVERDUE_DEFAULT)


def judge(common, pp, card, ref, alive_fn):
    """One card -> dict(session, action: none|restart, reason, alive, pids, idle_min)."""
    session = common.safe_name(common.card_field(card, 'owner'))
    out = dict(session=session, card=card['path'], action='none', reason='', alive=False, pids=[], idle_min=None)
    alive, pids = alive_fn(common, pp, session)
    out.update(alive=alive, pids=pids)
    if alive is None:
        out['reason'] = '查不到行程（session-stop 列行程失敗）；不判、不重開'
        return out
    exhausted, reset = quota_exhausted(common, pp, ref)
    if not alive:
        if exhausted:
            out['reason'] = '行程不在；額度用完，等 %s 重設後再開' % (reset.strftime('%H:%M') if reset else '重設')
            return out
        out.update(action='restart', reason='行程不在')
        return out
    sess = common.read_json(common.session_file(pp, session), {}) or {}
    rec = common.read_json(common.launch_file(pp, session), {}) or {}
    last = max([x for x in (sess.get('last_tool_epoch'), rec.get('started_epoch')) if isinstance(x, (int, float))], default=None)
    idle = common.minutes_since(last, ref) if last else None
    out['idle_min'] = idle
    state_text = '\n'.join(card['state'].values())
    limit = max(common.stale_minutes(pp), common.estimate_minutes(state_text))
    until = common.waiting_until(card['state'].get('waiting') or '', ref)
    overdue = common.minutes_since(common.epoch(until), ref) if until else None
    grace = waiting_overdue_minutes(common, pp)
    if until and until > ref:
        out['reason'] = '在等（until %s）' % common.iso(until)
    elif exhausted:
        out['reason'] = '在等額度重設'
    elif idle is None:
        out['reason'] = '沒有工具呼叫紀錄，也沒有啟動時刻；不判'
    elif overdue is not None and overdue >= grace and last < common.epoch(until):
        out.update(action='restart', reason='Waiting 過時限 %d 分（until %s，門檻 %d 分），時限後沒有工具呼叫' % (
            overdue, common.iso(until), grace))
    elif idle > limit:
        out.update(action='restart', reason='%d 分沒有工具呼叫（門檻 %d 分）' % (idle, limit))
    else:
        out['reason'] = '正常（%d 分前有工具呼叫）' % idle
    return out


def restart_args(common, pp, card, session, history, ref, fresh=False):
    """Arguments for launch.py: resume the old conversation first; a repeat within the hour (or fresh) starts from
    the card."""
    sess = common.read_json(common.session_file(pp, session), {}) or {}
    rec = common.read_json(common.launch_file(pp, session), {}) or {}
    role = rec.get('role') or sess.get('role') or ('lead' if common.card_field(card, 'kind') == 'lead' else 'worker')
    args = [role, '--card', str(card['path']), '--name', session]
    if rec.get('type'):
        args += ['--type', rec['type']]
    sid = sess.get('session_id') or (common.read_json(common.status_file(pp, session), {}) or {}).get('session_id')
    recent = [t for t in history if common.epoch(ref) - t <= FRESH_AFTER_MIN * 60]
    if sid and not recent and not fresh:
        args += ['--resume', str(sid)]
    return args


# ---------- lead wake (F4 deadline, F8 interval) and not-started workers (F5), card L#### ----------

def find_deadline(common, card, ref):
    """'deadline: 08:00' or 'deadline: 2026-12-03T08:00' in Waiting or the Must section -> datetime or None.
    HH:MM is the occurrence within 12 hours of ref, so 00:30 seen at 23:50 is tomorrow."""
    text = '\n'.join([card['state'].get('waiting') or '', card['sections'].get('must', '')])
    m = DEADLINE_RE.search(text)
    if not m:
        return None
    s = m.group(1)
    if '-' in s:
        return common.parse_iso(s)
    hh, mm = s.split(':')
    d = ref.replace(hour=int(hh) % 24, minute=int(mm) % 60, second=0, microsecond=0)
    if d - ref > timedelta(hours=12):
        d -= timedelta(days=1)
    elif ref - d > timedelta(hours=12):
        d += timedelta(days=1)
    return d


def deadline_phase(deadline, ref):
    if deadline - timedelta(minutes=DEADLINE_PRE_MIN) <= ref < deadline:
        return 'pre'
    if deadline <= ref < deadline + timedelta(minutes=DEADLINE_DUE_LATE_MIN):
        return 'due'
    return None


def wake_prompt(kind, deadline=None, minutes=None):
    if kind == 'pre':
        return ('看門：deadline %s 前 %d 分。收尾手上的事，準備總報告（an-09）；照 lead 卡 State 的 Next 做。'
                % (deadline.strftime('%H:%M'), DEADLINE_PRE_MIN))
    if kind == 'due':
        return '看門：deadline %s 到了。照 an-09 出總報告寫進 lead 卡，再照 Next 做。' % deadline.strftime('%H:%M')
    return ('看門：%d 分喚醒 1 次。照 lead 卡 State 的 Next 做；卡是 blocked 就重判 Next 有沒有可做的項，'
            '有就改回 doing（an-14 規則 9b）。' % minutes)


def lead_wake(common, pp, ref, state, alive_fn, seen):
    """The lead card's wake for this run: dict(card, session, kind, prompt, key, alive, pids) or (None, reason)."""
    path = common.lead_card(pp)
    card = common.read_card(path) if path else None
    if not card:
        return None, ''
    status = str(card['meta'].get('status', '')).lower()
    if status not in ('doing', 'blocked') or str(card['meta'].get('drive', 'auto') or 'auto').lower() != 'auto':
        return None, ''
    session = common.safe_name(common.card_field(card, 'owner'))
    if not session or session in seen:
        return None, ''
    alive, pids = alive_fn(common, pp, session)
    if alive is None:
        return None, '查不到行程；不喚醒'
    if quota_exhausted(common, pp, ref)[0]:
        return None, '額度用完；不喚醒'
    sess = common.read_json(common.session_file(pp, session), {}) or {}
    rec = common.read_json(common.launch_file(pp, session), {}) or {}
    tool = sess.get('last_tool_epoch') if isinstance(sess.get('last_tool_epoch'), (int, float)) else None
    if alive and tool is not None and common.minutes_since(tool, ref) < LEAD_BUSY_MIN:
        return None, '%d 分內有工具呼叫，正在做；不打斷' % LEAD_BUSY_MIN
    out = dict(card=card, session=session, alive=alive, pids=pids)
    deadline = find_deadline(common, card, ref)
    phase = deadline_phase(deadline, ref) if deadline else None
    key = '%s|%s' % (common.iso(deadline), phase) if phase else ''
    if phase and key not in state.get(DEADLINE_STATE, []):
        out.update(kind=phase, key=key, prompt=wake_prompt(phase, deadline),
                   reason='deadline %s %s' % (deadline.strftime('%H:%M'), '前 %d 分' % DEADLINE_PRE_MIN if phase == 'pre' else '到點'))
        return out, ''
    every = common.setting_int(pp, LEAD_WAKE_KEY, LEAD_WAKE_DEFAULT)
    marks = [x for x in (tool, rec.get('started_epoch'), (state.get(LEAD_WAKE_STATE) or {}).get(session))
             if isinstance(x, (int, float))]
    since = common.minutes_since(max(marks), ref) if marks else None
    if every > 0 and (since is None or since >= every):
        out.update(kind='interval', key='', prompt=wake_prompt('interval', minutes=every),
                   reason='%s 分沒動靜（每 %d 分喚醒）' % ('?' if since is None else '%d' % since, every))
        return out, ''
    return None, ''


def not_started(common, pp, ref, seen):
    """Workers launched NOT_STARTED_MIN or more ago whose card is still todo: list of dict(session, card, started)."""
    found = []
    launch_dir = pp.usage / 'launch'
    for f in sorted(launch_dir.glob('*.json')) if launch_dir.is_dir() else []:
        if f.name.endswith(('.settings.json', '.spec.json')):
            continue
        rec = common.read_json(f, {}) or {}
        session = rec.get('session') or f.stem
        if rec.get('role') != 'worker' or not rec.get('card') or session in seen:
            continue
        card = common.read_card(rec['card'])
        if not card or str(card['meta'].get('status', '')).lower() != 'todo':
            continue
        if str(card['meta'].get('drive', 'auto') or 'auto').lower() != 'auto':
            continue
        age = common.minutes_since(rec.get('started_epoch'), ref)
        if age is None or age < NOT_STARTED_MIN:
            continue
        found.append(dict(session=session, card=card, started=rec.get('started_epoch'), age=age))
    return found


def show_card(pp, path):
    return path.name if path.parent == pp.cards else str(path.relative_to(pp.root))


def run_extras(common, pp, ref, apply, state, state_path, seen, only, alive_fn, stop_fn, launch_fn, note_fn):
    """F5 then F4/F8. Returns (need, failed, lines)."""
    lines, need, failed = [], 0, 0
    stamp = ref.strftime('%Y-%m-%d %H:%M')
    lead_path = common.lead_card(pp)
    for w in not_started(common, pp, ref, seen):
        path = w['card']['path']
        if only and common.resolve_card(pp, only) != path:
            continue
        shown = show_card(pp, path)
        done = state.get(NOT_STARTED_STATE) or {}
        if w['session'] in done:
            need += 1
            lines.append('[%s] STOP %s｜%s｜啟動 %d 分卡仍 todo；已重開過 1 次，不再動，等人看' % (TOOL, shown, w['session'], w['age']))
            continue
        alive, pids = alive_fn(common, pp, w['session'])
        if alive is None:
            lines.append('[%s] WARN %s｜%s｜啟動 %d 分卡仍 todo；查不到行程，不動' % (TOOL, shown, w['session'], w['age']))
            continue
        why = '啟動 %d 分卡仍 todo，視為沒開工' % w['age']
        if not apply:
            need += 1
            lines.append('[%s] WARN %s｜%s｜%s；會%s從卡重開（乾跑，未動）' % (
                TOOL, shown, w['session'], why, '先停 pid %s 再' % pids if alive else ''))
            continue
        seen.add(w['session'])
        try:
            if alive and pids:
                stop_fn(pids)
            code, text = launch_fn(pp, restart_args(common, pp, w['card'], w['session'], [], ref, fresh=True))
        except Exception as e:
            code, text = 2, str(e)
        state = common.read_json(state_path, {}) or {}
        state.setdefault(NOT_STARTED_STATE, {})[w['session']] = common.epoch(ref)
        common.write_json(state_path, state)
        result = '已從卡重開' if code == 0 else '重開失敗（結束碼 %s）' % code
        line = '%s 看門：%s %s；%s' % (stamp, w['session'], why, result)
        for target in [path] + ([lead_path] if lead_path and lead_path != path else []):
            note_fn(common, pp, target, line)
        if code == 0:
            lines.append('[%s] OK %s｜%s｜%s；%s' % (TOOL, shown, w['session'], why, result))
        else:
            failed += 1
            lines.append('[%s] FAIL %s｜%s｜%s；%s：%s' % (TOOL, shown, w['session'], why, result,
                                                    (text.splitlines() or [''])[-1][:200]))
    if only and (not lead_path or common.resolve_card(pp, only) != lead_path):
        return need, failed, lines
    wake, why = lead_wake(common, pp, ref, state, alive_fn, seen)
    if not wake:
        if why:
            lines.append('[%s] OK 喚醒 lead｜%s' % (TOOL, why))
        return need, failed, lines
    shown = show_card(pp, wake['card']['path'])
    if not apply:
        need += 1
        lines.append('[%s] WARN %s｜%s｜%s；會%s接原對話喚醒（乾跑，未動）' % (
            TOOL, shown, wake['session'], wake['reason'], '先停 pid %s 再' % wake['pids'] if wake['alive'] else ''))
        return need, failed, lines
    seen.add(wake['session'])
    args = restart_args(common, pp, wake['card'], wake['session'], [], ref) + ['--prompt', wake['prompt']]
    try:
        if wake['alive'] and wake['pids']:
            stop_fn(wake['pids'])
        code, text = launch_fn(pp, args)
    except Exception as e:
        code, text = 2, str(e)
    state = common.read_json(state_path, {}) or {}
    state.setdefault(LEAD_WAKE_STATE, {})[wake['session']] = common.epoch(ref)
    if wake['key']:
        state[DEADLINE_STATE] = (state.get(DEADLINE_STATE) or [])[-9:] + [wake['key']]
    common.write_json(state_path, state)
    if code == 0:
        lines.append('[%s] OK %s｜%s｜%s；已喚醒' % (TOOL, shown, wake['session'], wake['reason']))
    else:
        failed += 1
        lines.append('[%s] FAIL %s｜%s｜%s；喚醒失敗（結束碼 %s）：%s' % (
            TOOL, shown, wake['session'], wake['reason'], code, (text.splitlines() or [''])[-1][:200]))
    return need, failed, lines


def run(root, apply=False, only=None, ref=None, alive_fn=default_alive, stop_fn=default_stop, launch_fn=default_launch,
        common=None, close_done=False, archive_fn=default_archive, note_fn=default_note):
    """Returns (exit code, lines)."""
    common = common or load_common(root)
    pp = common.paths(root)
    ref = ref or common.now()
    state_path = pp.usage / 'watch.state.json'
    state = common.read_json(state_path, {}) or {}
    if pp.pause.exists():
        # card L####: pause stops restarts only; closing finished or stale sessions still runs (12-03..12-05 every
        # pass was paused, so the 20:00 wrap-up never ran and done workers stayed open)
        need, failed, lines = wrapup(common, pp, ref, apply, state, state_path, only, close_done, alive_fn, stop_fn,
                                     archive_fn, note_fn)
        return (2 if failed else 1 if need else 0), ['[%s] OK 有暫停旗標，不重開' % TOOL] + lines
    lines, need, failed, seen = [], 0, 0, set()
    for path in common.all_cards(pp):
        card = common.read_card(path)
        if not card:
            continue
        if only and common.resolve_card(pp, only) != path:
            continue
        m = card['meta']
        if str(m.get('status', '')).lower() != 'doing' or str(m.get('drive', 'auto') or 'auto').lower() != 'auto':
            continue
        if not common.card_field(card, 'owner'):
            continue
        j = judge(common, pp, card, ref, alive_fn)
        shown = show_card(pp, path)
        if j['action'] == 'none' or j['session'] in seen:
            lines.append('[%s] %s %s｜%s｜%s' % (TOOL, 'WARN' if j['alive'] is None else 'OK', shown, j['session'],
                                                j['reason'] or '同一個 session 已處理'))
            continue
        seen.add(j['session'])
        history = [t for t in state.get(j['session'], []) if common.epoch(ref) - t <= RESTART_WINDOW_H * 3600]
        if len(history) >= MAX_RESTARTS:
            need += 1
            lines.append('[%s] STOP %s｜%s｜%s；%d 小時內已重開 %d 次，不再動，等人看' % (
                TOOL, shown, j['session'], j['reason'], RESTART_WINDOW_H, len(history)))
            continue
        args = restart_args(common, pp, card, j['session'], history, ref)
        how = '接原對話' if '--resume' in args else '從卡重開'
        if not apply:
            need += 1
            lines.append('[%s] WARN %s｜%s｜%s；會%s%s（乾跑，未動）' % (
                TOOL, shown, j['session'], j['reason'], '先停 pid %s 再' % j['pids'] if j['alive'] else '', how))
            continue
        try:
            if j['alive'] and j['pids']:
                stop_fn(j['pids'])
            code, text = launch_fn(pp, args)
        except Exception as e:      # the watch must never crash half way through the list
            code, text = 2, str(e)
        state[j['session']] = history + [common.epoch(ref)]
        common.write_json(state_path, state)
        if code == 0:
            lines.append('[%s] OK %s｜%s｜%s；已%s' % (TOOL, shown, j['session'], j['reason'], how))
        else:
            failed += 1
            lines.append('[%s] FAIL %s｜%s｜%s；重開失敗（結束碼 %s）：%s' % (
                TOOL, shown, j['session'], j['reason'], code, (text.splitlines() or [''])[-1][:200]))
    if not lines:
        lines.append('[%s] OK 沒有在做、自動推進、有負責人的卡' % TOOL)
    n, fl, more = run_extras(common, pp, ref, apply, state, state_path, seen, only, alive_fn, stop_fn, launch_fn, note_fn)
    need, failed, lines = need + n, failed + fl, lines + more
    n, fl, more = wrapup(common, pp, ref, apply, state, state_path, only, close_done, alive_fn, stop_fn,
                         archive_fn, note_fn)
    need, failed, lines = need + n, failed + fl, lines + more
    return (2 if failed else 1 if need else 0), lines


def stale_predecessors(pp, apply, run_fn=None):
    """Card L####: session_stop.py --stale-predecessors closes predecessors on standby past the max."""
    tool = pp.root / '20_shared' / '30_tools' / 'cli' / 'session-stop' / 'session_stop.py'
    if not tool.is_file():
        return 0, 0, ['[%s] WARN 找不到 %s，前任不收' % (TOOL, tool)]
    cmd = [sys.executable, str(tool), '--stale-predecessors'] + (['--apply'] if apply else [])
    r = (run_fn or subprocess.run)(cmd, cwd=str(pp.root), capture_output=True, timeout=180)
    text = (r.stdout or b'').decode('utf-8', 'replace')
    lines = [ln for ln in text.splitlines() if ln.strip() and '沒有待命超過' not in ln]
    return (1 if lines and not apply else 0), (1 if r.returncode == 2 else 0), lines


def wrapup(common, pp, ref, apply, state, state_path, only, close_done, alive_fn, stop_fn, archive_fn, note_fn):
    """Closing passes that run even while paused: stale predecessors every pass, done workers once a day."""
    need, failed, lines = 0, 0, []
    if only:
        return need, failed, lines
    n, fl, lines = stale_predecessors(pp, apply)
    need, failed = need + n, failed + fl
    if close_done or daily_due(daily_conf(common, pp), state, ref):
        n, fl, more, complete = daily_close(common, pp, ref, apply, alive_fn, stop_fn, archive_fn, note_fn)
        need, failed, lines = need + n, failed + fl, lines + more
        if apply and complete and not close_done:
            state = common.read_json(state_path, {}) or {}
            state[DAILY_STATE] = ref.date().isoformat()
            common.write_json(state_path, state)
    return need, failed, lines


def log_path(usage, now):
    """F031 (L####): co-13 log location usage/logs/watch/<yyyyMMdd>.log."""
    return usage / 'logs' / 'watch' / ('%s.log' % now.strftime('%Y%m%d'))


def main(argv=None):
    ap = argparse.ArgumentParser(prog=TOOL)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--card')
    ap.add_argument('--root')
    ap.add_argument('--close-done', action='store_true', help='不等 20:00，現在就跑每日收尾（仍要 --apply 才動）')
    a = ap.parse_args(argv)
    root = Path(a.root).resolve() if a.root else find_root()
    if not root:
        print('[%s] FAIL 找不到根（同時有 10_rulebook 與 20_shared 的夾）' % TOOL)
        return 2
    common = load_common(root)
    common.reconfigure_stdout()
    t0 = time.time()
    try:
        code, lines = run(root, a.apply, a.card, common=common, close_done=a.close_done)
    except Exception as e:
        code, lines = 2, ['[%s] FAIL %s' % (TOOL, e)]
    stamp = common.iso(common.now())
    try:
        log = log_path(common.paths(root).usage, common.now())
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, 'a', encoding='utf-8', newline='\n') as f:
            for ln in lines:
                f.write('%s\t%s\t%s\n' % (stamp, 'apply' if a.apply else 'dry', ln))
    except OSError:
        pass
    if sys.stdout is not None:
        try:
            print('\n'.join(lines))
            print('[%s] %.2f 秒' % (TOOL, time.time() - t0))
        except Exception:
            pass
    return code


if __name__ == '__main__':
    sys.exit(main())
