# stop_gate.log column 5 = rule id of the sub-rule, read from enforcement.json "subrules" (card W1044 R2/M2).
import json
from datetime import datetime

import common
from conftest import load, make_card, run_script

m = load('stop_gate')
NOW = datetime(2026, 11, 22, 3, 0, 0)
S = 'worker-L0001'
# every rule number decide() / cap_repeats() can return; the fixture map is not the real one
ALL_RULES = ['0', '0c', '1', '2', '3', '4', '4b', '4s', '5', '5p', '6', '7', '8', '8w', '9', '9b', '9t', '10']
MAP = {'0': 'ex-18', '0c': 'an-07', '4b': 'wf-20', '4s': 'rs-07', '6': 'ct-07', '7': 'rs-06', '8': 'an-03',
       '8w': 'an-14', '9': 'an-01', '9b': 'an-03'}


def registry(root, subrules):
    data = {'entries': [{'name': 'other', 'subrules': {'9': 'xx-99'}},
                        {'name': 'stop-gate', 'kind': 'guard', 'rules': [], 'subrules': subrules}]}
    (root / '10_rulebook' / 'enforcement.json').write_text(json.dumps(data), encoding='utf-8')


def log_lines(root):
    return (common.paths(root).usage / 'stop_gate.log').read_text(encoding='utf-8').splitlines()


def test_every_rule_logs_its_rule_id_column(root):
    registry(root, MAP)
    pp = common.paths(root)
    for i, rule in enumerate(ALL_RULES):
        m.record(pp, S, i % 2 == 0, rule, '理由', {}, NOW)
    rows = [ln.split('\t') for ln in log_lines(root)]
    assert len(rows) == len(ALL_RULES)
    for rule, cols in zip(ALL_RULES, rows):
        assert len(cols) == 6, cols
        assert cols[3] == '規則 ' + rule
        assert cols[4] == MAP.get(rule, '-'), rule
        assert cols[5] == '理由'


def test_repeat_release_uses_base_rule(root):
    registry(root, MAP)
    pp = common.paths(root)
    assert m.rule_id(pp, '9R') == 'an-01'
    assert m.rule_id(pp, '4bR') == 'wf-20'
    assert m.rule_id(pp, 'R') == '-'


def test_missing_or_bad_registry_writes_dash(root):
    pp = common.paths(root)
    assert m.rule_id(pp, '9') == '-'                                   # no file
    (root / '10_rulebook' / 'enforcement.json').write_text('{bad', encoding='utf-8')
    assert m.rule_id(pp, '9') == '-'
    registry(root, ['not', 'a', 'map'])
    assert m.rule_id(pp, '9') == '-'
    registry(root, {'9': ''})
    assert m.rule_id(pp, '9') == '-'


def test_protocol_writes_rule_id(root):
    registry(root, MAP)
    make_card(root)
    env = {'AI_ROOT': str(root), 'AI_SESSION': S, 'AI_ROLE': 'worker'}
    code, out = run_script('stop_gate', {'hook_event_name': 'Stop', 'session_id': 'abc', 'stop_hook_active': False}, env)
    assert code == 0 and json.loads(out)['decision'] == 'block'
    cols = log_lines(root)[-1].split('\t')
    assert cols[2:5] == ['擋', '規則 9', 'an-01']
