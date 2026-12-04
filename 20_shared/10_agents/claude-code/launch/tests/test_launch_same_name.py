# launch.py same_name_guard (card L####): a second launch under a name whose process still runs is refused.
# Reuses the fixtures of test_launch.py (fake claude, temp root); nothing real is started.
from test_launch import card, owner_record, root, run  # noqa: F401  (root is a pytest fixture)


def test_same_name_alive_refuses_and_writes_nothing(root):
    # 2026-11-29: owner == session (set by handoff.py start), so owner_guard passed and 3 lead<N> ran
    c = card(root, owner='lead40')
    owner_record(root, 'lead40', started_at='2026-11-29T11:35:30')
    before = c.read_text(encoding='utf-8')
    code, out = run(root, 'lead', '--card', str(c), '--name', 'lead40', '--no-remote', '--mode', 'here')
    assert code == 1 and '同名 session lead40 還在跑' in out and '11:35:30' in out, out
    assert c.read_text(encoding='utf-8') == before and not (root / 'fake-claude.json').exists()
    assert not (root / '20_shared/20_work/usage/bundles').exists()


def test_same_name_refused_even_with_force_owner(root):
    c = card(root, owner='lead40')
    owner_record(root, 'lead40')
    code, out = run(root, 'lead', '--card', str(c), '--name', 'lead40', '--no-remote', '--force-owner', '--dry-run')
    assert code == 1 and '同名 session lead40 還在跑' in out, out


def test_same_name_dead_relaunches_as_before(root):
    # the watch restarts a dead session under its old name (with --resume): must still pass
    c = card(root, owner='lead40')
    owner_record(root, 'lead40', exited_at='2026-11-29T11:40:00', exit_code=0)
    code, out = run(root, 'lead', '--card', str(c), '--name', 'lead40', '--resume', 'abc', '--no-remote', '--dry-run')
    assert code == 0 and 'name=lead40' in out and '還在跑' not in out, out
