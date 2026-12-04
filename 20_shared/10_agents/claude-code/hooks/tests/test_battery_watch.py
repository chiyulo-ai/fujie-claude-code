# battery_watch.py：judge 用自建樣本；check 用假讀數；子行程驗 stdout；不讀真電池
import json
import time

import pytest

from conftest import load, run_script

m = load('battery_watch')


def seq(online, pct, nets, step=60):
    now = time.time()
    return [{'t': now - step * (len(nets) - 1 - i), 'online': online, 'pct': pct, 'net': n} for i, n in enumerate(nets)]


@pytest.mark.parametrize('s,want', [
    (seq(1, 50, [8000] * 6), ''),
    (seq(1, 50, [-3000] * 7), '耗大於充'),
    (seq(1, 50, [5000, 5000, -3000, -3000, -3000, -3000]), ''),
    (seq(1, 10, [2000] * 3), '充太慢'),
    (seq(1, 10, [8000] * 3), ''),
    (seq(0, 60, [-20000]), ''),
    (seq(0, 35, [-20000]), ''),
    (seq(0, 20, [-20000]), '危險'),
])
def test_judge(s, want):
    got = m.judge(s)
    assert got == '' if want == '' else want in got


def test_info_line_only_when_enabled():
    cfg = dict(m.defaults(), info=True)
    assert '電量 35%' in m.judge(seq(0, 35, [-20000]), cfg)
    assert m.judge(seq(0, 35, [-20000])) == ''


def test_floor_from_cfg():
    cfg = dict(m.defaults(), crit=30)
    assert '危險' in m.judge(seq(0, 25, [-20000]), cfg)
    assert m.judge(seq(0, 25, [-20000])) == ''


def test_load_cfg_reads_settings():
    cfg = m.load_cfg()
    assert set(cfg) == set(m.defaults())
    assert isinstance(cfg['info'], bool)


def test_check(tmp_path):
    p = str(tmp_path / 'state.json')
    assert m.check(p, (1, 80, 5000), dry=True).startswith('OK')
    assert m.check(p, (1, 80, 5000)) == ''


def test_repeat_suppressed(tmp_path):
    p, t = str(tmp_path / 'state.json'), time.time()
    assert '危險' in m.check(p, (0, 15, -9000), now=t)
    assert m.check(p, (0, 15, -9000), now=t + 60) == ''
    assert '危險' in m.check(p, (0, 15, -9000), now=t + m.ALERT_GAP_SEC + 1)


def test_bad_state_rebuilt(tmp_path):
    p = tmp_path / 'state.json'
    p.write_text('[壞', encoding='utf-8')
    assert '危險' in m.check(str(p), (0, 10, -9000))


def run(tmp_path, payload):
    p = tmp_path / 'state.json'
    p.write_text(json.dumps({'samples': seq(0, 10, [-9000]), 'alert_t': 0, 'alert_msg': ''}), encoding='utf-8')
    return run_script('battery_watch', payload, env={'CC_BATTERY_STATE': str(p)})


def test_warn_output(tmp_path):
    rc, out = run(tmp_path, {'hook_event_name': 'UserPromptSubmit'})
    o = json.loads(out)['hookSpecificOutput']
    assert rc == 0 and o['hookEventName'] == 'UserPromptSubmit' and '危險' in o['additionalContext']


def test_subagent_silent(tmp_path):
    assert run(tmp_path, {'hook_event_name': 'PostToolUse', 'agent_id': 'a1'}) == (0, '')


def test_bad_stdin_silent(tmp_path):
    assert run(tmp_path, b'not json') == (0, '')
