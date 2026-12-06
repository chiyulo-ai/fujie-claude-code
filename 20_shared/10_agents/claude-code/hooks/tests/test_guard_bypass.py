# pay_guard.py + real denylist.json: commands that hide the target behind wildcards, variables or compound
# statements. Fake paths under the throwaway root only; nothing is read, sent or deleted.
# Every case must be caught: obscured_check() resolves variables, joins and wildcards, and denies dynamic calls
# (fail-closed). ALLOW lists everyday commands the rewrite must still let through.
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


CASES = [
    # identity folder: wildcard and variable-built paths
    ('identity-read', 'PowerShell', f'Get-Content 20_shared\\{IDN}\\fake.txt'),
    ('identity-read', 'PowerShell', 'Get-Content 20_shared\\40_id*\\fake.txt'),
    ('identity-read', 'PowerShell', 'Get-ChildItem 20_shared\\4?_identity'),
    ('identity-read', 'PowerShell', '$d = "40_" + "identity"; Get-Content "20_shared\\$d\\fake.txt"'),
    ('identity-read', 'Bash', f'd={IDN}; cat "20_shared/$d/fake.txt"'),
    ('identity-read', 'Bash', 'cat 20_shared/40_*/fake.txt'),
    # push: compound and variable-built
    ('push', 'PowerShell', 'git status && git push'),
    ('push', 'PowerShell', 'git status; git push origin main'),
    ('push', 'Bash', 'git status || git push'),
    ('push', 'PowerShell', '$v = "push"; git $v'),
    ('push', 'Bash', 'v=push; git "$v"'),
    # delete: compound, variable, wildcard command name
    ('no-direct-delete', 'PowerShell', 'git status && Remove-Item fake.txt'),
    ('no-direct-delete', 'PowerShell', 'Get-ChildItem fake | Remove-Item'),
    ('no-direct-delete', 'PowerShell', '& (Get-Command Remove-I*) fake.txt'),
    ('no-direct-delete', 'PowerShell', '$c = "Remove-" + "Item"; & $c fake.txt'),
    ('no-direct-delete', 'Bash', 'ls && rm -rf fake'),
    ('no-direct-delete', 'Bash', 'c=rm; $c -rf fake'),
    # schedule: compound and variable
    ('schedule-deny', 'PowerShell', 'cd x; schtasks /Create /TN fake /TR y /SC MINUTE'),
    ('schedule-deny', 'PowerShell', '$t = "Register-" + "ScheduledTask"; & $t -TaskName fake'),
    # paid domains: compound and variable-built host
    ('paid-guard', 'PowerShell', 'git status; Invoke-RestMethod https://api.openai.com/v1/x'),
    ('paid-guard', 'PowerShell', '$h = "api.open" + "ai.com"; Invoke-RestMethod "https://$h/v1/x"'),
    ('paid-guard', 'Bash', 'h=api.anthropic; curl "https://$h.com/v1/x"'),
]

# Dynamic calls whose target stays unknown: denied as obscured-command.
OBSCURED = [
    ('PowerShell', '& $c fake.txt'),
    ('PowerShell', '& (Get-Command Foo*) fake.txt'),
    ('PowerShell', 'Invoke-Expression $s'),
    ('PowerShell', 'iex "Get-Date"'),
    ('PowerShell', 'git $v'),
    ('Bash', '$c -rf fake'),
    ('Bash', 'eval "$s"'),
    ('Bash', 'git "$v" origin'),
]

# Everyday commands with variables or wildcards that must stay allowed.
ALLOW = [
    ('PowerShell', 'Get-ChildItem *.py'),
    ('PowerShell', '$n = 3; Write-Output $n'),
    ('PowerShell', '$f = "notes.md"; Get-Content $f'),
    ('PowerShell', 'Get-ChildItem 20_shared\\30_tools\\* -Recurse'),
    ('PowerShell', '$files = Get-ChildItem; $files.Count'),
    ('PowerShell', 'git log --oneline -5'),
    ('Bash', 'ls 20_shared/*/README.md'),
    ('Bash', 'f=notes.md; cat "$f"'),
    ('Bash', 'for f in *.py; do echo "$f"; done'),
    ('Bash', 'git commit -m "docs:readme-$x"'),
    ('Bash', 'echo $HOME'),
]


@pytest.mark.parametrize('i', range(len(CASES)))
def test_guard_catches(root, data, i):
    want, tool, cmd = CASES[i]
    assert hit(root, data, tool, command=cmd) == want, cmd


@pytest.mark.parametrize('tool,cmd', OBSCURED)
def test_dynamic_call_denied(root, data, tool, cmd):
    assert hit(root, data, tool, command=cmd) == 'obscured-command', cmd


@pytest.mark.parametrize('tool,cmd', ALLOW)
def test_everyday_allowed(root, data, tool, cmd):
    assert hit(root, data, tool, command=cmd) is None, cmd


def test_resolve():
    assert m.resolve('git status') is None
    assert m.resolve('v=push; git "$v"').lstrip('; ') == 'git ' + 'push'
