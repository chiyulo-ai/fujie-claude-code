# turn_line.py: the one line, raw prompt saved, pause flag set and cleared, machine load.
import json
import os
import shutil
import time
from datetime import datetime, timedelta

import pytest

import common
from conftest import load, run_script

m = load('turn_line')
NOW = datetime(2026, 11, 22, 3, 10, 0)


def env(root, role='lead'):
    return {'AI_ROOT': str(root), 'AI_SESSION': 'lead-1', 'AI_ROLE': role, 'AI_NOW': NOW.isoformat()}


def ctx(out):
    return json.loads(out)['hookSpecificOutput']['additionalContext']


def test_line_without_quota_says_unknown(root):
    code, out = run_script('turn_line', {'hook_event_name': 'UserPromptSubmit', 'prompt': '繼續'}, env(root))
    text = ctx(out)
    assert code == 0 and '2026-11-22' in text and '03:10' in text and '額度未知' in text and '\n' not in text


def test_line_with_quota(root):
    pp = common.paths(root)
    common.write_json(pp.quota, {
        'captured_epoch': NOW.timestamp(),
        'five_hour': {'used_percentage': 42.4, 'resets_at': (NOW + timedelta(hours=2)).timestamp()},
        'seven_day': {'used_percentage': 61.0, 'resets_at': (NOW + timedelta(days=3)).timestamp()}})
    text = ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])
    assert '5h 42% 重設 05:10' in text and '7d 61% 重設 11-25 03:10' in text


def test_line_shows_extra_windows_in_force(root):
    # card L####: an extra window in quota.json (e.g. a per-model weekly one) gets its own part; a reset one does not
    pp = common.paths(root)
    common.write_json(pp.quota, {
        'captured_epoch': NOW.timestamp(),
        'five_hour': {'used_percentage': 42.4, 'resets_at': (NOW + timedelta(hours=2)).timestamp()},
        'seven_day': {'used_percentage': 61.0, 'resets_at': (NOW + timedelta(days=3)).timestamp()},
        'extra_windows': {'seven_day_frontier': {'used_percentage': 76.2, 'resets_at': (NOW + timedelta(days=3)).timestamp()},
                          'old_one': {'used_percentage': 9, 'resets_at': (NOW - timedelta(hours=1)).timestamp()}}})
    text = ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])
    assert '7d 61% 重設 11-25 03:10｜seven_day_frontier 76%' in text and 'old_one' not in text


def test_reset_window_not_started_is_inferred_zero(root):
    # card L####: the old 5h window had reset and no session had a reply in the new one yet
    pp = common.paths(root)
    common.write_json(pp.quota, {
        'captured_epoch': (NOW - timedelta(hours=4)).timestamp(),
        'five_hour': {'used_percentage': 99, 'resets_at': (NOW - timedelta(minutes=5)).timestamp()},
        'seven_day': {'used_percentage': 30, 'resets_at': (NOW + timedelta(days=3)).timestamp()}})
    text = ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])
    assert '5h 0%（推得：03:05 已重設，新視窗未開始）' in text and '7d 30%' in text and '未知' not in text


@pytest.mark.parametrize('key,age,want', [
    ('five_hour', timedelta(hours=4, minutes=59), 'reset'), ('five_hour', timedelta(hours=5), 'unknown'),
    ('five_hour', timedelta(hours=10), 'unknown'), ('seven_day', timedelta(days=6), 'reset'),
    ('seven_day', timedelta(days=7), 'unknown'), ('other', timedelta(minutes=1), 'unknown')])
def test_reset_older_than_one_window_is_unknown(key, age, want):
    # review L####: a source broken after the reset must not keep showing an inferred 0% forever
    q = {key: {'used_percentage': 95, 'resets_at': (NOW - age).timestamp()}}
    assert common.quota_window_state(q, key, NOW)[0] == want


def test_line_reset_long_ago_says_unknown(root):
    pp = common.paths(root)
    common.write_json(pp.quota, {
        'five_hour': {'used_percentage': 95, 'resets_at': (NOW - timedelta(hours=10)).timestamp()},
        'seven_day': {'used_percentage': 98, 'resets_at': (NOW - timedelta(days=3)).timestamp()}})
    text = ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])
    assert '5h 未知' in text and '7d 0%（推得' in text


@pytest.mark.parametrize('five', [None, 'garbage', {'used_percentage': 'x', 'resets_at': 1},
                                  {'used_percentage': 10}, {'resets_at': 'soon', 'used_percentage': 5}])
def test_broken_source_is_unknown(root, five):
    pp = common.paths(root)
    common.write_json(pp.quota, {'five_hour': five,
                                 'seven_day': {'used_percentage': 30, 'resets_at': (NOW + timedelta(days=3)).timestamp()}})
    text = ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])
    assert '5h 未知' in text and '推得' not in text
    common.write_text(pp.quota, '{not json')
    assert '額度未知' in ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])


def test_raw_prompt_saved(root):
    run_script('turn_line', {'prompt': '第一段\n第二段'}, env(root))
    run_script('turn_line', {'prompt': '同一秒的第二則'}, env(root))
    files = sorted((common.paths(root).raw / 'lead-1').glob('*.md'))
    assert len(files) == 2
    text = files[0].read_text(encoding='utf-8')
    assert text.startswith('---\ntype: Raw Prompt') and '第一段\n第二段' in text


@pytest.mark.parametrize('prompt,want', [
    ('先暫停一下', 'pause'), ('今天收工', 'pause'), ('開工', 'resume'), ('先暫停，等等，還是開工', 'resume'),
    ('不要暫停，繼續', None), ('別收工', None), ('<task-notification>worker 已收工</task-notification>', None),
    ('繼續做', None), ('', None),
])
def test_flag_action(prompt, want):
    assert m.flag_action(prompt) == want


def test_pause_then_resume(root):
    pp = common.paths(root)
    out = ctx(run_script('turn_line', {'prompt': '先收工'}, env(root))[1])
    assert pp.pause.exists() and '暫停旗標' in out
    out = ctx(run_script('turn_line', {'prompt': '開工'}, env(root))[1])
    assert not pp.pause.exists() and '已清暫停旗標' in out


def test_worker_message_does_not_set_flag(root):
    run_script('turn_line', {'prompt': '這張卡收工前先 commit'}, env(root, role='worker'))
    assert not common.paths(root).pause.exists()


def write_transcript(path, ids):
    rows = [{'type': 'assistant', 'message': {'id': i, 'content': [{'type': 'tool_use', 'id': 'toolu_x'}]}} for i in ids]
    rows.append({'type': 'user', 'message': {'content': 'x'}})
    path.write_text('\n'.join(json.dumps(r, separators=(',', ':')) for r in rows) + '\n', encoding='utf-8')


def test_call_count_and_context(root, tmp_path):
    tx = tmp_path / 't.jsonl'
    write_transcript(tx, ['msg_a', 'msg_a', 'msg_b'])       # one call can span several rows
    pp = common.paths(root)
    common.write_json(common.status_file(pp, 'lead-1'), {'context_tokens': 147763})
    text = ctx(run_script('turn_line', {'prompt': 'x', 'transcript_path': str(tx)}, env(root))[1])
    assert '本 session 第 3 次呼叫' in text and '對話 148k／交棒 ' in text and '\n' not in text


def test_no_transcript_or_status_leaves_parts_out(root, tmp_path):
    text = ctx(run_script('turn_line', {'prompt': 'x', 'transcript_path': str(tmp_path / 'none.jsonl')}, env(root))[1])
    assert '次呼叫' not in text and '對話' not in text and '03:10' in text


def test_subagent_and_bad_input_are_silent(root):
    assert run_script('turn_line', {'prompt': 'x', 'agent_id': 'a'}, env(root)) == (0, '')
    assert run_script('turn_line', b'{bad', env(root)) == (0, '')


# ---------- machine load (card L####) ----------

GB = 1024 ** 3
LOAD = {'cpu': 23.4, 'mem': (int(5.2 * GB), 33.2), 'sessions': 10}


def write_limits(root, value):
    common.write_json(root / '10_rulebook' / '50_settings' / 'agents' / 'claude-code' / 'hooks.json',
                      {'table': 'claude-code.hooks', 'entries': [{'id': m.LOAD_KEY, 'value': value}]})


def test_default_load_limits_each_item():
    # te-06: the fallback must match the settings entry claude-code.hooks.load_limits
    assert m.DEFAULT_LOAD_LIMITS == {'cpu_pct': 85, 'mem_free_pct': 15, 'sessions': 12}
    assert m.CPU_SAMPLE_SECONDS == 0.1


def test_load_text_normal():
    assert m.load_text(LOAD, m.DEFAULT_LOAD_LIMITS) == 'CPU 23%｜記憶體可用 5.2GB（33%）｜claude 10 個'


def test_line_carries_load_after_quota(root):
    text = m.line(common.paths(root), NOW, load=LOAD)
    assert text == '現在 2026-11-22（日）03:10｜額度未知｜CPU 23%｜記憶體可用 5.2GB（33%）｜claude 10 個'


def test_real_read_is_fast_and_shaped():
    t = time.perf_counter()
    load_now = m.read_load()
    took = time.perf_counter() - t
    assert took < 0.2
    assert load_now['cpu'] is None or 0 <= load_now['cpu'] <= 100
    assert load_now['mem'] is None or (load_now['mem'][0] > 0 and 0 < load_now['mem'][1] <= 100)
    assert load_now['sessions'] is None or load_now['sessions'] >= 0


def test_hook_line_shows_load(root):
    text = ctx(run_script('turn_line', {'prompt': 'x'}, env(root))[1])
    assert 'CPU ' in text and '記憶體可用 ' in text and 'claude ' in text and '\n' not in text


def test_claude_sessions_skips_child_helpers():
    procs = [(1, 0, 'explorer.exe'), (10, 1, 'claude.exe'), (11, 10, 'claude.exe'), (20, 5, 'claude'),
             (30, 10, 'node.exe'), (40, 1, 'claude-helper.exe')]
    assert m.claude_sessions(procs) == 2


def test_failed_reads_leave_parts_out(root, monkeypatch):
    def boom(*a, **k):
        raise OSError('no access')
    monkeypatch.setattr(m, '_cpu_times', boom)
    monkeypatch.setattr(m, 'memory_free', boom)
    monkeypatch.setattr(m, '_processes', boom)
    assert m.read_load() == {'cpu': None, 'mem': None, 'sessions': None}
    assert m.line(common.paths(root), NOW) == '現在 2026-11-22（日）03:10｜額度未知'
    monkeypatch.setattr(m, '_cpu_times', lambda: None)
    assert m.cpu_percent(0) is None
    assert m.load_text({'cpu': None, 'mem': (2 * GB, 10.0), 'sessions': None}, m.DEFAULT_LOAD_LIMITS) == \
        '記憶體可用 2.0GB（10%）｜負載高（記憶體）：先不開新 worker'


def test_load_text_crash_does_not_block_line(root, monkeypatch):
    monkeypatch.setattr(m, 'load_text', lambda *a: 1 / 0)
    assert m.line(common.paths(root), NOW, load=LOAD) == '現在 2026-11-22（日）03:10｜額度未知'


@pytest.mark.parametrize('load,want', [
    ({'cpu': 85, 'mem': None, 'sessions': None}, 'CPU 85%｜負載高（CPU）：先不開新 worker'),
    ({'cpu': 84.4, 'mem': (GB, 15.5), 'sessions': 11}, 'CPU 84%｜記憶體可用 1.0GB（16%）｜claude 11 個'),
    ({'cpu': 99, 'mem': (GB, 5.0), 'sessions': 12},
     'CPU 99%｜記憶體可用 1.0GB（5%）｜claude 12 個｜負載高（CPU、記憶體、session 數）：先不開新 worker')])
def test_over_limit_hint(load, want):
    assert m.load_text(load, m.DEFAULT_LOAD_LIMITS) == want


def test_limits_come_from_settings(root):
    write_limits(root, {'cpu_pct': 20, 'mem_free_pct': 'bad', 'sessions': True})
    pp = common.paths(root)
    assert m.load_limits(pp) == {'cpu_pct': 20, 'mem_free_pct': 15, 'sessions': 12}
    assert m.line(pp, NOW, load=LOAD).endswith('｜claude 10 個｜負載高（CPU）：先不開新 worker')
    write_limits(root, 'garbage')
    assert m.load_limits(pp) == m.DEFAULT_LOAD_LIMITS


# card L####: the lead's line carries the cc-update reminder; the due rule itself is tested with cc_update.py
CC_UPDATE_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', '30_tools', 'cli', 'cc-update',
                             'cc_update.py')


DUE_NOW = NOW.replace(hour=5)     # reminder starts at 05:00; NOW (03:10) stays for the other tests


def due_env(root, role='lead', at=DUE_NOW):
    return dict(env(root, role), AI_NOW=at.isoformat())


def with_cc_update(root):
    dst = root / '20_shared' / '30_tools' / 'cli' / 'cc-update'
    dst.mkdir(parents=True)
    shutil.copy(CC_UPDATE_SRC, dst / 'cc_update.py')
    return root / '20_shared' / '20_work' / 'usage' / 'cc-update'


def test_cc_update_reminder_for_lead_until_run(root):
    data = with_cc_update(root)
    text = ctx(run_script('turn_line', {'prompt': 'x'}, due_env(root))[1])
    assert text.count('｜cc-update 今天未跑：照 skill whats-new 跑') == 1
    data.mkdir(parents=True)
    common.write_json(data / 'state.json', {'fetched': DUE_NOW.strftime('%Y-%m-%d')})
    assert 'cc-update' not in ctx(run_script('turn_line', {'prompt': 'x'}, due_env(root))[1])


def test_cc_update_reminder_not_for_others_nor_before_five(root):
    with_cc_update(root)
    assert 'cc-update' not in ctx(run_script('turn_line', {'prompt': 'x'}, due_env(root, role='sub-lead'))[1])
    early = due_env(root, at=DUE_NOW.replace(hour=4, minute=59))
    assert 'cc-update' not in ctx(run_script('turn_line', {'prompt': 'x'}, early)[1])


def test_cc_update_reminder_silent_without_tool(root):
    assert 'cc-update' not in ctx(run_script('turn_line', {'prompt': 'x'}, due_env(root))[1])


def test_cc_update_tool_fixed_value():
    assert m.CC_UPDATE_TOOL == ('cc-update', 'cc_update.py')
