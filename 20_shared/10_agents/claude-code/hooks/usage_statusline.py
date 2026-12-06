# 用途：狀態列程式。印 1 行（模型、context、5 小時與 7 天額度）；把 rate_limits 原子寫入 usage\quota.json（另記全部鍵名與 5h／7d 以外的視窗）；把本 session 的 context 用量寫入 usage\sessions\<session>.status.json
# 用法：由角色設定檔的 statusLine 呼叫；stdin 收狀態列的 JSON（欄位見 https://code.claude.com/docs/en/statusline ，2026-12-06 查；context_window.used_percentage 對壓縮窗算，關掉自動壓縮才對全窗）
# 結束碼：恆 0（寫檔失敗仍印狀態列）
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

WINDOWS = (('five_hour', '5h'), ('seven_day', '7d'))
ACTIVITY_KEEP_S = 8 * 86400   # forget sessions idle longer than one 7-day window plus a day


def local_iso(epoch):
    try:
        return datetime.fromtimestamp(float(epoch)).isoformat(timespec='seconds')
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def pick_window(rl, key):
    w = rl.get(key) if isinstance(rl, dict) else None
    if not isinstance(w, dict):
        return None
    try:
        return {'used_percentage': float(w.get('used_percentage')), 'resets_at': float(w.get('resets_at')),
                'resets_at_local': local_iso(w.get('resets_at'))}
    except (TypeError, ValueError):
        return None


def merge_window(prev, new, now_epoch, fresh=None):
    """fresh: True when this session made an API call since its last report (its rate_limits are current), False for
    a repaint of an idle session (its reading may predate a usage reset), None when that cannot be told.
    A fresh reading replaces the held one even when lower: a usage reset lowers usage without moving resets_at.
    A non-fresh reading never overrides a live one in the same window. With fresh unknown, keep the
    higher reading as before. seen_epoch is when a session last confirmed the held reading. A window already past its
    reset is kept until a newer one arrives, so readers can tell 'reset, next window not started' from 'no reading'."""
    def live(w):
        return isinstance(w, dict) and isinstance(w.get('resets_at'), (int, float)) and w['resets_at'] > now_epoch
    if not live(prev):
        if new:
            return dict(new, seen_epoch=now_epoch)
        return dict(prev) if isinstance(prev, dict) and isinstance(prev.get('resets_at'), (int, float)) else None
    if not new:
        return dict(prev, stale=True)
    if new['resets_at'] <= now_epoch:
        return dict(prev, stale=True)
    same = abs(new['resets_at'] - prev['resets_at']) <= 120
    if not same:
        return dict(new, seen_epoch=now_epoch) if new['resets_at'] > prev['resets_at'] else dict(prev)
    if fresh:
        return dict(new, seen_epoch=now_epoch)
    if fresh is None and new['used_percentage'] >= (prev.get('used_percentage') or 0):
        return dict(new, seen_epoch=now_epoch)
    held = dict(prev)
    held.pop('stale', None)
    return held


def track_activity(prev, data, now_epoch):
    """(fresh, activity). activity maps session_id -> last total_input_tokens and when it changed; a change means the
    session made an API call, so its rate_limits are current. fresh is None without a session_id or token count."""
    old = (prev or {}).get('activity')
    act = {k: v for k, v in old.items() if isinstance(v, dict) and isinstance(v.get('epoch'), (int, float))
           and now_epoch - v['epoch'] < ACTIVITY_KEEP_S} if isinstance(old, dict) else {}
    sid = data.get('session_id')
    tokens = (data.get('context_window') or {}).get('total_input_tokens')
    if not isinstance(sid, str) or not sid or not isinstance(tokens, (int, float)):
        return None, act
    seen = act.get(sid)
    fresh = not (isinstance(seen, dict) and seen.get('tokens') == tokens)
    if fresh:
        act[sid] = {'tokens': tokens, 'epoch': round(now_epoch, 2)}
    return fresh, act


def extra_keys(rl):
    """Windows in rate_limits other than five_hour and seven_day that carry used_percentage and resets_at.
    The docs list no per-model window (card L####); this keeps any that a later version adds, under its own key."""
    known = {k for k, _ in WINDOWS}
    return sorted(k for k in rl if isinstance(k, str) and k not in known and pick_window(rl, k))


def build_quota(data, now, prev, session):
    rl = data.get('rate_limits')
    if not isinstance(rl, dict):
        return None
    extras = extra_keys(rl)
    got = any(pick_window(rl, k) for k, _ in WINDOWS) or extras
    if not got:
        return None
    rec = {'captured_at': common.iso(now), 'captured_epoch': round(common.epoch(now), 2),
           'session': session, 'session_id': data.get('session_id'),
           'rate_limit_keys': sorted(k for k in rl if isinstance(k, str))}
    fresh, activity = track_activity(prev, data, common.epoch(now))
    for key, _ in WINDOWS:
        rec[key] = merge_window((prev or {}).get(key), pick_window(rl, key), common.epoch(now), fresh)
    old = (prev or {}).get('extra_windows')
    old = old if isinstance(old, dict) else {}
    extra = {}
    for key in sorted(set(extras) | set(old)):
        w = merge_window(old.get(key), pick_window(rl, key), common.epoch(now), fresh)
        if w:
            extra[key] = w
    if extra:
        rec['extra_windows'] = extra
    if activity:
        rec['activity'] = activity
    return rec


def fmt_pct(v):
    try:
        return '%d%%' % round(float(v))
    except (TypeError, ValueError):
        return '-'


def status_line(data, quota, now):
    cw = data.get('context_window') or {}
    model = (data.get('model') or {}).get('display_name') or '?'
    # used_percentage counts against the auto-compact window since CC 2.1.336 (same as /context), so the label says so;
    # the token count after it is the absolute size that handoff thresholds read
    ctx = 'ctx 壓縮窗 ' + fmt_pct(cw.get('used_percentage'))
    tok = cw.get('total_input_tokens')
    if isinstance(tok, (int, float)) and tok > 0:
        ctx += ' %dk' % round(tok / 1000)
    parts = [model, ctx]
    for key, label in WINDOWS:
        state, pct, reset = common.quota_window_state(quota, key, now)
        if state == 'ok':
            fmt = '%H:%M' if reset.date() == now.date() else '%m-%d %H:%M'
            parts.append('%s %s @%s' % (label, fmt_pct(pct), reset.strftime(fmt)))
        elif state == 'reset':
            parts.append(label + ' 0%(推得)')
        else:
            parts.append(label + ' -')
    return ' | '.join(parts)


def main():
    common.reconfigure_stdout()
    data, quota, now = {}, None, common.now()
    try:
        data = json.loads(sys.stdin.buffer.read().decode('utf-8-sig') or '{}')
        if not isinstance(data, dict):
            data = {}
        pp = common.paths()
        session = common.session_name(data)
        prev = common.read_json(pp.quota)
        quota = build_quota(data, now, prev if isinstance(prev, dict) else None, session)
        if quota:
            common.write_json(pp.quota, quota)
        else:
            quota = prev if isinstance(prev, dict) else None
        cw = data.get('context_window') or {}
        if data.get('session_id') or cw:
            common.write_json(common.status_file(pp, session), {
                'session': session, 'session_id': data.get('session_id'),
                'model': (data.get('model') or {}).get('id') or (data.get('model') or {}).get('display_name'),
                'context_tokens': cw.get('total_input_tokens'), 'context_pct': cw.get('used_percentage'),
                'context_size': cw.get('context_window_size'),
                'updated_at': common.iso(now), 'updated_epoch': round(common.epoch(now), 2)})
    except Exception:
        pass
    try:
        print(status_line(data, quota, now))
    except Exception:
        print('?')
    return 0


if __name__ == '__main__':
    sys.exit(main())
