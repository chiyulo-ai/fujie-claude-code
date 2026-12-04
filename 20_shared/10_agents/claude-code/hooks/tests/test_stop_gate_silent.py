# stop_gate.py rule 0s (card L####, user 2026-11-30): a turn-ending reply is never blocked by 0s;
# lead, sub-lead, worker and reviewer replies write 1 tab-separated line to usage\logs\silent-text\<yyyyMMdd>.log.
from datetime import datetime

import common
from conftest import load, make_card

m = load('stop_gate')
NOW = datetime(2026, 11, 30, 20, 30, 0)
W = 'builder-L0310'
LONG = '收齊 3 件：L0310 改完\nL0311 審過\n\nL0312 退回'


def run(root, msg, role='worker', name=W):
    return m.decide(common.paths(root), {'last_assistant_message': msg}, name, role, NOW)


def log_lines(root):
    p = common.paths(root).usage / 'logs' / 'silent-text' / '20261130.log'
    return p.read_text(encoding='utf-8').splitlines() if p.is_file() else []


def test_constants():
    assert m.SILENT_ROLES == ('lead', 'sub-lead', 'worker', 'reviewer')
    assert m.SILENT_LOG == ('logs', 'silent-text')


def test_reply_logged_not_blocked(root):
    make_card(root, name='L0310_fix.md', owner=W, status='review')
    block, rule = run(root, LONG)[:2]
    assert rule != '0s'
    assert log_lines(root) == ['2026-11-30T20:30:00\tbuilder-L0310\tworker\t%d\t3\treview\t-' % len(LONG)]


def test_empty_reply_not_logged(root):
    make_card(root, name='L0310_fix.md', owner=W)
    run(root, '  \n ')
    assert log_lines(root) == []


def test_other_roles_and_not_owner(root):
    make_card(root, name='L0310_fix.md', owner='someone-else')
    run(root, '一行', role='reviewer', name='reviewer-L0310')
    run(root, '一行', role='baseline', name='x')
    assert log_lines(root) == ['2026-11-30T20:30:00\treviewer-L0310\treviewer\t2\t1\t-\t-']


def test_log_failure_does_not_break_gate(root, monkeypatch):
    make_card(root, name='L0310_fix.md', owner=W)
    (common.paths(root).usage / 'logs').write_text('a file where the log folder should be', encoding='utf-8')
    assert run(root, LONG)[1] != '0s' and log_lines(root) == []


def test_final_shape_from_settings(root, monkeypatch):
    # card L####: worker / reviewer final reply judged by settings; still never blocks
    vals = {m.FINAL_LINES_KEY: 1, m.FINAL_REGEX_KEY: '^\\d{2}:\\d{2} \\S.*｜Next：\\S.*$'}
    monkeypatch.setattr(m.common, 'get_setting', lambda pp, sid, d=None: vals.get(sid, d))
    assert (m.FINAL_ROLES, m.FINAL_LINES_KEY, m.FINAL_REGEX_KEY) == (
        ('worker', 'reviewer'), 'common.reply.worker_final_max_lines', 'common.reply.worker_final_regex')
    make_card(root, name='L0310_fix.md', owner=W, status='review')
    assert run(root, '20:29 L0310 已結案｜Next：無')[1] != '0s'
    run(root, LONG)
    run(root, '20:29 交棒｜x：y', role='lead', name='lead9')
    assert [x.split('\t')[-1] for x in log_lines(root)] == ['ok', 'bad', '-']
