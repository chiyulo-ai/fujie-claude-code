# watch.py: lead stall fixes from card L#### (audit L#### F4 F5, lead<N> F8), replaying 2026-12-03:
# the lead card's Next held only "collect L####" while L#### was on Running, and nothing woke the lead again.
from datetime import timedelta

from test_watch import NOW, Fakes, card, common, root, session, w  # noqa: F401  (root is a fixture)

LEAD = 'lead69'
WORKER = 'builder-L0535'


class Notes:
    def __init__(self):
        self.lines = []

    def __call__(self, c, pp, path, line):
        self.lines.append((path.name, line))


def go(root, f, apply=False, ref=NOW, notes=None):
    return w.run(root, apply, ref=ref, alive_fn=f.alive, stop_fn=f.stop, launch_fn=f.launch, common=common,
                 note_fn=notes or Notes())


def launch_rec(root, name, role, card_path, started_min):
    pp = common.paths(root)
    common.write_json(common.launch_file(pp, name), dict(session=name, role=role, card=str(card_path),
                      started_epoch=(NOW - timedelta(minutes=started_min)).timestamp()))


def lead(root, status='doing', waiting='等 L0535｜until: 05:00', idle_min=10, started_min=180, must=''):
    p = card(root, name='L0001_lead.md', id='L0001', kind='lead', status=status, owner=LEAD, waiting=waiting,
             now='收 L0535 交件')
    if must:
        p.write_text(p.read_text(encoding='utf-8').replace('## Goal', '## Must\n%s\n## Goal' % must), encoding='utf-8')
    session(root, LEAD, idle_min=idle_min)
    launch_rec(root, LEAD, 'lead', p, started_min)
    return p


def worker(root, status='doing', started_min=12):
    p = card(root, name='L0535_job.md', id='L0535', status=status, owner=WORKER)
    launch_rec(root, WORKER, 'worker', p, started_min)
    return p


def settings(root, minutes):
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'autonomy.json').write_text(
        '{"entries": [{"id": "common.autonomy.lead_wake_minutes", "value": %d}]}' % minutes, encoding='utf-8')


def prompt_of(args):
    return args[args.index('--prompt') + 1]


def test_fixed_values():
    # te-06: values from card L#### Done when D1 and lead<N>
    assert (w.DEADLINE_PRE_MIN, w.NOT_STARTED_MIN, w.LEAD_WAKE_DEFAULT) == (30, 10, 40)
    assert w.LEAD_WAKE_KEY == 'common.autonomy.lead_wake_minutes'


# ----- F4: deadline wake, 30 minutes before and at the deadline, once each -----

def test_f4_deadline_wakes_lead_before_and_at_it_once_each(root):
    lead(root, waiting='等 L0535｜until: 05:00｜deadline: 03:20')
    worker(root, status='doing', started_min=120)
    session(root, WORKER, idle_min=5)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and len(f.launched) == 1, lines
    args = f.launched[0]
    assert args[:2] == ['lead', '--card'] and '--resume' in args and '前 30 分' in prompt_of(args)
    assert f.stopped == [[4242]]
    go(root, f, apply=True, ref=NOW + timedelta(minutes=10))
    assert len(f.launched) == 1
    go(root, f, apply=True, ref=NOW + timedelta(minutes=20))
    assert len(f.launched) == 2 and '到了' in prompt_of(f.launched[1]) and 'an-09' in prompt_of(f.launched[1])
    go(root, f, apply=True, ref=NOW + timedelta(minutes=30))
    assert len(f.launched) == 2


def test_f4_busy_lead_is_not_interrupted(root):
    lead(root, waiting='deadline: 03:20', idle_min=2)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert not f.launched and any('不打斷' in x for x in lines), lines


def test_f4_dry_run_only_reports(root):
    lead(root, waiting='deadline: 03:20')
    f = Fakes()
    code, lines = go(root, f)
    assert code == 1 and not f.launched and any('WARN' in x and 'deadline 03:20' in x for x in lines), lines


def test_f4_deadline_parsing(root):
    p = lead(root, waiting='', must='- E 報告｜deadline: 08:00')
    c = common.read_card(p)
    assert w.find_deadline(common, c, NOW) == NOW.replace(hour=8)
    assert w.find_deadline(common, c, NOW.replace(hour=23, minute=50)) == NOW.replace(hour=8) + timedelta(days=1)
    p = lead(root, waiting='deadline: 2026-11-23T01:00')
    assert w.find_deadline(common, common.read_card(p), NOW) == NOW.replace(day=23, hour=1)
    p = lead(root, waiting='until: 08:00')
    assert w.find_deadline(common, common.read_card(p), NOW) is None


# ----- F8: wake the lead every lead_wake_minutes, doing or blocked -----

def test_f8_0603_blocked_lead_waiting_on_running_card_is_woken(root):
    lead(root, status='blocked', idle_min=45)
    worker(root, status='review', started_min=120)
    f = Fakes()
    code, lines = go(root, f, apply=True)
    assert code == 0 and len(f.launched) == 1, lines
    assert '9b' in prompt_of(f.launched[0]) and '--resume' in f.launched[0]
    go(root, f, apply=True, ref=NOW + timedelta(minutes=10))
    assert len(f.launched) == 1                               # 10 minutes after the last wake
    go(root, f, apply=True, ref=NOW + timedelta(minutes=40))
    assert len(f.launched) == 2


def test_f8_doing_lead_before_interval_is_left(root):
    lead(root, status='doing', idle_min=20)
    f = Fakes()
    go(root, f, apply=True)
    assert not f.launched


def test_f8_interval_comes_from_setting(root):
    settings(root, 15)
    lead(root, status='blocked', idle_min=20)
    f = Fakes()
    go(root, f, apply=True)
    assert len(f.launched) == 1 and '15 分' in prompt_of(f.launched[0])


def test_f8_gone_blocked_lead_is_launched_without_stop(root):
    lead(root, status='blocked', idle_min=50)
    f = Fakes(alive=False)
    go(root, f, apply=True)
    assert len(f.launched) == 1 and not f.stopped


def test_f8_wait_drive_and_done_lead_are_left(root):
    p = lead(root, status='blocked', idle_min=50)
    p.write_text(p.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    f = Fakes()
    go(root, f, apply=True)
    assert not f.launched


# ----- F5: a worker whose card is still todo 10 minutes after launch is restarted once -----

def test_f5_todo_worker_restarted_once_and_logged(root):
    lead(root, status='blocked', idle_min=2)                  # busy lead: no wake in the way
    wp = worker(root, status='todo', started_min=12)
    session(root, WORKER, idle_min=11)
    f, notes = Fakes(), Notes()
    code, lines = go(root, f, apply=True, notes=notes)
    assert code == 0 and len(f.launched) == 1, lines
    args = f.launched[0]
    assert args[:3] == ['worker', '--card', str(wp)] and '--resume' not in args and f.stopped == [[4242]]
    assert sorted(n for n, _ in notes.lines) == ['L0001_lead.md', 'L0535_job.md']
    assert all('todo' in ln and WORKER in ln for _, ln in notes.lines)
    launch_rec(root, WORKER, 'worker', wp, 12)                # the relaunch is still todo 10 minutes on
    code, lines = go(root, f, apply=True, ref=NOW, notes=notes)
    assert code == 1 and len(f.launched) == 1 and any('STOP' in x and WORKER in x for x in lines), lines


def test_f5_under_ten_minutes_or_started_is_left(root):
    worker(root, status='todo', started_min=9)
    f = Fakes()
    go(root, f, apply=True)
    assert not f.launched
    worker(root, status='doing', started_min=30)
    session(root, WORKER, idle_min=5)
    go(root, f, apply=True)
    assert not f.launched


def test_f5_only_workers(root):
    p = card(root, name='L0536_review.md', id='L0536', status='todo', owner='reviewer-L0536')
    launch_rec(root, 'reviewer-L0536', 'reviewer', p, 30)
    f = Fakes()
    go(root, f, apply=True)
    assert not f.launched


def test_f5_dry_run_only_reports(root):
    worker(root, status='todo', started_min=15)
    f = Fakes()
    code, lines = go(root, f)
    assert code == 1 and not f.launched and any('沒開工' in x and '乾跑' in x for x in lines), lines


def test_f8_zero_setting_turns_interval_off(root):
    settings(root, 0)
    lead(root, status='blocked', idle_min=500)
    f = Fakes()
    go(root, f, apply=True)
    assert not f.launched
