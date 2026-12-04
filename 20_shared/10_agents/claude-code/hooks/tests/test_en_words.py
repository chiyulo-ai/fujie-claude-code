"""卡 L####：hooks 中英雙收（BLOCKED_WORDS、done_claim、pay_guard 授權／同意／可寫）。"""
import common
from conftest import load, make_card
from test_pay_guard import RUN_WATCH, data, hit, schedule_setup  # noqa: F401  (data is a fixture)

sg = load('stop_gate')


def test_blocked_zh_en():
    assert common.is_blocked_item('待使用者定 A')
    assert common.is_blocked_item('Waiting on user: pick A')
    assert not common.is_blocked_item('write tests')


def test_done_claim_zh_en():
    assert sg.done_claim('全部完成了', sg.DONE_WORDS) == '全部完成'
    assert sg.done_claim('還沒全部完成', sg.DONE_WORDS) == ''
    assert sg.done_claim('All done.', sg.DONE_WORDS) == 'all done'
    assert sg.done_claim('Not all done yet', sg.DONE_WORDS) == ''
    assert sg.done_claim("It isn't all done", sg.DONE_WORDS) == ''


def test_schedule_consent_en(root, data, monkeypatch):
    schedule_setup(root, monkeypatch, '2026-11-22 16:05 User approved: register schedule `AI-watch` (said: go)')
    assert hit(root, data, 'lead', 'PowerShell', command=RUN_WATCH) is None


def test_grant_zh_en(root, data, monkeypatch):
    rule = str(root / '10_rulebook' / '00_general' / 'conduct.md')
    monkeypatch.setenv('AI_NOW', '2026-11-22T03:00:00')
    for line in ('- 2026-11-22 01:13 使用者授權：改規章（至 2026-11-22 10:00）',
                 '- 2026-11-22 01:13 User grant: edit rulebook (until 2026-11-22 10:00)'):
        card = make_card(root, name='L0001_lead.md', kind='lead', owner='lead-1', decisions=line)
        monkeypatch.setenv('AI_CARD', str(card))
        assert hit(root, data, 'lead', 'Edit', file_path=rule) is None, line


def test_scope_writable_zh_en(root, data, monkeypatch):
    outside = str(root / '30_workspace' / 'q' / 'b.py')
    for scope in ('- 可寫：`30_workspace\\30_projects\\p`', '- Writable: `30_workspace\\30_projects\\p`'):
        card = make_card(root, scope=scope)
        monkeypatch.setenv('AI_CARD', str(card))
        assert hit(root, data, 'worker', 'Write', file_path=outside) == 'scope-write', scope
