# launch.py session names: lead<N> numbering, --name format WARN, relaunch keeps a dead
# owner's name or takes the card over. Reuses the fixtures of test_launch.py (fake claude, temp root); nothing real starts.
import importlib.util
import json
import re

from test_launch import LAUNCH, CARD, card, owner_record, root, run  # noqa: F401  (root is a pytest fixture)


def records(root, sub, *names, **rec):
    d = root / '20_shared/20_work/usage' / sub
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        (d / (n + '.json')).write_text(json.dumps(dict(rec, session=n)), encoding='utf-8')


def named(out, name):
    return re.search(r'^name=%s\r?$' % re.escape(name), out, re.M) is not None


def head(c, key):
    for ln in c.read_text(encoding='utf-8').splitlines():
        if ln.startswith(key + ':'):
            return ln.split(':', 1)[1].strip()
    return None


def test_lead_default_name_is_next_number(root):
    code, out = run(root, 'lead', '--no-remote', '--dry-run')
    assert code == 0 and named(out, 'lead1'), out
    records(root, 'sessions', 'lead', 'lead63', 'lead-marketing', session_id='x')
    records(root, 'launch', 'lead64', 'sub-lead-x', role='lead')
    code, out = run(root, 'lead', '--no-remote', '--dry-run')
    assert code == 0 and 'name=lead65' in out and '不合' not in out, out
    code, out = run(root, 'lead', '--resume', 'abc', '--no-remote', '--dry-run')
    assert code == 0 and 'name=lead64' in out and '--resume abc' in out, out


def test_lead_name_counts_lead_card_owner_and_previous(root):
    p = root / '20_shared/20_work/cards/L0001_lead.md'
    text = CARD.replace('id: L0002', 'id: L0001').replace('title: demo', 'title: lead').replace('kind: task', 'kind: lead')
    p.write_text(text.format(owner='lead7').replace('previous:', 'previous: lead6'), encoding='utf-8')
    code, out = run(root, 'lead', '--no-remote', '--dry-run')
    assert code == 0 and 'name=lead8' in out, out


def test_name_format_warns_only(root):
    c = card(root)
    for args, bad in ((('worker', '--card', str(c), '--name', 'worker-L0002'), True),
                      (('worker', '--card', str(c), '--name', 'builder-L0002-2'), False),
                      (('worker', '--card', str(c), '--type', 'operator', '--name', 'builder-L0002'), True),
                      (('worker', '--card', str(c), '--name', 'builder-L0003'), True),
                      (('reviewer', '--card', str(c), '--name', 'rev-L0002-3'), False),
                      (('reviewer', '--card', str(c), '--name', 'reviewer-L0002'), True),
                      (('sub-lead', '--card', str(c), '--name', 'sub-demo-2'), False),
                      (('sub-lead', '--card', str(c), '--name', 'sub-demo'), True),
                      (('sub-lead', '--card', str(c), '--name', 'sub-lead-demo'), True),
                      (('sub-lead', '--card', str(c), '--name', 'lead-demo'), True),
                      (('lead', '--name', 'lead64'), False),
                      (('lead', '--name', 'lead-64'), True),
                      (('baseline', '--name', 'base-x'), False)):
        code, out = run(root, *args, '--no-remote', '--force-owner', '--dry-run')
        name = args[args.index('--name') + 1]
        assert code == 0 and ('name=%s' % name) in out, (args, out)
        assert (('[launch] WARN --name %s 不合' % name) in out) == bad, (args, out)


def test_name_formats_fixed_values():
    spec = importlib.util.spec_from_file_location('launch_mod_names', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.NAME_FORMATS == {'lead': r'lead\d*', 'sub-lead': r'sub-{line}-\d+',
                                'worker': r'{wtype}-{cid}(-\d+)?', 'reviewer': r'rev-{cid}(-\d+)?'}
    assert mod.NAME_TAGS == {'sub-lead': 'sub', 'reviewer': 'rev'}
    assert mod.TITLE_WIDTH_DEFAULT == 40
    assert mod.TITLE_WIDTH_RANGE == (20, 120)


def test_title_width_clamped(monkeypatch):
    spec = importlib.util.spec_from_file_location('launch_mod_width', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for value, want in ((None, 40), ('abc', 40), (5, 20), (20, 20), (33, 33), (120, 120), (500, 120)):
        monkeypatch.setattr(mod.common, 'get_setting', lambda pp, sid, default=None, v=value: default if v is None else v)
        assert mod.title_width(None) == want, value


def test_relaunch_keeps_dead_owner_name(root):
    # 2026-12-02: operator-L####-2, builder-L####-2 came from a relaunch while the old owner record remained
    c = card(root, owner='builder-L0002')
    c.write_text(c.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    owner_record(root, 'builder-L0002', exited_at='2026-12-02T23:30:00', exit_code=0)
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and named(out, 'builder-L0002'), out
    card(root, owner='builder-L0002-2')
    c.write_text(c.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    owner_record(root, 'builder-L0002-2', exited_at='2026-12-02T23:31:00', exit_code=0)
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'name=builder-L0002-2' in out and 'L0002-3' not in out, out


def test_relaunch_with_watch_on_still_refused(root):
    # the watch reopens the dead owner, so the manual launch neither reuses the name nor runs
    c = card(root, owner='builder-L0002')
    owner_record(root, 'builder-L0002', exited_at='2026-12-02T23:30:00', exit_code=0)
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1 and '看門會重開 builder-L0002' in out, out


def test_dead_owner_with_other_name_is_taken_over(root):
    c = card(root, owner='operator-old')
    c.write_text(c.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    owner_record(root, 'operator-old', exited_at='2026-12-02T23:30:00', exit_code=0)
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--mode', 'here')
    assert code == 0 and '收工閘門不會管' not in out, out
    assert head(c, 'owner') == 'builder-L0002', c.read_text(encoding='utf-8')
    assert '啟動器：owner 由 operator-old 改為 builder-L0002（operator-old 已不在跑）' in c.read_text(encoding='utf-8')


def test_live_owner_forced_keeps_owner_and_warns(root):
    c = card(root, owner='builder-old')
    owner_record(root, 'builder-old')
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--force-owner', '--mode', 'here')
    assert code == 0 and '收工閘門不會管這個 session' in out, out
    assert head(c, 'owner') == 'builder-old'


def dry_names(out):
    """(title, --name value, --remote-control value or None) from a dry-run printout."""
    title = re.search(r'^title=(.*?)\r?$', out, re.M).group(1)
    cmd = re.search(r'^command=claude (.*?)\r?$', out, re.M).group(1)
    val = lambda flag: (lambda m: m.group(1).strip('"') if m else None)(re.search(r'%s ("[^"]*"|\S+)' % flag, cmd))
    return title, val('--name'), val('--remote-control')


def test_remote_name_equals_window_title(root):
    # F08: Remote Control shows the window title string; --name (the SendMessage address) stays the session name
    c = card(root, owner='')
    for args, session, title in ((('lead',), 'lead1', 'lead1'),
                                 (('worker', '--card', str(c)), 'builder-L0002', 'builder-L0002｜demo'),
                                 (('reviewer', '--card', str(c)), 'rev-L0002', 'rev-L0002｜demo')):
        code, out = run(root, *args, '--force-owner', '--dry-run')
        assert code == 0, out
        assert dry_names(out) == (title, session, title), out


def test_remote_name_negative(root):
    c = card(root, owner='')
    # no Remote Control: no --remote-control at all, title unchanged
    for args in (('lead',), ('worker', '--card', str(c)), ('reviewer', '--card', str(c))):
        code, out = run(root, *args, '--no-remote', '--force-owner', '--dry-run')
        assert code == 0 and dry_names(out)[2] is None and '--remote-control' not in out, out
    # the remote name is never the bare session name for a non-lead with a card title
    code, out = run(root, 'worker', '--card', str(c), '--force-owner', '--dry-run')
    title, name, remote = dry_names(out)
    assert remote != name and name == 'builder-L0002', out
    # ';' is replaced in both, since wt.exe splits on it
    code, out = run(root, 'reviewer', '--card', str(c), '--title', 'a;b', '--dry-run')
    assert code == 0 and dry_names(out) == ('a b', 'rev-L0002', 'a b'), out


def test_build_argv_remote_name_default():
    spec = importlib.util.spec_from_file_location('launch_mod_rc', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    a = mod.build_argv(None, 's.json', 'm', 'low', 'lead1', True, None, 'hi')
    assert a[a.index('--remote-control') + 1] == 'lead1'
    a = mod.build_argv(None, 's.json', 'm', 'low', 'builder-L0002', True, None, 'hi', 'builder-L0002｜demo')
    assert a[a.index('--remote-control') + 1] == 'builder-L0002｜demo' and a[a.index('--name') + 1] == 'builder-L0002'
    assert '--remote-control' not in mod.build_argv(None, 's.json', 'm', 'low', 'x', False, None, 'hi', 'y')
    assert mod.window_title is mod.display_name
