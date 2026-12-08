# stop_gate.py: one test per rule (1-10), plus loop protection, template hints and the Stop hook protocol.
import json
import os
from datetime import datetime, timedelta

import common
from conftest import load, make_card, run_script

m = load('stop_gate')
NOW = datetime(2026, 11, 22, 3, 0, 0)
S = 'worker-L0001'


def pp_of(root):
    return common.paths(root)


def old(path, minutes=60):
    t = NOW.timestamp() - minutes * 60      # mtime relative to the fake clock, not the wall clock
    os.utime(path, (t, t))


def quota(root, five=10.0, seven=10.0, reset_in_min=120):
    q = {'captured_epoch': NOW.timestamp(),
         'five_hour': {'used_percentage': five, 'resets_at': (NOW + timedelta(minutes=reset_in_min)).timestamp()},
         'seven_day': {'used_percentage': seven, 'resets_at': (NOW + timedelta(days=3)).timestamp()}}
    common.write_json(pp_of(root).quota, q)


def sess(root, **kw):
    common.write_json(common.session_file(pp_of(root), S), dict(session=S, **kw))


def run(root, payload=None, role='worker'):
    return m.decide(pp_of(root), payload or {}, S, role, NOW)


def test_rule0_reviewer_wrote_but_sent_nothing_blocks_once(root):
    make_card(root, owner='builder-L0001')                    # reviewer is not the owner: rule 1 alone would let go
    sess(root, last_card_write_at='2026-11-22T02:34:57')
    block, rule, reason, upd = run(root, role='reviewer')
    assert (block, rule) == (True, '0') and 'SendMessage' in reason
    assert upd['report_block_key'] == '2026-11-22T02:34:57'
    sess(root, last_card_write_at='2026-11-22T02:34:57', report_block_key='2026-11-22T02:34:57')
    assert run(root, role='reviewer')[:2] == (False, '1')     # same write time: no second block


def test_rule0_sent_after_write_or_other_roles_pass(root):
    make_card(root, owner='builder-L0001')
    sess(root, last_card_write_at='2026-11-22T02:34:57', last_send_at='2026-11-22T02:35:01')
    assert run(root, role='reviewer')[:2] == (False, '1')
    sess(root, last_card_write_at='2026-11-22T02:40:00', last_send_at='2026-11-22T02:35:01')
    assert run(root, role='worker')[:2] == (True, '0')        # wrote again after the send
    sess(root, last_card_write_at='2026-11-22T02:40:00')
    assert run(root, role='lead')[:2] == (False, '1')
    sess(root)
    assert run(root, role='worker')[:2] == (False, '1')       # never wrote a card


def test_rule0_report_waits_while_background_task_runs(root):
    make_card(root)                                           # owner is this session, doing, Next not empty
    sess(root, last_card_write_at='2026-11-22T02:40:00')
    bg = {'background_tasks': [{'id': 't', 'type': 'subagent', 'status': 'running'}]}
    block, rule, _, upd = run(root, bg)
    assert (block, rule) == (False, '5') and 'report_block_key' not in upd   # no report demand mid-work (K15)
    assert run(root, {'session_crons': [{'id': 'c'}]})[:2] == (False, '5')
    assert run(root)[:2] == (True, '0')                       # work done: the report is still asked for once


def test_exception_allows_and_logs_hook_error(root, monkeypatch):
    monkeypatch.setenv('AI_ROOT', str(root))
    monkeypatch.setenv('AI_SESSION', S)

    def boom():
        raise KeyError('state')
    monkeypatch.setattr(m, 'main', boom)
    assert m.run() == 0                                       # still lets go: a broken gate must not trap the session
    lines = pp_of(root).blocked.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 1
    cols = lines[0].split('\t')
    assert cols[1] == S and cols[2] == 'hook-error' and cols[3] == 'Stop' and 'KeyError' in cols[5]


def test_rule0_reviewer_without_review_file_blocks_once(root, monkeypatch):
    c = make_card(root, owner='builder-L0001')
    monkeypatch.setenv('AI_CARD', str(c))
    sess(root)                                                # never wrote anything: HEAD let this go by rule 1
    block, rule, reason, upd = run(root, role='reviewer')
    assert (block, rule) == (True, '0') and 'reviews/L0001.md' in reason and '寫進卡的 Result' not in reason
    assert upd['review_block_key'] == 'L0001'
    sess(root, review_block_key='L0001')
    assert run(root, role='reviewer')[:2] == (False, '1')     # asked once already: no trap


def test_rule0_reviewer_with_review_file_passes_and_never_asks_for_result(root, monkeypatch):
    c = make_card(root, owner='builder-L0001')
    monkeypatch.setenv('AI_CARD', str(c))
    rv = root / '20_shared/20_work/cards/reviews/L0001.md'
    rv.parent.mkdir(parents=True)
    rv.write_text('# review\n', encoding='utf-8')
    sess(root, last_card_write_at='2026-11-22T02:34:57', last_send_at='2026-11-22T02:35:01')
    assert run(root, role='reviewer')[:2] == (False, '1')
    sess(root, last_card_write_at='2026-11-22T02:34:57')       # wrote the review file, sent nothing
    block, rule, reason, _ = run(root, role='reviewer')
    assert (block, rule) == (True, '0') and 'SendMessage' in reason and '寫進卡的 Result' not in reason


def test_rule0_reviewer_review_file_gets_header(root, monkeypatch):
    # L####: header comes from card.py review-header at Stop, not from the reviewer
    import shutil
    from pathlib import Path
    real_card = next(d / '20_shared/30_tools/cli/card' for d in Path(__file__).resolve().parents
                     if (d / '20_shared/30_tools/cli/card/card_do.py').is_file())  # AI_ROOT points at the tmp root
    tool = root / '20_shared/30_tools/cli/card'
    tool.mkdir(parents=True)
    for f in real_card.glob('card*.py'):                      # card.py loads sibling card_*.py at parse time
        shutil.copy(f, tool / f.name)
    c = make_card(root, owner='builder-L0001')
    monkeypatch.setenv('AI_CARD', str(c))
    rv = root / '20_shared/20_work/cards/reviews/L0001.md'
    rv.parent.mkdir(parents=True)
    rv.write_text('02:18 卡 L0001 審查：過\n', encoding='utf-8')
    sess(root)
    assert run(root, role='reviewer')[:2] == (False, '1')
    t = rv.read_text(encoding='utf-8')
    assert t.startswith('---\ntype: Review\ntitle: 卡 L0001 審查結果\nstatus: active\ncard: L0001\nreviewer: %s\n' % S)
    assert t.endswith('---\n02:18 卡 L0001 審查：過\n')
    before = rv.read_bytes()
    run(root, role='reviewer')
    assert rv.read_bytes() == before                           # header present: file untouched
    run(root, role='worker')
    assert rv.read_bytes() == before


def test_rule0_review_header_skipped_without_tool(root, monkeypatch):
    c = make_card(root, owner='builder-L0001')
    monkeypatch.setenv('AI_CARD', str(c))
    rv = root / '20_shared/20_work/cards/reviews/L0001.md'
    rv.parent.mkdir(parents=True)
    rv.write_text('x\n', encoding='utf-8')
    sess(root)
    assert run(root, role='reviewer')[:2] == (False, '1')     # no card.py in this root: gate still decides
    assert rv.read_text(encoding='utf-8') == 'x\n'


def test_rule1_owner_is_other_session(root):
    make_card(root, owner='worker-other')
    block, rule, *_ = run(root)
    assert (block, rule) == (False, '1')


def test_rule1_no_card_at_all(root):
    assert run(root)[:2] == (False, '1')


def test_rule2_pause_flag(root):
    make_card(root)
    pp_of(root).pause.write_text('x', encoding='utf-8')
    assert run(root)[:2] == (False, '2')


def test_rule3_drive_wait(root):
    make_card(root, drive='wait')
    assert run(root)[:2] == (False, '3')


def test_rule4_quota_at_limit_state_fresh_allows(root):
    old(make_card(root), minutes=1)       # written a minute ago: State is current
    quota(root, five=99.0)
    assert run(root)[:2] == (False, '4')


def test_rule4_quota_at_limit_state_stale_blocks_once(root):
    card = make_card(root)
    old(card)
    quota(root, five=99.5)
    block, rule, reason, upd = run(root)
    assert block and rule == '4s' and 'State' in reason   # W1056: numbered apart from 7 (rs-06)
    sess(root, **upd)
    assert run(root)[:2] == (False, '4')     # asked once already: do not spin at the limit


def test_rule5_waiting_with_deadline_allows(root):
    make_card(root, waiting='等 worker 回報｜until: 2026-11-22T04:00')
    assert run(root)[:2] == (False, '5')


def test_rule5_waiting_expired_falls_through_to_9(root):
    make_card(root, waiting='等 worker 回報｜until: 2026-11-22T02:00')
    block, rule, reason, _ = run(root)
    assert block and rule == '9' and '過期' in reason


def test_rule5_waiting_expired_hints_blocked_command(root):
    # S-25: expired until prints the turn-blocked command, the card file is left as is
    card = make_card(root, waiting='等 worker 回報｜until: 2026-11-22T02:00')
    before = card.read_bytes()
    block, rule, reason, _ = run(root)
    assert block and 'WARN' in reason and '--status blocked --apply' in reason
    assert '20_shared/30_tools/cli/card/card.py set ' in reason
    assert card.read_bytes() == before


def test_rule5_waiting_without_deadline_does_not_count(root):
    make_card(root, waiting='等 worker 回報')
    block, rule, reason, _ = run(root)
    assert block and rule == '9' and 'until' in reason


def test_rule5_waiting_on_dead_session_does_not_count(root):
    make_card(root, waiting='等 worker-L0002 交件｜until: 2026-11-22T04:00')
    pp = pp_of(root)
    common.write_json(common.session_file(pp, 'worker-L0002'), {'last_tool_epoch': (NOW - timedelta(hours=3)).timestamp()})
    assert run(root)[:2] == (True, '9')
    common.write_json(common.session_file(pp, 'worker-L0002'), {'last_tool_epoch': (NOW - timedelta(minutes=5)).timestamp()})
    assert run(root)[:2] == (False, '5')


def test_rule5_background_subagent_counts_as_waiting(root):
    make_card(root)
    assert run(root, {'background_tasks': [{'id': 't', 'type': 'subagent', 'status': 'running'}]})[:2] == (False, '5')
    assert run(root, {'background_tasks': [{'id': 't', 'type': 'shell', 'status': 'running'}]})[:2] == (True, '9')


def test_rule6_handoff_threshold_blocks_once(root):
    make_card(root)
    pp = pp_of(root)
    common.write_json(common.status_file(pp, S), {'context_tokens': 400000})
    assert run(root)[:2] == (True, '9')      # workers do not hand off, no rule 6 (ct-07)
    block, rule, reason, upd = run(root, role='lead')
    assert block and rule == '6' and '交棒' in reason
    sess(root, **upd)
    assert run(root, role='lead')[:2] == (True, '9')      # second time the ordinary rule applies


def test_rule6_lead_threshold_names_launcher(root):
    # below the lead threshold no handoff block; value kept under every planned lead threshold
    make_card(root)
    pp = pp_of(root)
    common.write_json(common.status_file(pp, S), {'context_tokens': 150000})
    assert run(root, role='lead')[1] == '9'
    common.write_json(common.status_file(pp, S), {'context_tokens': 400000})
    block, rule, reason, _ = run(root, role='lead')
    assert block and rule == '6' and 'handoff.py' in reason and '--to' in reason


def test_rule7_quota_90_state_stale_blocks_once_per_period(root):
    card = make_card(root)
    old(card)
    quota(root, five=91.0)
    block, rule, reason, upd = run(root)
    assert block and rule == '7'
    sess(root, **upd)
    assert run(root)[1] == '9'
    quota(root, five=92.0, reset_in_min=400)   # a new period: may ask again
    assert run(root)[1] == '7'


def test_rule7_not_triggered_when_state_fresh(root):
    old(make_card(root), minutes=1)
    quota(root, five=91.0)
    assert run(root)[1] == '9'


def test_rule8_next_only_blocked_items(root):
    make_card(root, next='push 遭擋，待使用者決定')
    block, rule, reason, upd = run(root)
    assert block and rule == '8' and 'blocked' in reason
    sess(root, **upd)
    assert run(root)[:2] == (False, '8')     # asked once, then let go: no idling


def test_rule9_doing_auto_next_blocks(root):
    make_card(root, next='跑測試')
    block, rule, reason, _ = run(root)
    assert block and rule == '9' and '跑測試' in reason


def test_rule9_loop_cap_releases_and_logs(root):
    make_card(root)
    sess(root, stop_blocks=5)
    block, rule, reason, upd = run(root)
    assert (block, rule) == (False, '9') and upd['stop_blocks'] == 0
    assert 'stop_gate' in pp_of(root).blocked.read_text(encoding='utf-8')


def test_rule9b_cancelled_running_card_wakes_blocked_lead_once(root):
    # W1016: cancel is closed like done; a blocked lead whose Running card was cancelled is judged again, once
    lead = 'lead1'
    make_card(root, name='L0001_lead.md', kind='lead', status='blocked', owner=lead, next='整理報告',
              running='L0002 worker-L0002 01:00')
    make_card(root, name='L0002_task.md', status='cancel', owner='worker-L0002')
    pp = pp_of(root)
    common.write_json(common.session_file(pp, lead), dict(session=lead))
    block, rule, reason, upd = m.decide(pp, {}, lead, 'lead', NOW)
    assert (block, rule) == (True, '9b') and 'L0002 已交件或取消' in reason and '整理報告' in reason
    common.write_json(common.session_file(pp, lead), dict(session=lead, **upd))
    assert m.decide(pp, {}, lead, 'lead', NOW)[1] != '9b'


def test_rule10_status_not_doing(root):
    make_card(root, status='review')
    assert run(root)[:2] == (False, '10')


def test_rule10_next_empty_or_template_hint(root):
    make_card(root, next='')
    assert run(root)[:2] == (False, '10')
    make_card(root, next='（下一步）')
    assert run(root)[:2] == (False, '10')


def test_card_found_by_owner_when_env_card_missing(root, monkeypatch):
    make_card(root, name='L0009_other.md', owner=S, next='接著做')
    monkeypatch.setenv('AI_CARD', str(root / 'nope.md'))
    assert run(root)[:2] == (True, '9')


def test_protocol_block_json_and_counter(root):
    make_card(root)
    env = {'AI_ROOT': str(root), 'AI_SESSION': S, 'AI_ROLE': 'worker'}
    code, out = run_script('stop_gate', {'hook_event_name': 'Stop', 'session_id': 'abc', 'stop_hook_active': False}, env)
    data = json.loads(out)
    assert code == 0 and data['decision'] == 'block' and data['reason']
    rec = common.read_json(common.session_file(pp_of(root), S))
    assert rec['stop_blocks'] == 1 and rec['last_block_rule'] == '9'
    assert (pp_of(root).usage / 'stop_gate.log').exists()


def test_protocol_allow_prints_nothing_and_bad_input_is_silent(root):
    make_card(root, drive='wait')
    env = {'AI_ROOT': str(root), 'AI_SESSION': S}
    assert run_script('stop_gate', {'hook_event_name': 'Stop'}, env) == (0, '')
    assert run_script('stop_gate', b'not json', env) == (0, '')


def test_subagent_stop_is_ignored(root):
    make_card(root)
    env = {'AI_ROOT': str(root), 'AI_SESSION': S}
    assert run_script('stop_gate', {'hook_event_name': 'Stop', 'agent_id': 'a1'}, env) == (0, '')
