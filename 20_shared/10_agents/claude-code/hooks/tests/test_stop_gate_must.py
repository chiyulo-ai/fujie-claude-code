# stop_gate.py rule 0c (done words vs the lead card's Must list) and rule 5p (path probe); card L####, report A2 A4.
from datetime import datetime
from pathlib import Path

import pytest

import common
from conftest import load, make_card

m = load('stop_gate')
NOW = datetime(2026, 11, 30, 3, 0, 0)
S = 'lead1'
CLAIM = '今晚交代的都做完了，收工。'


def card_tool():
    for d in Path(__file__).resolve().parents:
        p = d / '20_shared' / '30_tools' / 'cli' / 'card' / 'card.py'
        if p.is_file():
            return p
    pytest.skip('找不到 card.py')


@pytest.fixture(autouse=True)
def tool(monkeypatch):
    monkeypatch.setattr(m, 'CARD_TOOL_FALLBACK', card_tool())


def lead(root, *rows, waiting=''):
    (root / 'out.md').write_text('x', encoding='utf-8')
    p = make_card(root, name='L0001_lead.md', kind='lead', owner=S, waiting=waiting)
    t = p.read_text(encoding='utf-8')
    p.write_text(t.replace('## State', '## Must\n' + '\n'.join(rows) + '\n\n## State'), encoding='utf-8')
    return p


DONE = '- M1｜01:44｜硬碟整理｜8 項｜｜done｜out.md'
API_LOW = '- M2｜01:59｜API 用量｜用到 50 USD｜50 USD｜done｜用 1.2/50 USD，out.md'


def run(root, msg, role='lead', **sess):
    pp = common.paths(root)
    common.write_json(common.session_file(pp, S), dict(session=S, **sess))
    return m.decide(pp, {'last_assistant_message': msg}, S, role, NOW)


def test_done_claim_with_unfinished_must_blocks_with_counts(root):
    lead(root, DONE, API_LOW)
    block, rule, reason, upd = run(root, CLAIM)
    assert (block, rule) == (True, '0c')
    assert '必交 2 項中完成 1、blocked 0、未做 1' in reason and 'M2 API 用量' in reason and '50 USD' in reason
    assert upd['done_claim_key']


def test_n_of_m_sentence_not_blocked(root):
    lead(root, DONE, API_LOW)
    assert run(root, '必交 2 項中完成 1、blocked 0、未做 1；8 項中完成 1。')[1] != '0c'


def test_all_must_done_not_blocked(root):
    lead(root, DONE, '- M2｜01:59｜API 用量｜用到 50 USD｜50 USD｜done｜用 50/50 USD，out.md')
    assert run(root, CLAIM)[1] != '0c'


def test_same_reply_blocked_once_then_cap(root):
    lead(root, DONE, API_LOW)
    block, rule, _, upd = run(root, CLAIM)
    assert rule == '0c'
    assert run(root, CLAIM, done_claim_key=upd['done_claim_key'])[1] != '0c'
    assert run(root, CLAIM + '真的', done_claim_key=upd['done_claim_key'])[1] == '0c'   # rewritten, still claims
    assert run(root, CLAIM + '真的', stop_blocks=5)[1] != '0c'                          # consecutive cap


def test_negated_word_worker_and_no_must_not_blocked(root):
    lead(root, DONE, API_LOW)
    assert run(root, '還沒全部完成，M2 卡在用量。')[1] != '0c'
    assert run(root, CLAIM, role='worker')[1] != '0c'
    make_card(root, name='L0001_lead.md', kind='lead', owner=S)                         # no Must section
    assert run(root, CLAIM)[1] != '0c'


def test_done_words_setting_overrides(root, monkeypatch):
    lead(root, DONE, API_LOW)
    monkeypatch.setattr(m.common, 'get_setting', lambda pp, sid, d=None: ['收工'] if sid == m.DONE_WORDS_KEY else d)
    assert run(root, '收工。')[1] == '0c'
    assert run(root, '都做完了。')[1] != '0c'


def test_probe_path_in_waiting_blocks_once(root):
    lead(root, DONE, waiting='等 D: 接回 probe: path out.md；until: 2026-11-30T09:00')
    block, rule, reason, upd = run(root, '待命。')
    assert (block, rule) == (True, '5p') and 'out.md' in reason
    assert run(root, '待命。', probe_block_key=upd['probe_block_key'])[:2] == (False, '5')


def test_probe_path_missing_keeps_rule5(root):
    lead(root, DONE, waiting='等 D: 接回 probe: path nope\\x.md；until: 2026-11-30T09:00')
    assert run(root, '待命。')[:2] == (False, '5')


def test_probe_on_blocked_must_item(root):
    lead(root, DONE, '- M3｜02:00｜D: 搬檔｜搬完｜｜blocked｜D: 不在；probe: path out.md',
         waiting='等使用者；until: 2026-11-30T09:00')
    assert run(root, '待命。')[:2] == (True, '5p')


def test_must_tool_failure_fails_open_and_logs(root, monkeypatch):
    lead(root, DONE, API_LOW)
    monkeypatch.setattr(m, 'CARD_TOOL_FALLBACK', root / 'missing.py')
    assert run(root, CLAIM)[1] != '0c'
    assert 'Must' in common.paths(root).blocked.read_text(encoding='utf-8')


def test_pause_flag_and_drive_wait_come_first(root):
    p = lead(root, DONE, API_LOW)
    pp = common.paths(root)
    pp.pause.parent.mkdir(parents=True, exist_ok=True)
    pp.pause.write_text('', encoding='utf-8')
    assert run(root, CLAIM)[:2] == (False, '2')
    pp.pause.unlink()
    p.write_text(p.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    assert run(root, CLAIM)[:2] == (False, '3')


def test_probe_on_card_without_must(root):
    (root / 'out.md').write_text('x', encoding='utf-8')
    make_card(root, name='L0001_lead.md', kind='lead', owner=S,
              waiting='等 D: 接回 probe: path out.md；until: 2026-11-30T09:00')
    assert run(root, '待命。')[:2] == (True, '5p')
