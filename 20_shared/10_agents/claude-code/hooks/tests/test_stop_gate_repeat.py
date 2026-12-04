# stop_gate.py rule R (a4-F04): the same card blocked by the same rule on N Stops in a row lets the next one go.
import json

import common
from conftest import call_main, load, make_card

m = load('stop_gate')
S = 'worker-L0001'


def setup(root, monkeypatch, cap=None, **card):
    monkeypatch.setenv('AI_NOW', '2026-11-22T03:00:00')
    path = make_card(root, owner=S, **card)                  # doing + auto + Next not empty: rule 9 blocks
    if cap is not None:
        t = root / '10_rulebook' / '50_settings' / 'agents' / 'claude-code' / 'hooks.json'
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(json.dumps({'table': 'claude-code.hooks', 'entries': [
            {'id': m.REPEAT_CAP_KEY, 'kind': 'value', 'value': cap}]}), encoding='utf-8')
    return path


def stop(root, tool_call=True):
    pp = common.paths(root)
    if tool_call:                                             # activity_log resets this on every tool call
        common.update_json(common.session_file(pp, S), lambda d: d.update(stop_blocks=0))
    out = call_main(m.main, {'hook_event_name': 'Stop', 'session_id': 'x'})
    return json.loads(out)['decision'] if out else None


def test_default_cap_fixed():
    assert (m.REPEAT_CAP_KEY, m.DEFAULT_REPEAT_CAP) == ('claude-code.hooks.stop_repeat_cap', 5)


def test_lets_go_after_cap_and_notes_open(root, monkeypatch):
    path = setup(root, monkeypatch, open='舊題')
    assert [stop(root) for _ in range(5)] == ['block'] * 5
    assert stop(root) is None                                 # 6th Stop: same card, same rule 9 -> let go
    card = common.read_card(path)
    assert card['state']['open'].startswith('舊題；03:00 收工閘門規則 9 連擋 5 次已放行')
    blocked = common.paths(root).blocked.read_text(encoding='utf-8').splitlines()
    assert any('同卡同規則 9 連擋 5 次' in x for x in blocked)
    log = (root / '20_shared' / '20_work' / 'usage' / 'stop_gate.log').read_text(encoding='utf-8')
    assert '規則 9R' in log
    assert stop(root) == 'block'                              # counter starts again after the release


def test_cap_from_settings_table(root, monkeypatch):
    path = setup(root, monkeypatch, cap=2)
    assert [stop(root) for _ in range(3)] == ['block', 'block', None]
    assert '連擋 2 次已放行' in common.read_card(path)['state']['open']


def test_allowed_stop_resets_count(root, monkeypatch):
    path = setup(root, monkeypatch, cap=2)
    assert stop(root) == 'block'
    common.update_json(common.session_file(common.paths(root), S), lambda d: d.update(repeat_count=0, repeat_key=''))
    path.write_text(path.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    assert stop(root) is None                                 # rule 3 lets go: the run of blocks ends
    sess = common.read_json(common.session_file(common.paths(root), S))
    assert sess['repeat_count'] == 0 and sess['repeat_key'] == ''
    path.write_text(path.read_text(encoding='utf-8').replace('drive: wait', 'drive: auto'), encoding='utf-8')
    assert [stop(root) for _ in range(3)] == ['block', 'block', None]


def test_other_rule_starts_new_run(root, monkeypatch):
    setup(root, monkeypatch, cap=2)
    pp = common.paths(root)
    common.update_json(common.session_file(pp, S), lambda d: d.update(repeat_key='L0001#0', repeat_count=2))
    assert stop(root) == 'block'                              # rule 9, not rule 0: count is 1, not 3
    assert common.read_json(common.session_file(pp, S))['repeat_count'] == 1
