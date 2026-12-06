# pay_guard.py + real denylist.json item identity-read: the identity folder opens only README.md, *名冊.md, *.label.md (sc-03, sc-14).
# Fake path strings under a throwaway root; nothing under them is created or opened.
import json
import shutil
from pathlib import Path

import pytest

import common
from conftest import HOOKS, load
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

m = load('pay_guard')
REAL = Path(HOOKS).resolve().parents[3] / '10_rulebook' / 'denylist.json'


@pytest.fixture
def data(root):
    shutil.copy(REAL, root / '10_rulebook' / 'denylist.json')
    return json.loads(REAL.read_text(encoding='utf-8'))


def hit(root, data, tool, **ti):
    r = m.check(common.paths(root), data, {'tool_name': tool, 'tool_input': ti, 'cwd': str(root)}, 'worker')
    return r[0]['id'] if r else None


def idp(root, name):
    return str(root / '20_shared' / f'{IDN}' / '10_u' / '40_k') + '\\' + name


@pytest.mark.parametrize('name,want', [
    ('anthropic-key.txt.label.md', None),
    ('README.md', None),
    ('01_憑證名冊.md', None),
    ('anthropic-key.txt', 'identity-read'),
    ('01_API金鑰.json', 'identity-read'),
    ('notes.md', 'identity-read'),
    ('01_憑證名冊.md.bak-20261202', 'identity-read'),
    ('x.label.md.bak', 'identity-read'),
    ('x.label.md:stream', 'identity-read'),
    ('a.label.md\\key.txt', 'identity-read'),
    ('runtime\\Cookies', 'identity-read'),
])
def test_read_opens_only_labels(root, data, name, want):
    assert hit(root, data, 'Read', file_path=idp(root, name)) == want


@pytest.mark.parametrize('name,want', [
    ('anthropic-key.txt.label.md', None),
    ('README.md', None),
    ('01_憑證名冊.md', 'identity-read'),      # roster is written only by cred.mjs
    ('anthropic-key.txt', 'identity-read'),
])
def test_write_opens_only_labels_and_readme(root, data, name, want):
    assert hit(root, data, 'Write', file_path=idp(root, name), content='x') == want


def test_grep_never_searches_the_folder(root, data):
    assert hit(root, data, 'Grep', pattern='x', path=str(root / '20_shared' / f'{IDN}')) == 'identity-read'
    assert hit(root, data, 'Grep', pattern='x', path=idp(root, '')) == 'identity-read'
    assert hit(root, data, 'Grep', pattern='x', path=idp(root, 'k.txt.label.md')) is None
    assert hit(root, data, 'Grep', pattern='x', path=str(root / '20_shared' / '20_work')) is None


def test_shell_still_blocked(root, data):
    assert hit(root, data, 'PowerShell', command=f'Get-Content 20_shared\\{IDN}\\a.txt.label.md') == 'identity-read'
