# After a usage reset the hook kept printing 7d 100%. A fresh lower reading must replace the held one,
# and an idle repaint must not.
from datetime import datetime, timedelta

import common
from conftest import run_script

NOW = datetime(2026, 12, 4, 12, 22, 0)
R5 = (NOW + timedelta(hours=3)).timestamp()
R7 = (NOW + timedelta(days=2, hours=12)).timestamp()


def payload(seven, tokens, sid='s-active'):
    return {'session_id': sid, 'model': {'display_name': 'M'},
            'context_window': {'used_percentage': 5, 'total_input_tokens': tokens, 'context_window_size': 1000000},
            'rate_limits': {'five_hour': {'used_percentage': 15.0, 'resets_at': R5},
                            'seven_day': {'used_percentage': seven, 'resets_at': R7}}}


def sl(root, p, at=NOW, session='lead-1'):
    return run_script('usage_statusline', p, {'AI_ROOT': str(root), 'AI_SESSION': session, 'AI_NOW': at.isoformat()})


def seven(root):
    return common.read_json(common.paths(root).quota)['seven_day']


def test_fresh_lower_reading_after_reset_replaces_held_value(root):
    sl(root, payload(100.0, 1000, 'old'), NOW - timedelta(hours=2))
    sl(root, payload(43.0, 2000), NOW)
    w = seven(root)
    assert w['used_percentage'] == 43.0 and w['seen_epoch'] == NOW.timestamp()


def test_idle_repaint_cannot_restore_pre_reset_value(root):
    sl(root, payload(100.0, 1000, 'idle'), NOW - timedelta(hours=2))
    sl(root, payload(43.0, 2000), NOW - timedelta(minutes=5))
    sl(root, payload(100.0, 1000, 'idle'), NOW)            # same tokens: no API call since its last report
    w = seven(root)
    assert w['used_percentage'] == 43.0 and w['seen_epoch'] == (NOW - timedelta(minutes=5)).timestamp()


def test_idle_repaint_cannot_lower_either(root):
    sl(root, payload(60.0, 1000, 'idle'), NOW - timedelta(minutes=10))
    sl(root, payload(70.0, 5000), NOW - timedelta(minutes=5))
    sl(root, payload(60.0, 1000, 'idle'), NOW)
    assert seven(root)['used_percentage'] == 70.0


def test_activity_forgets_sessions_idle_over_eight_days(root):
    sl(root, payload(10.0, 1000, 'gone'), NOW - timedelta(days=9))
    sl(root, payload(20.0, 1000), NOW)
    act = common.read_json(common.paths(root).quota)['activity']
    assert list(act) == ['s-active'] and act['s-active'] == {'tokens': 1000, 'epoch': round(NOW.timestamp(), 2)}
