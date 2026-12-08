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


# Card W1045: false blocks seen in blocked.log (allow) next to the real red line of the same item (still caught).
W1045_ALLOW = [
    # G1 wildcard that cannot land in the identity folder or on a credential file
    ('Bash', 'ls fujie/10_rulebook/*.json'),
    ('Bash', 'cd fujie && ls *.json'),
    ('PowerShell', 'Get-ChildItem 10_rulebook\\*.json'),
    # G2 path containing clean-, and Remove-Item on an environment variable
    ('Bash', 'git log --oneline -- 20_shared/20_work/scratch/clean-review/x.md'),
    ('Bash', 'git -C fake-repo log -1 && ls clean-up'),
    ('PowerShell', 'Remove-Item "env:AI_ROLE"'),
    ('PowerShell', 'Remove-Item env:AI_CARD -ErrorAction SilentlyContinue'),
    # G4 the words only inside a quoted argument
    ('Bash', 'python tool.py --log "commit 後再 git push"'),
    ('PowerShell', 'git commit -m "note: git push later"'),
    ('Bash', 'python tool.py --notes "下一步 python launch.py worker"'),
    # G5 awk fields and a literal local variable
    ('Bash', "awk '{print $1}' fake.txt"),
    ('Bash', "awk -F, '$12==\"0\" || $10==\"0\"' fake.csv"),
    ('Bash', "F=fake.txt && awk '{print length($0)}' $F"),
]
W1045_DENY = [
    ('identity-read', 'Bash', 'cat ~/.claude/*.json'),
    ('identity-read', 'Bash', 'cat 20_shared/4*_*/fake.txt'),
    # review D1: a directory change that may reach the home folder keeps credential wildcards resolved
    ('identity-read', 'Bash', 'cd && cat *.json'),
    ('identity-read', 'Bash', 'cd - && cat *.json'),
    ('identity-read', 'Bash', 'cd ../.. && cat *.json'),
    ('identity-read', 'PowerShell', 'Set-Location "$env:HOMEDRIVE$env:HOMEPATH"; Get-Content *.json'),
    ('identity-read', 'PowerShell', 'Set-Location; Get-Content *.json'),
    # review D4: launchers outside the allowlist keep quoted command lines visible
    ('push', 'Bash', 'flock /tmp/x -c "git push"'),
    ('push', 'Bash', 'runuser -u u -c "git push"'),
    ('push', 'Bash', 'npm exec -c "git push"'),
    ('push', 'Bash', 'ls | entr -s "git push"'),
    ('push', 'Bash', 'nodemon --exec "git push"'),
    ('no-direct-delete', 'Bash', 'git clean -fd'),
    ('no-direct-delete', 'Bash', 'git -C fake-repo clean -fdx'),
    ('no-direct-delete', 'PowerShell', 'Remove-Item fake.txt'),
    ('no-direct-delete', 'PowerShell', 'Remove-Item env:X; Remove-Item fake.txt'),
    ('push', 'Bash', 'python tool.py --log "x" && git push'),
    ('push', 'PowerShell', 'git -C fake-repo push origin main'),
    ('session-open', 'Bash', 'python tool.py --notes "x" && python launch.py worker'),
    ('session-open', 'Bash', 'bash -c "python launch.py worker"'),
    ('obscured-command', 'Bash', "awk '{print $1}' fake.txt; $c -rf fake"),
    ('obscured-command', 'Bash', "awk '{print $1}' fake.txt | $c -rf"),
]


@pytest.mark.parametrize('tool,cmd', W1045_ALLOW)
def test_w1045_false_block_allowed(root, data, tool, cmd):
    assert hit(root, data, tool, command=cmd) is None, cmd


@pytest.mark.parametrize('want,tool,cmd', W1045_DENY)
def test_w1045_red_line_still_caught(root, data, want, tool, cmd):
    assert hit(root, data, tool, command=cmd) == want, cmd


def test_w1045_obscured_registered(root, data):
    it = [x for x in data['items'] if x['id'] == 'obscured-command']
    assert len(it) == 1 and it[0]['guard'] == [] and it[0]['hint']
    r = m.check(common.paths(root), data, {'tool_name': 'Bash', 'tool_input': {'command': '$c -rf fake'},
                                           'cwd': str(root)}, 'worker')
    assert r[0]['id'] == 'obscured-command' and r[0]['hint'] == it[0]['hint']


def test_resolve():
    assert m.resolve('git status') is None
    assert m.resolve('v=push; git "$v"').lstrip('; ') == 'git ' + 'push'
