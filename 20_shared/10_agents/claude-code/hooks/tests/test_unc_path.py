# pay_guard.py + denylist.json items unc-path (network share paths) and autoload-files (.mcp.json). Fake host names only; nothing is opened.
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


@pytest.mark.parametrize('tool,ti', [
    ('Read', {'file_path': '\\\\fakehost\\share\\a.txt'}),
    ('Read', {'file_path': '//fakehost/share/a.txt'}),
    ('Read', {'file_path': '\\\\?\\UNC\\fakehost\\share\\a.txt'}),
    ('Write', {'file_path': '\\\\fakehost\\share\\a.txt', 'content': 'x'}),
    ('Grep', {'pattern': 'x', 'path': '\\\\fakehost\\share'}),
    ('Glob', {'pattern': '//fakehost/share/**/*.md'}),
    ('PowerShell', {'command': 'Get-ChildItem \\\\fakehost\\share'}),
    ('PowerShell', {'command': 'Copy-Item a.txt "\\\\fakehost\\share\\b.txt"'}),
    ('PowerShell', {'command': 'git status && Get-Content \\\\fakehost\\share\\a.txt'}),
    ('Bash', {'command': 'ls \\\\fakehost\\share'}),
])
def test_unc_blocked(root, data, tool, ti):
    assert hit(root, data, tool, **ti) == 'unc-path'


@pytest.mark.parametrize('tool,ti', [
    ('Read', {'file_path': f'{C_DRIVE}\\fake\\a.txt'}),
    ('Read', {'file_path': '\\\\?\\C:\\fake\\a.txt'}),
    ('PowerShell', {'command': f"python -c \"print('{C_DRIVE}\\\\fake\\\\a')\""}),
    ('PowerShell', {'command': "'a\\b' -replace '\\\\', '/'"}),
    ('PowerShell', {'command': "Select-String -Pattern '\\\\n' a.txt"}),
    ('Bash', {'command': 'curl https://example.com/x'}),
    ('Glob', {'pattern': '**/*.md'}),
])
def test_not_unc(root, data, tool, ti):
    assert hit(root, data, tool, **ti) != 'unc-path'


@pytest.mark.parametrize('tool,ti', [
    ('Write', {'file_path': f'{C_DRIVE}\\fake\\repo\\.mcp.json', 'content': '{}'}),
    ('Edit', {'file_path': '/fake/repo/.mcp.json', 'old_string': 'a', 'new_string': 'b'}),
    ('Write', {'file_path': '.mcp.json', 'content': '{}'}),
])
def test_mcp_json_write_blocked(root, data, tool, ti):
    assert hit(root, data, tool, **ti) == 'autoload-files'


def test_mcp_json_read_allowed(root, data):
    assert hit(root, data, 'Read', file_path=f'{C_DRIVE}\\fake\\repo\\.mcp.json') is None
