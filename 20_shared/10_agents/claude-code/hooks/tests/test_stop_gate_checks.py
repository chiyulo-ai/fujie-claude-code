# stop_gate.py rule 4b (problem reports without a check card, via `card.py checks --json`); card L####, report B2.
import sys
from datetime import datetime
from pathlib import Path

import pytest

import common
from conftest import load, make_card

m = load('stop_gate')
NOW = datetime(2026, 11, 30, 3, 0, 0)
S = 'lead1'
PARTIAL = '10:00 L0002 partial：5 項中完成 3\n證據：abc1234；3 passed\n'
WAIT = '等使用者回覆；until: 2026-11-30T09:00'


def card_tool():
    for d in Path(__file__).resolve().parents:
        p = d / '20_shared' / '30_tools' / 'cli' / 'card' / 'card.py'
        if p.is_file():
            return p
    pytest.skip('找不到 card.py')


@pytest.fixture(autouse=True)
def tool(monkeypatch):
    monkeypatch.setattr(m, 'CARD_TOOL_FALLBACK', card_tool())


def setup(root, result=PARTIAL, status='review', waiting=WAIT, head=''):
    make_card(root, name='L0001_lead.md', kind='lead', owner=S, waiting=waiting, running='L0002 worker-L0002 01:00')
    p = make_card(root, name='L0002_task.md', status=status, owner='worker-L0002')
    t = p.read_text(encoding='utf-8')
    if head:
        t = t.replace('created: 2026-11-22\n', 'created: 2026-11-22\n' + head + '\n')
    p.write_text(t + result, encoding='utf-8')
    return p


def run(root, role='lead', **sess):
    pp = common.paths(root)
    common.write_json(common.session_file(pp, S), dict(session=S, **sess))
    return m.decide(pp, {'last_assistant_message': '待命。'}, S, role, NOW)


def test_partial_on_running_blocks_once_before_waiting(root):
    setup(root)
    block, rule, reason, upd = run(root)
    assert (block, rule) == (True, '4b')
    assert 'L0002' in reason and 'checks' in reason and '--apply' in reason and '不等使用者' in reason
    assert run(root, check_block_key=upd['check_block_key'])[:2] == (False, '5')


def test_blocked_status_with_open_blocks(root):
    setup(root, result='', status='blocked')
    assert run(root)[:2] == (True, '4b')


def test_checked_by_same_problem_not_blocked(root):
    sys.path.append(str(card_tool().parent))
    import card_check
    key = card_check.issue_key('L0002', 'L0002 partial：5 項中完成 3')
    setup(root, head='checked_by: L0003#%s' % key)
    assert run(root)[1] != '4b'


def test_pending_mark_still_blocks(root):
    setup(root, head='checked_by: pending#00000000')
    assert run(root)[1] == '4b'


def test_done_result_and_worker_role_not_blocked(root):
    setup(root, result='10:00 L0002 done：x\n證據：abc1234\n')
    assert run(root)[1] != '4b'
    setup(root)
    assert run(root, role='worker')[1] != '4b'


def test_checks_tool_failure_fails_open_and_logs(root, monkeypatch):
    setup(root)
    monkeypatch.setattr(m, 'CARD_TOOL_FALLBACK', root / 'missing.py')
    assert run(root)[1] != '4b'
    assert '4b' in common.paths(root).blocked.read_text(encoding='utf-8')
