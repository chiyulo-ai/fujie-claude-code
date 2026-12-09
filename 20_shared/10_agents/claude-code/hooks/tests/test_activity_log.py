# activity_log.py: tool stamp, card-write counter and reminder, denied log, last reply, StopFailure, handoff reminder.
import json
from datetime import datetime

import common
from conftest import make_card, run_script
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

S = 'worker-L0001'
NOW = '2026-11-22T03:20:00'


def env(root, card=None, role='worker'):
    e = {'AI_ROOT': str(root), 'AI_SESSION': S, 'AI_ROLE': role, 'AI_NOW': NOW}
    if card:
        e['AI_CARD'] = str(card)
    return e


def rec(root):
    return common.read_json(common.session_file(common.paths(root), S))


def tool(root, e, name='PowerShell', event='PostToolUse', **ti):
    return run_script('activity_log', {'hook_event_name': event, 'session_id': 'sid-1', 'tool_name': name,
                                       'tool_input': ti or {'command': 'git status'}, 'cwd': str(root)}, e)


def test_tool_call_stamps_time_and_resets_stop_blocks(root):
    pp = common.paths(root)
    common.write_json(common.session_file(pp, S), {'stop_blocks': 3})
    assert tool(root, env(root)) == (0, '')
    r = rec(root)
    assert r['last_tool_at'] == NOW and r['last_tool'] == 'PowerShell' and r['tool_calls'] == 1
    assert r['last_tool_epoch'] == datetime.fromisoformat(NOW).timestamp()
    assert r['stop_blocks'] == 0 and r['session_id'] == 'sid-1' and r['role'] == 'worker'


def batch(root, e, *calls, **extra):
    tc = [{'tool_name': n, 'tool_input': ti, 'tool_use_id': 't%d' % i, 'tool_response': {}} for i, (n, ti) in enumerate(calls)]
    return run_script('activity_log', dict({'hook_event_name': 'PostToolBatch', 'session_id': 'sid-1', 'tool_calls': tc,
                                            'cwd': str(root)}, **extra), e)


PS = ('PowerShell', {'command': 'git status'})


def test_post_tool_use_counts_calls_but_does_not_remind(root):
    card = make_card(root)
    e = env(root, card)
    outs = [tool(root, e)[1] for _ in range(10)]
    assert all(o == '' for o in outs)
    assert rec(root)['calls_since_card_write'] == 10              # stop_gate still reads the per-call counter


def test_reminder_after_10_batches_without_card_write(root):
    card = make_card(root)
    e = env(root, card)
    outs = [batch(root, e, PS, PS, PS)[1] for _ in range(10)]   # 30 parallel calls = 10 batches
    assert all(o == '' for o in outs[:9])
    o = json.loads(outs[9])['hookSpecificOutput']
    assert o['hookEventName'] == 'PostToolBatch' and '10 批' in o['additionalContext'] and '\n' not in o['additionalContext']
    assert rec(root)['batches_since_card_write'] == 10


def test_card_write_in_batch_resets_batch_counter(root):
    card = make_card(root)
    e = env(root, card)
    for _ in range(4):
        batch(root, e, PS)
    batch(root, e, PS, ('Edit', {'file_path': str(card), 'old_string': 'a', 'new_string': 'b'}))
    assert rec(root)['batches_since_card_write'] == 0


def test_subagent_batch_is_ignored(root):
    card = make_card(root)
    e = env(root, card)
    for _ in range(12):
        assert batch(root, e, PS, agent_id='a1') == (0, '')
    assert 'batches_since_card_write' not in (rec(root) or {})


def test_batch_without_card_env_does_not_remind(root):
    e = env(root)
    assert all(batch(root, e, PS)[1] == '' for _ in range(10))


def test_card_write_resets_counter(root):
    card = make_card(root)
    e = env(root, card)
    for _ in range(4):
        tool(root, e)
    tool(root, e, name='Edit', file_path=str(card), old_string='a', new_string='b')
    r = rec(root)
    assert r['calls_since_card_write'] == 0 and r['last_card_write_at'] == NOW


def test_card_py_on_own_card_counts_as_card_write(root):
    card = make_card(root)
    e = env(root, card)
    for _ in range(3):
        tool(root, e)
    tool(root, e, command='python 20_shared/30_tools/cli/card/card.py do L0001 --now x --apply')
    assert rec(root)['calls_since_card_write'] == 0
    for _ in range(4):
        batch(root, e, PS)
    batch(root, e, ('Bash', {'command': f'cd /c/proj && python "{C_DRIVE}/x/card.py" state L0001 --next y --apply'}))
    assert rec(root)['batches_since_card_write'] == 0


def test_card_py_on_other_card_or_read_only_does_not_count(root):
    card = make_card(root)
    e = env(root, card)
    for cmd in ('python card.py do L00012 --apply', 'python card.py do L0002 --apply',
                'python card.py show L0001', 'python card.py do --help'):
        tool(root, e, command=cmd)
    assert rec(root)['calls_since_card_write'] == 4


def test_reminder_count_reads_setting(root):
    card = make_card(root)
    d = root / '10_rulebook' / '50_settings' / 'common'
    d.mkdir(parents=True)
    (d / 'session.json').write_text(json.dumps({'entries': [{'id': 'common.session.state_reminder_calls', 'value': 3}]}), encoding='utf-8')
    e = env(root, card)
    outs = [batch(root, e, PS)[1] for _ in range(3)]
    assert outs[:2] == ['', ''] and '3 批' in outs[2]


def test_subagent_calls_stamp_but_do_not_count_or_remind(root):
    card = make_card(root)
    e = env(root, card)
    for _ in range(12):
        code, out = run_script('activity_log', {'hook_event_name': 'PostToolUse', 'tool_name': 'Read', 'tool_input': {},
                                                'agent_id': 'a1'}, e)
        assert (code, out) == (0, '')
    r = rec(root)
    assert r['tool_calls'] == 12 and 'calls_since_card_write' not in r


def test_large_output_reminds_once_per_call(root):
    e = env(root)
    big = {'hook_event_name': 'PostToolUse', 'session_id': 'sid-1', 'tool_name': 'Read', 'tool_input': {},
           'tool_response': {'content': 'x' * 30000}, 'cwd': str(root)}
    o = json.loads(run_script('activity_log', big, e)[1])['hookSpecificOutput']
    assert '工具輸出約' in o['additionalContext'] and '25000' in o['additionalContext']
    small = dict(big, tool_response='y' * 25000)
    assert run_script('activity_log', small, e) == (0, '')


def test_large_output_ignored_for_failure_and_subagent(root):
    e = env(root)
    base = {'session_id': 'sid-1', 'tool_name': 'Read', 'tool_input': {}, 'tool_response': 'x' * 30000}
    assert run_script('activity_log', dict(base, hook_event_name='PostToolUseFailure'), e) == (0, '')
    assert run_script('activity_log', dict(base, hook_event_name='PostToolUse', agent_id='a1'), e) == (0, '')


def test_handoff_reminder_once(root):
    pp = common.paths(root)
    common.write_json(common.status_file(pp, S), {'context_tokens': 205000})
    e = env(root, role='lead')   # workers do not hand off
    first = tool(root, e)[1]
    assert '交棒門檻' in json.loads(first)['hookSpecificOutput']['additionalContext']
    assert tool(root, e)[1] == ''


def test_permission_denied_logged(root):
    code, out = run_script('activity_log', {'hook_event_name': 'PermissionDenied', 'tool_name': 'Bash',
                                            'tool_input': {'command': 'rm -rf /tmp/build'},
                                            'reason': '[Irreversible Local Destruction]'}, env(root))
    assert (code, out) == (0, '')
    cols = common.paths(root).blocked.read_text(encoding='utf-8').strip().split('\t')
    assert cols[1] == S and cols[2] == 'permission_denied' and cols[3] == 'Bash'
    assert 'Irreversible' in cols[4] and 'rm -rf' in cols[5]
    assert rec(root)['blocked_count'] == 1


def test_stop_saves_last_reply(root):
    run_script('activity_log', {'hook_event_name': 'Stop', 'session_id': 'sid-1',
                                'last_assistant_message': '03:20 交棒｜W09：完成\n完成：hook'}, env(root))
    text = (common.paths(root).raw / (S + '.last.md')).read_text(encoding='utf-8')
    assert text.startswith('---\ntype: Session Last Reply') and 'session_id: sid-1' in text and text.endswith('03:20 交棒｜W09：完成\n完成：hook\n')
    assert rec(root)['last_reply_at'] == NOW


def test_stop_failure_recorded(root):
    run_script('activity_log', {'hook_event_name': 'StopFailure', 'error': 'rate_limit'}, env(root))
    assert rec(root)['last_error'] == 'rate_limit'


def test_send_message_stamps_last_send(root):
    tool(root, env(root), name='SendMessage', event='PostToolUseFailure', to='lead', message='x')
    assert 'last_send_at' not in rec(root)                                   # a failed send does not count
    tool(root, env(root), name='SendMessage', to='lead', message='x')
    assert rec(root)['last_send_at'] == NOW


def test_bad_input_is_silent(root):
    assert run_script('activity_log', b'xx', env(root)) == (0, '')


def _deadline_setting(root):
    d = root / '10_rulebook' / '50_settings' / 'common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'session.json').write_text(json.dumps({'entries': [
        {'id': 'common.session.handoff_point', 'value': {'lead': 250000, 'sub_lead': 250000}},
        {'id': 'common.session.handoff_deadline', 'value': {'lead': 340000, 'sub_lead': 340000}}]}), encoding='utf-8')


def test_deadline_reminder_once_for_lead(root):
    _deadline_setting(root)
    pp = common.paths(root)
    e = env(root, role='lead')
    common.write_json(common.status_file(pp, S), {'context_tokens': 260000})
    assert '交棒門檻' in tool(root, e)[1]
    common.write_json(common.status_file(pp, S), {'context_tokens': 341000})
    text = json.loads(tool(root, e)[1])['hookSpecificOutput']['additionalContext']
    assert '交棒期限（340000）' in text and '交棒門檻' not in text
    assert tool(root, e)[1] == ''


def test_no_deadline_reminder_for_worker(root):
    _deadline_setting(root)
    pp = common.paths(root)
    common.write_json(common.status_file(pp, S), {'context_tokens': 400000})
    e = env(root)
    assert tool(root, e)[1] == ''   # worker gets neither the threshold nor the deadline reminder (ct-06)
    assert tool(root, e)[1] == ''

# 現在 line goes stale during long tool runs without UserPromptSubmit.
def test_batch_refreshes_now_after_5_minutes_since_prompt(root):
    pp = common.paths(root)
    common.write_json(common.session_file(pp, S), {'last_prompt_at': '2026-11-22T03:14:00'})
    o = json.loads(batch(root, env(root), PS)[1])['hookSpecificOutput']
    assert o['hookEventName'] == 'PostToolBatch' and '現在 2026-11-22（日）03:20' in o['additionalContext']
    assert rec(root)['last_now_at'] == NOW


def test_batch_no_now_within_5_minutes_or_without_base(root):
    pp = common.paths(root)
    assert batch(root, env(root), PS) == (0, '')                     # no prompt seen yet: silent
    common.write_json(common.session_file(pp, S), {'last_prompt_at': '2026-11-22T03:16:00'})
    assert batch(root, env(root), PS) == (0, '')
    common.write_json(common.session_file(pp, S), {'last_prompt_at': '2026-11-22T03:00:00', 'last_now_at': '2026-11-22T03:17:00'})
    assert batch(root, env(root), PS) == (0, '')                     # refreshed 3 minutes ago


def test_batch_now_and_card_reminder_share_one_emit(root):
    pp = common.paths(root)
    card = make_card(root)
    common.write_json(common.session_file(pp, S), {'last_prompt_at': '2026-11-22T03:00:00', 'batches_since_card_write': 9})
    out = batch(root, env(root, card), PS)[1]
    assert out.count('hookSpecificOutput') == 1
    ctx = json.loads(out)['hookSpecificOutput']['additionalContext']
    assert ctx.startswith('現在 2026-11-22') and '10 批' in ctx
