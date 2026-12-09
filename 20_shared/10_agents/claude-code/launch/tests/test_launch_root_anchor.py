# launch.py root_anchor: protected-path deny rules are anchored to the repo root (${AI_ROOT_ANCHOR}), so a nested
# copy of the rulebook elsewhere (e.g. a project folder) is not blocked, while the root's own rulebook still is.
# Usage: python -m pytest -p no:cacheprovider -q 20_shared/10_agents/claude-code/launch/tests/test_launch_root_anchor.py
import importlib.util
import json
from pathlib import Path

from test_launch import root, run  # noqa: F401  (root is a pytest fixture)

_spec = importlib.util.spec_from_file_location('launch_ut', Path(__file__).resolve().parents[1] / 'launch.py')
launch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launch)


def test_root_anchor_forms():
    assert launch.root_anchor('D:/repo') == '//d/repo'
    assert launch.root_anchor('/home/u/repo') == '//home/u/repo'


def test_settings_have_no_unresolved_anchor(root):
    code, out = run(root, 'worker', '--name', 'anchor-w', '--mode', 'here')
    assert code == 0, out
    settings = json.loads((root / '20_shared/20_work/usage/launch/anchor-w.settings.json').read_text(encoding='utf-8'))
    deny = settings['permissions']['deny']
    assert not any('${AI_ROOT_ANCHOR}' in d for d in deny)
    want = 'Edit(%s/10_rulebook/60_roles/**)' % launch.root_anchor(root.as_posix())
    assert want in deny and 'Edit(**/10_rulebook/60_roles/**)' not in deny
