# watch.py: decisions with a throwaway root; process lookup, stop and launch are replaced by fakes.
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

WATCH = Path(__file__).resolve().parents[1] / 'watch.py'
REAL = WATCH.parents[4]
NOW = datetime(2026, 11, 22, 3, 0, 0)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


w = load('watch_under_test', WATCH)
common = w.load_common(REAL)

CARD = """---
type: Card
id: {id}
title: t
kind: {kind}
status: {status}
drive: {drive}
owner: {owner}
previous:
tier: strong/medium
rules: []
rules_ref: []
created: 2026-11-22
---
## Goal
## Done when
## Scope
## State
- Now: {now}
- Next: b
- Waiting: {waiting}
- Open:
- Running:
- Notes: {notes}
## Decisions
## Log
## Result
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    r = tmp_path / 'root'
    for d in ('10_rulebook', '20_shared/20_work/cards', '20_shared/20_work/usage', '30_workspace/30_projects/demo'):
        (r / d).mkdir(parents=True)
    for k in ('AI_ROOT', 'CC_USAGE_DIR', 'AI_SESSION'):
        monkeypatch.delenv(k, raising=False)
    return r


def card(root, name='L0003_job.md', path=None, **kw):
    f = dict(id='L0003', kind='task', status='doing', drive='auto', owner='worker-L0003', now='a', waiting='', notes='')
    f.update(kw)
    p = path or root / '20_shared/20_work/cards' / name
    p.write_text(CARD.format(**f), encoding='utf-8')
    return p


def session(root, name='worker-L0003', idle_min=5, **kw):
    pp = common.paths(root)
    common.write_json(common.session_file(pp, name), dict(session=name, session_id='sid-9', role='worker',
                      last_tool_epoch=(NOW - timedelta(minutes=idle_min)).timestamp(), **kw))


class Fakes:
    def __init__(self, alive=True, launch_code=0):
        self.is_alive, self.launch_code, self.stopped, self.launched = alive, launch_code, [], []

    def alive(self, c, pp, name):
        return self.is_alive, ([4242] if self.is_alive else [])

    def stop(self, pids):
        self.stopped.append(list(pids))

    def launch(self, pp, args):
        self.launched.append(list(args))
        return self.launch_code, 'fake'


def go(root, f, apply=False, ref=NOW):
    return w.run(root, apply, ref=ref, alive_fn=f.alive, stop_fn=f.stop, launch_fn=f.launch, common=common)


def test_no_cards(root):
    code, lines = go(root, Fakes())
    assert code == 0 and '沒有' in lines[0]


def test_pause_flag_stops_everything(root):
    card(root)
    common.paths(root).pause.write_text('x', encoding='utf-8')
    f = Fakes(alive=False)
    code, lines = go(root, f, apply=True)
    assert code == 0 and '暫停旗標' in lines[0] and not f.launched


def test_healthy_session_is_left_alone(root):
    card(root)
    session(root, idle_min=5)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and '正常' in lines[0] and not f.stopped and not f.launched


def test_dead_process_dry_run_then_apply_resumes(root):
    c = card(root)
    session(root)
    f = Fakes(alive=False)
    code, lines = go(root, f)
    assert code == 1 and 'WARN' in lines[0] and '行程不在' in lines[0] and not f.launched
    code, lines = go(root, f, apply=True)
    assert code == 0 and not f.stopped
    assert f.launched == [['worker', '--card', str(c), '--name', 'worker-L0003', '--resume', 'sid-9']]
    state = json.loads((common.paths(root).usage / 'watch.state.json').read_text(encoding='utf-8'))
    assert len(state['worker-L0003']) == 1


def test_idle_session_is_stopped_then_restarted(root):
    card(root)
    session(root, idle_min=50)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and f.stopped == [[4242]] and len(f.launched) == 1 and '50 分沒有工具呼叫' in lines[0]


def test_waiting_with_deadline_is_not_idle(root):
    card(root, waiting='等 worker｜until: 2026-11-22T05:00')
    session(root, idle_min=120)
    f = Fakes()
    assert go(root, f, apply=True)[0] == 0 and not f.launched
    card(root, waiting='等 worker｜until: 2026-11-22T02:00')      # expired
    assert go(root, f, apply=True)[0] == 0 and len(f.launched) == 1


# ----- waiting overdue (user 2026-11-27 item 6, card L####) -----

def overdue_setting(root, minutes=10):
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'watch.json').write_text(json.dumps({'entries': [
        {'id': 'common.watch.waiting_overdue_minutes', 'value': minutes}]}), encoding='utf-8')


def test_overdue_threshold_default_is_10(root):
    assert w.WAITING_OVERDUE_DEFAULT == 10
    assert w.waiting_overdue_minutes(common, common.paths(root)) == 10
    overdue_setting(root, 15)
    assert w.waiting_overdue_minutes(common, common.paths(root)) == 15


def test_waiting_until_not_reached_is_left_alone(root):
    card(root, waiting='等 worker｜until: 2026-11-22T03:05')
    session(root, idle_min=60)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and not f.launched and '在等' in lines[0]


def test_waiting_overdue_below_threshold_is_left_alone(root):
    card(root, waiting='等 worker｜until: 2026-11-22T02:52')       # 8 min past
    session(root, idle_min=20)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and not f.launched and '正常' in lines[0]


def test_waiting_overdue_without_tool_call_restarts(root):
    card(root, waiting='等 worker｜until: 2026-11-22T02:50')       # 10 min past
    session(root, idle_min=20)                                      # last call 02:40, before until
    f = Fakes()
    code, lines = go(root, f)
    assert code == 1 and 'WARN' in lines[0] and '過時限' in lines[0] and not f.launched
    code, lines = go(root, f, apply=True)
    assert code == 0 and f.stopped == [[4242]] and len(f.launched) == 1 and '過時限 10 分' in lines[0]


def test_waiting_overdue_threshold_from_setting(root):
    overdue_setting(root, 30)
    card(root, waiting='等 worker｜until: 2026-11-22T02:40')       # 20 min past
    session(root, idle_min=30)
    f = Fakes()
    assert go(root, f, apply=True)[0] == 0 and not f.launched


def test_waiting_overdue_with_tool_call_after_until_is_left_alone(root):
    card(root, waiting='等 worker｜until: 2026-11-22T02:30')       # 30 min past
    session(root, idle_min=20)                                      # last call 02:40, after until
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and not f.launched and '正常' in lines[0]


def test_waiting_without_until_keeps_idle_rule(root):
    card(root, waiting='等 worker 回報')
    session(root, idle_min=20)
    f = Fakes()
    assert go(root, f, apply=True)[0] == 0 and not f.launched
    session(root, idle_min=50)
    code, lines = go(root, f, apply=True)
    assert len(f.launched) == 1 and '門檻 45 分' in lines[0]


def test_waiting_overdue_pause_flag_blocks(root):
    card(root, waiting='等 worker｜until: 2026-11-22T02:00')
    session(root, idle_min=70)
    common.paths(root).pause.write_text('x', encoding='utf-8')
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and '暫停旗標' in lines[0] and not f.launched and not f.stopped


def test_estimate_widens_the_threshold(root):
    card(root, notes='跑全量轉檔，預估 120 分')
    session(root, idle_min=90)
    f = Fakes()
    assert go(root, f, apply=True)[0] == 0 and not f.launched
    session(root, idle_min=130)
    go(root, f, apply=True)
    assert len(f.launched) == 1


def test_quota_exhausted_idle_does_not_count_and_dead_waits_for_reset(root):
    card(root)
    session(root, idle_min=200)
    common.write_json(common.paths(root).quota, {'five_hour': {'used_percentage': 100,
                      'resets_at': (NOW + timedelta(minutes=40)).timestamp()}})
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and '額度' in lines[0] and not f.launched
    f = Fakes(alive=False)
    code, lines = go(root, f, apply=True)
    assert code == 0 and '重設後再開' in lines[0] and not f.launched
    code, lines = go(root, f, apply=True, ref=NOW + timedelta(minutes=41))      # window has reset
    assert len(f.launched) == 1


def test_second_restart_within_the_hour_starts_from_card(root):
    card(root)
    session(root)
    f = Fakes(alive=False)
    go(root, f, apply=True)
    go(root, f, apply=True, ref=NOW + timedelta(minutes=20))
    assert '--resume' in f.launched[0] and '--resume' not in f.launched[1]


def test_restart_cap(root):
    card(root)
    session(root)
    f = Fakes(alive=False)
    for i in range(3):
        go(root, f, apply=True, ref=NOW + timedelta(minutes=10 * i))
    code, lines = go(root, f, apply=True, ref=NOW + timedelta(minutes=40))
    assert code == 1 and 'STOP' in lines[0] and len(f.launched) == 3
    code, lines = go(root, f, apply=True, ref=NOW + timedelta(hours=7))          # window passed
    assert len(f.launched) == 4


def test_cards_not_doing_auto_owned_are_ignored(root):
    card(root, name='L0004_a.md', id='L0004', status='review')
    card(root, name='L0005_b.md', id='L0005', drive='wait')
    card(root, name='L0006_c.md', id='L0006', owner='')
    f = Fakes(alive=False)
    code, lines = go(root, f, apply=True)
    assert code == 0 and not f.launched


def test_project_card_and_lead_role(root):
    p = card(root, path=root / '30_workspace/30_projects/demo/card.md', kind='lead', owner='lead')
    f = Fakes(alive=False)
    go(root, f, apply=True)
    assert f.launched == [['lead', '--card', str(p), '--name', 'lead']]


def test_launch_failure_is_exit_2(root):
    card(root)
    f = Fakes(alive=False, launch_code=2)
    code, lines = go(root, f, apply=True)
    assert code == 2 and 'FAIL' in lines[0]


# ----- daily close (user 2026-11-24, card L####) -----

EVENING = datetime(2026, 11, 22, 20, 5, 0)


class CloseFakes(Fakes):
    """alive until stopped; archive and card notes recorded."""
    def __init__(self, archive_ok=True, survive=False):
        super().__init__()
        self.archived, self.notes, self.archive_ok, self.survive = [], [], archive_ok, survive

    def alive(self, c, pp, name):
        dead = any(4242 in s for s in self.stopped) and not self.survive
        return (not dead), ([] if dead else [4242])

    def archive(self, pp, sid, name):
        self.archived.append((sid, name))
        return self.archive_ok, 'short1' if self.archive_ok else 'boom'

    def note(self, c, pp, path, line):
        self.notes.append((Path(path).name, line))


def daily_setting(root, at='20:00'):
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'session.json').write_text(json.dumps({'entries': [
        {'id': 'common.session.daily_close', 'value': {'at': at, 'done_grace_minutes': 20, 'roles': ['worker', 'reviewer']}}]}),
        encoding='utf-8')


def done_worker(root, cid='L0007', session_name=None, role='worker', status='done', age_min=30, sid='sid-7', setting=True):
    import os
    if setting:
        daily_setting(root)
    name = session_name or 'builder-%s' % cid
    p = card(root, name='%s_x.md' % cid, id=cid, status=status, owner=name)
    t = (EVENING - timedelta(minutes=age_min)).timestamp()
    os.utime(p, (t, t))
    pp = common.paths(root)
    common.write_json(common.launch_file(pp, name), {'session': name, 'role': role, 'card': str(p), 'pid': 4242})
    if sid:
        common.write_json(common.session_file(pp, name), {'session': name, 'session_id': sid})
    return p, name


def close(root, f, apply=False, ref=EVENING, close_done=False):
    return w.run(root, apply, ref=ref, alive_fn=f.alive, stop_fn=f.stop, launch_fn=f.launch, common=common,
                 close_done=close_done, archive_fn=f.archive, note_fn=f.note)


def test_daily_close_dry_run_lists_and_touches_nothing(root):
    done_worker(root)
    f = CloseFakes()
    code, lines = close(root, f)
    assert code == 1 and any('WARN 收尾' in x and 'builder-L0007' in x and '乾跑' in x for x in lines)
    assert not f.stopped and not f.archived and not f.notes
    assert not (common.paths(root).usage / 'watch.state.json').exists()


def test_daily_close_apply_stops_archives_notes_once_a_day(root):
    done_worker(root)
    f = CloseFakes()
    code, lines = close(root, f, apply=True)
    assert code == 0 and f.stopped == [[4242]] and f.archived == [('sid-7', 'builder-L0007')]
    assert f.notes and '看門每日收尾' in f.notes[0][1] and '已封存左欄' in f.notes[0][1]
    state = json.loads((common.paths(root).usage / 'watch.state.json').read_text(encoding='utf-8'))
    assert state['_daily_close'] == '2026-11-22'
    f2 = CloseFakes()
    close(root, f2, apply=True, ref=EVENING + timedelta(minutes=10))
    assert not f2.stopped                     # already ran today


def test_daily_close_runs_while_paused(root):
    """Card L####: 12-03..12-05 every pass was paused, so done workers were never closed; pause blocks restarts only."""
    done_worker(root)
    common.paths(root).pause.write_text('x', encoding='utf-8')
    f = CloseFakes()
    code, lines = close(root, f, apply=True)
    assert '暫停旗標' in lines[0] and not f.launched
    assert code == 0 and f.stopped == [[4242]]


def test_stale_predecessors_called_each_pass(root, monkeypatch):
    calls = []

    class R:
        returncode, stdout = 0, '[session-stop] OK 已關 x'.encode('utf-8')
    tool = root / '20_shared' / '30_tools' / 'cli' / 'session-stop' / 'session_stop.py'
    tool.parent.mkdir(parents=True, exist_ok=True)
    tool.write_text('', encoding='utf-8')
    monkeypatch.setattr(w.subprocess, 'run', lambda cmd, **k: calls.append(cmd) or R())
    common.paths(root).pause.write_text('x', encoding='utf-8')
    code, lines = close(root, CloseFakes(), apply=True, ref=EVENING.replace(hour=10))
    assert calls and calls[0][-2:] == ['--stale-predecessors', '--apply']
    assert '[session-stop] OK 已關 x' in lines


def test_daily_close_not_before_20(root):
    done_worker(root, age_min=120)
    f = CloseFakes()
    code, lines = close(root, f, apply=True, ref=EVENING.replace(hour=19, minute=50))
    assert not f.stopped and not any('收尾' in x for x in lines)
    code, lines = close(root, f, ref=EVENING.replace(hour=19, minute=50), close_done=True)
    assert code == 1 and any('WARN 收尾' in x for x in lines)


def test_daily_close_filters(root):
    done_worker(root, 'L0010', age_min=5)                        # done less than 20 min ago
    done_worker(root, 'L0011', status='review')                  # not done
    done_worker(root, 'L0012', role='lead', session_name='lead9')  # role not closed
    p, name = done_worker(root, 'L0013')
    card(root, name='L0014_y.md', id='L0014', status='doing', owner=name)   # still owns another card
    f = CloseFakes()
    code, lines = close(root, f, apply=True)
    assert not f.stopped and not f.archived
    text = '\n'.join(lines)
    assert 'builder-L0010' in text and '未滿 20 分' in text and 'builder-L0013' in text and 'owner' in text
    assert 'builder-L0011' not in text and 'lead9' not in text


def test_daily_close_reviewer_without_session_id_is_closed_not_archived(root):
    done_worker(root, 'L0015', role='reviewer', session_name='reviewer-L0015', sid='')
    f = CloseFakes()
    code, lines = close(root, f, apply=True)
    assert code == 0 and f.stopped == [[4242]] and not f.archived and '未封存' in f.notes[0][1]


def test_daily_close_failures_are_exit_2(root):
    done_worker(root)
    f = CloseFakes(archive_ok=False)
    code, lines = close(root, f, apply=True)
    assert code == 2 and any('封存失敗' in x for x in lines)
    done_worker(root, 'L0016')
    f = CloseFakes(survive=True)
    w.GONE_WAIT_S, old = 0, w.GONE_WAIT_S
    try:
        code, lines = close(root, f, apply=True, ref=EVENING + timedelta(days=1))
    finally:
        w.GONE_WAIT_S = old
    assert code == 2 and any('停後仍在' in x for x in lines) and not f.archived


def test_daily_close_setting_overrides_time(root):
    done_worker(root, age_min=120)
    daily_setting(root, at='19:00')
    f = CloseFakes()
    close(root, f, apply=True, ref=EVENING.replace(hour=19, minute=10))
    assert f.stopped == [[4242]]


def test_daily_close_caps_each_run_and_finishes_next_run(root):
    pp = common.paths(root)
    for i in range(w.DAILY_MAX + 2):
        p, name = done_worker(root, 'L01%02d' % i)
        common.write_json(common.launch_file(pp, name), {'session': name, 'role': 'worker', 'card': str(p), 'pid': 5000 + i})

    class Many(CloseFakes):
        def alive(self, c, pp_, name):
            pid = common.read_json(common.launch_file(pp_, name))['pid']
            dead = any(pid in s for s in self.stopped)
            return (not dead), ([] if dead else [pid])
    f = Many()
    close(root, f, apply=True)
    assert len(f.stopped) == w.DAILY_MAX
    assert '_daily_close' not in (common.read_json(pp.usage / 'watch.state.json', {}) or {})
    close(root, f, apply=True, ref=EVENING + timedelta(minutes=10))
    assert len(f.stopped) == w.DAILY_MAX + 2
    assert json.loads((pp.usage / 'watch.state.json').read_text(encoding='utf-8'))['_daily_close'] == '2026-11-22'


def test_daily_close_off_until_setting_registered(root):
    done_worker(root, setting=False)
    f = CloseFakes()
    code, lines = close(root, f, apply=True)
    assert not f.stopped and not any('收尾' in x for x in lines)
    code, lines = close(root, f, close_done=True)              # manual dry run still lists
    assert code == 1 and any('WARN 收尾' in x for x in lines) and not f.stopped


def test_launch_record_decides_liveness(root):
    import os
    pp = common.paths(root)
    assert common.session_process_alive(pp, 'x') is None
    common.write_json(common.launch_file(pp, 'x'), {'pid': os.getpid(), 'pid_created': common.pid_created(os.getpid())})
    assert common.session_process_alive(pp, 'x') is True
    common.write_json(common.launch_file(pp, 'x'), {'pid': os.getpid(), 'pid_created': 1.0})        # pid reused
    assert common.session_process_alive(pp, 'x') is False
    common.write_json(common.launch_file(pp, 'x'), {'pid': os.getpid(), 'exited_at': 'x'})
    assert common.session_process_alive(pp, 'x') is False


def test_unknown_alive_is_not_restarted(root):
    """F032 (L####): process listing failed -> undecided, WARN, no restart (no 2nd session on 1 card)."""
    card(root)
    session(root)
    f = Fakes()
    f.alive = lambda c, pp, name: (None, [])
    code, lines = go(root, f, apply=True)
    assert 'WARN' in lines[0] and '不判' in lines[0] and not f.launched and not f.stopped


def test_scan_alive_exception_returns_none(root, monkeypatch):
    """F032 (L####): scan_alive maps a listing error to None, not False."""
    def boom(name, path):
        raise FileNotFoundError('/proc')
    monkeypatch.setattr(w, 'load_module', boom)
    assert w.scan_alive(common.paths(root), 'worker-L0003') == (None, [])


def test_default_stop_posix_kills_tree(monkeypatch):
    """F175 (L####): non-Windows stop goes through session-stop's kill_tree (children too)."""
    calls = []

    class SS:
        @staticmethod
        def list_processes():
            return [{'pid': 7, 'ppid': 1}, {'pid': 8, 'ppid': 7}]

        @staticmethod
        def kill_tree(procs, pid):
            calls.append((len(procs), pid))
    monkeypatch.setattr(w.os, 'name', 'posix')
    monkeypatch.setattr(w, 'load_module', lambda name, path: SS)
    w.default_stop([7])
    assert calls == [(2, 7)]


def test_log_path_co13(tmp_path):
    # F031 (L####): log goes to usage/logs/watch/<yyyyMMdd>.log, not usage/watch.log
    assert w.log_path(tmp_path, datetime(2026, 12, 3, 5, 0)) == tmp_path / 'logs' / 'watch' / '20261203.log'
