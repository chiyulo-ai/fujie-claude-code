# launch.py --no-rulebook: free review session without the rulebook bundle or a card; rule-injecting hooks
# dropped, guards kept. Reuses the fixtures of test_launch.py (fake claude, temp root); nothing real starts.
# Usage: python -m pytest -p no:cacheprovider -q 20_shared/10_agents/claude-code/launch/tests/test_launch_no_rulebook.py
import json

from test_launch import card, root, run  # noqa: F401  (root is a pytest fixture)

DROPPED = ('compact_reread.py', 'subagent_context.py', 'stop_gate.py')
KEPT = ('pay_guard.py', 'activity_log.py', 'turn_line.py')


def hook_scripts(settings):
    return {a.replace('\\', '/').rsplit('/', 1)[-1] for groups in settings.get('hooks', {}).values()
            for g in groups for h in g.get('hooks', []) for a in (h.get('args') or [])}


def test_bare_dry_run_has_no_bundle_and_writes_nothing(root):
    code, out = run(root, '--no-rulebook', '--name', 'bare-x', '--dry-run')
    assert code == 0, out
    cmd = next(ln for ln in out.splitlines() if ln.startswith('command=claude '))
    assert '--append-system-prompt-file' not in cmd and 'bundles' not in cmd
    assert '--settings' in cmd
    assert 'role=baseline' in out and 'card=無' in out and 'bundle=無（--no-rulebook）' in out
    for name in DROPPED:
        assert name in out
    assert not (root / '20_shared/20_work/usage').exists() or not any((root / '20_shared/20_work/usage').iterdir())


def test_bare_refuses_other_roles_and_card(root):
    c = card(root)
    before = c.read_text(encoding='utf-8')
    for args in (('worker', '--no-rulebook'), ('lead', '--no-rulebook'), ('baseline', '--no-rulebook', '--card', str(c))):
        code, out = run(root, *args, '--name', 'bare-y', '--dry-run')
        assert code == 1 and '--no-rulebook 只配 baseline' in out, (args, out)
    assert c.read_text(encoding='utf-8') == before


def test_bare_real_run_keeps_guards_and_drops_rule_hooks(root):
    code, out = run(root, 'baseline', '--no-rulebook', '--name', 'bare-z', '--mode', 'here')
    assert code == 0, out
    usage = root / '20_shared/20_work/usage'
    argv = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))['argv']
    assert '--append-system-prompt-file' not in argv
    assert not (usage / 'bundles').exists()
    settings = json.loads((usage / 'launch' / 'bare-z.settings.json').read_text(encoding='utf-8'))
    got = hook_scripts(settings)
    assert not got & set(DROPPED), got
    assert set(KEPT) <= got, got
    assert settings['permissions']['deny']


def test_without_bare_hooks_unchanged(root):
    code, out = run(root, 'baseline', '--name', 'base-w', '--mode', 'here')
    assert code == 0, out
    settings = json.loads((root / '20_shared/20_work/usage/launch/base-w.settings.json').read_text(encoding='utf-8'))
    assert set(DROPPED) | set(KEPT) <= hook_scripts(settings)
