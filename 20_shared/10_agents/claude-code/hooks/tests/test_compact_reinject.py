# After an auto compact, re-inject the card's rules and the silent rule; PreCompact prints summary instructions.
import json

import common
from conftest import load, run_script

m = load('compact_reread')


def make_card(root, rules='[engineering/code, engineering/testing]', ref='[ex-18]'):
    card = root / '20_shared' / '20_work' / 'cards' / 'L0009_demo.md'
    card.write_text('---\nid: L0009\nrules: %s\nrules_ref: %s\n---\n## Goal\nx\n' % (rules, ref), encoding='utf-8')
    return card


def ctx(out):
    return json.loads(out)['hookSpecificOutput']['additionalContext']


def test_precompact_constant():
    for w in ('卡的路徑與 ID', 'State 的 Next', 'Done when', '進度旁白'):
        assert w in m.PRECOMPACT
    assert '\n' not in m.PRECOMPACT


def test_precompact_prints_plain_instructions(root):
    code, out = run_script('compact_reread', {'hook_event_name': 'PreCompact', 'trigger': 'auto'}, {})
    assert code == 0 and out.strip() == m.PRECOMPACT and not out.lstrip().startswith('{')


def test_worker_compact_gets_rules_and_silent_rule(root):
    card = make_card(root)
    text = ctx(run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': 'compact'},
                          {'AI_CARD': str(card), 'AI_ROLE': 'worker'})[1])
    assert '先重讀卡' in text and 'rules：' in text and 'rules_ref：ex-18' in text
    assert 'engineering/code' in text and 'engineering/testing' in text and '[' not in text
    assert common.SILENT_RULE in text


def test_empty_rules_are_left_out(root):
    card = make_card(root, '[]', '[]')
    text = ctx(run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': 'compact'},
                          {'AI_CARD': str(card), 'AI_ROLE': 'worker'})[1])
    assert 'rules：' not in text and 'rules_ref：' not in text


def test_lead_compact_has_no_silent_rule(root):
    card = make_card(root)
    text = ctx(run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': 'compact'},
                          {'AI_CARD': str(card), 'AI_ROLE': 'lead'})[1])
    assert common.SILENT_RULE not in text and 'rules：' in text


def test_startup_still_silent(root):
    assert run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': 'startup'}, {}) == (0, '')
