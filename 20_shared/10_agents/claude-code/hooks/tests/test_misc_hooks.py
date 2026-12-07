# subagent_context.py, usage_statusline.py, root_guard.py and the shared helpers in common.py.
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import common
from conftest import HOOKS, call_main, load, make_card, run_script

REAL_ROOT = Path(HOOKS).resolve().parents[3]
NOW = datetime(2026, 11, 22, 3, 0, 0)


# ----- subagent_context -----

def test_subagent_gets_baseline_file(root):
    pp = common.paths(root)
    pp.bundles.mkdir(parents=True)
    (pp.bundles / 'baseline.md').write_text('# 開場包｜baseline\n\nCharter…', encoding='utf-8')
    code, out = run_script('subagent_context', {'hook_event_name': 'SubagentStart', 'agent_id': 'a', 'agent_type': 'Explore'},
                           {'AI_ROOT': str(root)})
    o = json.loads(out)['hookSpecificOutput']
    assert code == 0 and o['hookEventName'] == 'SubagentStart' and o['additionalContext'].startswith('# 開場包｜baseline')


def test_subagent_context_is_capped(root):
    pp = common.paths(root)
    pp.bundles.mkdir(parents=True)
    (pp.bundles / 'baseline.md').write_text('字' * 20000, encoding='utf-8')
    out = run_script('subagent_context', {'hook_event_name': 'SubagentStart'}, {'AI_ROOT': str(root)})[1]
    assert len(json.loads(out)['hookSpecificOutput']['additionalContext']) < 10000


def test_subagent_builds_bundle_when_file_missing(root):
    shutil.copytree(REAL_ROOT / '20_shared' / '30_tools' / 'cli' / 'bundle', root / '20_shared' / '30_tools' / 'cli' / 'bundle',
                    ignore=shutil.ignore_patterns('__pycache__', 'tests'))
    for f in ('bundles.json', 'charter.md'):
        shutil.copy(REAL_ROOT / '10_rulebook' / f, root / '10_rulebook' / f)
    out = run_script('subagent_context', {'hook_event_name': 'SubagentStart'}, {'AI_ROOT': str(root)})[1]
    assert 'Verify' in json.loads(out)['hookSpecificOutput']['additionalContext']
    assert (common.paths(root).bundles / 'baseline.md').exists()


def test_subagent_silent_when_nothing_available(root):
    assert run_script('subagent_context', {'hook_event_name': 'SubagentStart'}, {'AI_ROOT': str(root)}) == (0, '')


# ----- usage_statusline -----

def sl_payload(five=23.5, seven=41.2, reset5=None, tokens=68000):
    r5 = (reset5 or NOW + timedelta(hours=2)).timestamp()
    return {'session_id': 'abc-123', 'session_name': 'ignored-when-env-set',
            'model': {'id': 'model-x', 'display_name': 'Model X'},
            'context_window': {'used_percentage': 34.4, 'total_input_tokens': tokens, 'context_window_size': 1000000},
            'rate_limits': {'five_hour': {'used_percentage': five, 'resets_at': r5},
                            'seven_day': {'used_percentage': seven, 'resets_at': (NOW + timedelta(days=3)).timestamp()}}}


def sl_env(root, session='lead-1'):
    return {'AI_ROOT': str(root), 'AI_SESSION': session, 'AI_NOW': NOW.isoformat()}


def test_statusline_prints_line_and_writes_files(root):
    code, out = run_script('usage_statusline', sl_payload(), sl_env(root))
    assert code == 0 and out.strip() == 'Model X | ctx 壓縮窗 34% 68k | 5h 24% @05:00 | 7d 41% @11-25 03:00'
    pp = common.paths(root)
    q = common.read_json(pp.quota)
    assert q['session'] == 'lead-1' and q['five_hour']['used_percentage'] == 23.5
    assert q['five_hour']['resets_at_local'] == '2026-11-22T05:00:00' and q['captured_at'] == NOW.isoformat()
    st = common.read_json(common.status_file(pp, 'lead-1'))
    assert st['context_tokens'] == 68000 and st['session_id'] == 'abc-123'
    assert not list(pp.usage.glob('*.tmp'))


def test_statusline_idle_session_cannot_lower_the_reading(root):
    run_script('usage_statusline', sl_payload(five=60.0), sl_env(root, 'worker-a'))
    run_script('usage_statusline', sl_payload(five=40.0), sl_env(root, 'lead-idle'))
    assert common.read_json(common.paths(root).quota)['five_hour']['used_percentage'] == 60.0


def test_statusline_new_window_replaces_old(root):
    run_script('usage_statusline', sl_payload(five=95.0), sl_env(root))
    run_script('usage_statusline', sl_payload(five=3.0, reset5=NOW + timedelta(hours=7)), sl_env(root))
    assert common.read_json(common.paths(root).quota)['five_hour']['used_percentage'] == 3.0


def test_statusline_without_rate_limits_keeps_file_and_still_prints(root):
    run_script('usage_statusline', sl_payload(), sl_env(root))
    p = sl_payload()
    del p['rate_limits']
    code, out = run_script('usage_statusline', p, sl_env(root))
    assert code == 0 and '5h 24%' in out
    code, out = run_script('usage_statusline', b'garbage', sl_env(root))
    assert code == 0 and out.strip()


def test_statusline_keeps_reset_window_so_readers_can_infer_zero(root):
    run_script('usage_statusline', sl_payload(five=95.0, reset5=NOW - timedelta(minutes=10)), sl_env(root))
    p = sl_payload()
    del p['rate_limits']['five_hour']
    code, out = run_script('usage_statusline', p, sl_env(root))
    q = common.read_json(common.paths(root).quota)
    assert q['five_hour']['resets_at'] == (NOW - timedelta(minutes=10)).timestamp()
    assert common.quota_window_state(q, 'five_hour', NOW)[:2] == ('reset', 0.0)
    assert '5h 0%(推得)' in out


def test_statusline_missing_window_carries_previous_as_stale(root):
    run_script('usage_statusline', sl_payload(), sl_env(root))
    p = sl_payload()
    del p['rate_limits']['seven_day']
    run_script('usage_statusline', p, sl_env(root))
    q = common.read_json(common.paths(root).quota)
    assert q['seven_day']['used_percentage'] == 41.2 and q['seven_day']['stale'] is True


def test_statusline_records_keys_and_extra_windows(root):
    # no per-model weekly field is documented; keep any extra window a later version sends
    p = sl_payload()
    wk = (NOW + timedelta(days=3)).timestamp()
    p['rate_limits']['seven_day_frontier'] = {'used_percentage': 76, 'resets_at': wk}
    p['rate_limits']['spend_limit'] = {'used_usd': 1.5}
    run_script('usage_statusline', p, sl_env(root))
    q = common.read_json(common.paths(root).quota)
    assert q['rate_limit_keys'] == ['five_hour', 'seven_day', 'seven_day_frontier', 'spend_limit']
    assert list(q['extra_windows']) == ['seven_day_frontier'] and q['extra_windows']['seven_day_frontier']['used_percentage'] == 76.0
    p2 = sl_payload()
    p2['rate_limits']['seven_day_frontier'] = {'used_percentage': 70, 'resets_at': wk}
    run_script('usage_statusline', p2, sl_env(root, 'lead-idle'))
    assert common.read_json(common.paths(root).quota)['extra_windows']['seven_day_frontier']['used_percentage'] == 76.0
    run_script('usage_statusline', sl_payload(), sl_env(root))
    q = common.read_json(common.paths(root).quota)
    assert q['extra_windows']['seven_day_frontier']['stale'] is True and q['rate_limit_keys'] == ['five_hour', 'seven_day']


def test_statusline_without_extra_windows_writes_no_extra_field(root):
    run_script('usage_statusline', sl_payload(), sl_env(root))
    assert 'extra_windows' not in common.read_json(common.paths(root).quota)


# ----- root_guard -----

rg = load('root_guard')


def rg_decide(root, tool_name, **ti):
    out = call_main(rg.main, {'hook_event_name': 'PreToolUse', 'tool_name': tool_name, 'tool_input': ti, 'cwd': str(root)})
    return json.loads(out)['hookSpecificOutput']['permissionDecision'] if out else None


@pytest.mark.parametrize('rel,want', [
    ('newfile.txt', 'deny'), ('junk/a.md', 'deny'), ('AGENTS.md', 'deny'), ('README.md', None),
    ('10_rulebook/x.md', None), ('20_shared/a/b.txt', None), ('.pre-commit-config.yaml', None),
])
def test_root_guard_write(root, rel, want):
    assert rg_decide(root, 'Write', file_path=str(root / rel)) == want


@pytest.mark.parametrize('cmd,want', [
    ('Move-Item 10_rulebook 99_rules', 'deny'), ('mkdir 40_new', 'deny'), ('mkdir 20_shared\\x', None),
    ('Move-Item 20_shared\\a.txt 20_shared\\b.txt', None), ('git status', None),
])
def test_root_guard_shell(root, cmd, want):
    assert rg_decide(root, 'PowerShell', command=cmd) == want


def rg_at(root, tool_name, cmd, cwd):
    p = {'hook_event_name': 'PreToolUse', 'tool_name': tool_name, 'tool_input': {'command': cmd}, 'cwd': str(cwd)}
    out = call_main(rg.main, p)
    return json.loads(out)['hookSpecificOutput']['permissionDecision'] if out else None


# root_guard: write, copy and redirect verbs; variables and wildcards on removals; Bash, case and '..' counter-examples.
@pytest.mark.parametrize('tool_name,cmd,want', [
    ('PowerShell', 'Copy-Item 20_shared\\a.txt 40_new.txt', 'deny'),
    ('PowerShell', 'COPY-ITEM 20_shared\\a.txt -Destination NEW.md', 'deny'),
    ('PowerShell', 'Set-Content junk.txt hi', 'deny'),
    ('PowerShell', '"x" | Out-File -FilePath junk.txt', 'deny'),
    ('PowerShell', 'echo hi > junk.txt', 'deny'),
    ('PowerShell', 'echo hi >> AGENTS.md', 'deny'),
    ('PowerShell', 'Move-Item $src 20_shared', 'deny'),
    ('PowerShell', 'Remove-SafeItem 9*', 'deny'),
    ('PowerShell', 'Set-Content 20_shared\\a.txt hi -Encoding utf8', None),
    ('PowerShell', 'Set-Content -Path 20_shared\\a.txt -Value hi', None),
    ('PowerShell', 'echo hi > 20_shared\\a.txt', None),
    ('PowerShell', 'git status 2>$null', None),
    ('PowerShell', 'Get-Date > nul', None),
    ('PowerShell', 'echo "a > b"', None),
    ('PowerShell', 'Copy-Item 10_rulebook 20_shared\\backup -Recurse', None),
    ('PowerShell', 'Remove-SafeItem 20_shared\\x\\*.tmp', None),
    ('Bash', 'touch newfile.txt', 'deny'),
    ('Bash', 'cp 20_shared/a.txt junk.md', 'deny'),
    ('Bash', 'echo hi > junk.txt', 'deny'),
    ('Bash', 'Mkdir 40_new', 'deny'),
    ('Bash', 'rm $f', 'deny'),
    ('Bash', 'unlink 3*', 'deny'),
    ('Bash', 'mv ~/x.txt 20_shared/x.txt', None),
    ('Bash', 'cp 20_shared/a.txt 20_shared/b.txt', None),
    ('Bash', 'git log 2>&1 | head', None),
    ('Bash', 'rm 20_shared/*.tmp', None),
    ('Bash', 'touch 20_shared/new.txt', None),
])
def test_root_guard_g06(root, tool_name, cmd, want):
    assert rg_at(root, tool_name, cmd, root) == want, cmd


@pytest.mark.parametrize('tool_name,cmd,want', [
    ('PowerShell', 'mkdir ..\\40_new', 'deny'),
    ('Bash', 'touch ../junk.txt', 'deny'),
    ('Bash', 'mv ../10_rulebook ../99_rules', 'deny'),
    ('Bash', 'rm ../*', 'deny'),
    ('PowerShell', 'mkdir ..\\20_shared\\x', None),
    ('Bash', 'touch ../20_shared/x.txt', None),
])
def test_root_guard_dotdot(root, tool_name, cmd, want):
    assert rg_at(root, tool_name, cmd, root / '30_workspace') == want, cmd


# ----- common -----

def test_find_root_walks_up_without_env(root, monkeypatch):
    monkeypatch.delenv('AI_ROOT')
    deep = root / '20_shared' / '10_agents' / 'claude-code'
    assert common.find_root(deep) == root.resolve()
    assert common.find_root(root.parent) != root.resolve()


def test_card_parsing(root):
    path = make_card(root, next='做 B\n  - 做 C\n  - 做 D', waiting='（等什麼｜等到幾點 `until: 2026-11-22T03:00`）', open='無')
    c = common.read_card(path)
    assert c['meta']['status'] == 'doing' and c['meta']['rules'] == ['engineering/code'] and c['meta']['previous'] == ''
    assert common.next_items(c) == ['做 B', '做 C', '做 D']
    assert c['state']['waiting'] == '' and c['state']['open'] == ''


def test_waiting_until_and_estimate():
    ref = datetime(2026, 11, 22, 1, 0)
    assert common.waiting_until('等 X｜until: 2026-11-22T03:00', ref) == datetime(2026, 11, 22, 3, 0)
    assert common.waiting_until('until: 03:30', ref) == datetime(2026, 11, 22, 3, 30)
    assert common.waiting_until('等一下', ref) is None
    assert common.estimate_minutes('跑全量測試，預估 90 分') == 90
    assert common.estimate_minutes('estimate: 2h') == 120
    assert common.estimate_minutes('沒有') == 0


def test_set_front_field_and_append_log(root):
    path = make_card(root, owner='')
    text = path.read_text(encoding='utf-8')
    text = common.set_front_field(text, 'owner', 'worker-L0001-2')
    text = common.set_front_field(text, 'previous', 'worker-L0001')
    text = common.append_log(text, '2026-11-22 03:00 啟動器：owner 設為 worker-L0001-2')
    path.write_text(text, encoding='utf-8')
    c = common.read_card(path)
    assert c['meta']['owner'] == 'worker-L0001-2' and c['meta']['previous'] == 'worker-L0001'
    log = c['sections']['log'].splitlines()
    assert log[0].endswith('created') and log[1].endswith('owner 設為 worker-L0001-2')
    assert '## Result' in text


def test_lead_card_naming(root):
    make_card(root, name='L0005_lead-travel.md', kind='lead', owner='lead-travel')
    assert common.lead_card(common.paths(root)).name == 'L0005_lead-travel.md'
    make_card(root, name='L0001_lead.md', kind='lead', owner='lead-1')
    assert common.lead_card(common.paths(root)).name == 'L0001_lead.md'
    assert common.resolve_card(common.paths(root), 'L0005').name == 'L0005_lead-travel.md'


def test_all_cards_includes_project_cards(root):
    make_card(root)
    proj = root / '30_workspace' / '30_projects' / 'demo'
    proj.mkdir(parents=True)
    (proj / 'card.md').write_text('---\ntype: Card\nstatus: doing\n---\n', encoding='utf-8')
    (proj / 'node_modules' / 'x').mkdir(parents=True)
    (proj / 'node_modules' / 'x' / 'card.md').write_text('x', encoding='utf-8')
    names = [str(p.relative_to(root)).replace('\\', '/') for p in common.all_cards(common.paths(root))]
    assert '20_shared/20_work/cards/L0001_task.md' in names and '30_workspace/30_projects/demo/card.md' in names
    assert not any('node_modules' in n for n in names)


def test_quota_window_and_settings(root):
    pp = common.paths(root)
    q = {'five_hour': {'used_percentage': 88, 'resets_at': (NOW + timedelta(hours=1)).timestamp()},
         'seven_day': {'used_percentage': 50, 'resets_at': (NOW - timedelta(hours=1)).timestamp()}}
    assert common.quota_window(q, 'five_hour', NOW)[0] == 88.0
    assert common.quota_window(q, 'seven_day', NOW) == (None, None)
    assert common.get_setting(pp, 'x.y', 7) == 7
    d = pp.settings / 'agents' / 'claude-code'
    d.mkdir(parents=True)
    (d / 'limits.json').write_text(json.dumps({'entries': [{'id': 'claude-code.limits.handoff_tokens', 'value': {'lead': 350000, 'sub_lead': 350000}}]}), encoding='utf-8')
    assert common.handoff_tokens(pp, 'lead') == 350000 and common.handoff_tokens(pp, 'assistant') == 200000


def test_handoff_tokens_role_default_without_settings(root):
    # 讀不到設定時用 common.py 的固定值：lead、sub-lead 170000，其餘 200000
    pp = common.paths(root)
    assert common.get_setting(pp, 'common.session.handoff_point') is None
    assert common.get_setting(pp, 'claude-code.limits.handoff_tokens') is None
    assert common.handoff_tokens(pp, 'lead') == 170000
    assert common.handoff_tokens(pp, 'sub-lead') == 170000
    assert common.handoff_tokens(pp, 'assistant') == 200000


def test_handoff_tokens_none_for_worker_reviewer(root):
    # worker、reviewer 不交棒（ct-06、ct-07）：設定有值也回 None
    pp = common.paths(root)
    assert common.handoff_tokens(pp, 'worker') is None and common.handoff_tokens(pp, 'reviewer') is None
    d = pp.settings / 'common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'session.json').write_text(json.dumps({'entries': [{'id': 'common.session.handoff_point',
                                                             'value': {'lead': 170000, 'other': 200000}}]}), encoding='utf-8')
    assert common.handoff_tokens(pp, 'worker') is None and common.handoff_tokens(pp, 'lead') == 170000


def test_update_json_and_pid_helpers(root):
    import os
    f = root / 'x' / 'a.json'
    common.update_json(f, lambda d: d.update(a=1))
    common.update_json(f, lambda d: d.update(b=2))
    assert common.read_json(f) == {'a': 1, 'b': 2} and not (root / 'x' / 'a.json.lock').exists()
    assert common.pid_alive(os.getpid()) and not common.pid_alive(0) and not common.pid_alive('x')
    made = common.pid_created(os.getpid())
    assert made is None or abs(made - datetime.now().timestamp()) < 3600
