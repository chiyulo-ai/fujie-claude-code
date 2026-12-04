# pay_guard.py shell tokens (card L####): regex guards skip words in text positions; real commands stay blocked.
# Samples marked "log" are false positives from 20_shared/20_work/usage/blocked.log (user paths replaced by u).
import json
import shutil
from pathlib import Path

import pytest

import common
from conftest import HOOKS, load

m = load('pay_guard')
REAL = Path(HOOKS).resolve().parents[3] / '10_rulebook' / 'denylist.json'


@pytest.fixture
def data(root):
    shutil.copy(REAL, root / '10_rulebook' / 'denylist.json')
    return json.loads(REAL.read_text(encoding='utf-8'))


def hit(root, data, role, tool, cmd):
    r = m.check(common.paths(root), data, {'tool_name': tool, 'tool_input': {'command': cmd}, 'cwd': str(root)}, role)
    return r[0]['id'] if r else None


# log: blocked before card L####, allowed now. (role, tool, command, rule that used to block)
ALLOW = [
    ('worker', 'PowerShell', 'python 20_shared\\30_tools\\cli\\card\\card.py state L0369 --now "補件 01:45：git push 放行 my-site 兩庫" --apply', 'push'),
    ('sub-lead', 'PowerShell', 'Test-Path 30_workspace\\30_projects\\40_brand\\my-site\\sample.txt && python 20_shared\\30_tools\\cli\\card\\card.py do L0335 --waiting "使用者回 01:09 問題 Q1–Q5" --log "已整理 20_shared/40_identity/" --apply', 'identity-read'),
    ('reviewer', 'PowerShell', 'cd C:\\repo && git blame -L 195,195 20_shared/20_work/cards/L0001_lead.md; git diff --stat HEAD -- 20_shared/20_work/cards/L0001_lead.md; git log --oneline -1 --format=\'%h %ci %s\' -- 20_shared/40_identity/.gitignore', 'identity-read'),
    ('reviewer', 'PowerShell', 'python 20_shared\\10_agents\\claude-code\\launch\\launch.py worker --card L0021 --type builder --dry-run', 'session-open'),
    ('reviewer', 'PowerShell', 'python 20_shared\\10_agents\\claude-code\\launch\\launch.py lead --name x --dry-run 2>&1 | Select-Object -First 12', 'session-open'),
    ('worker', 'PowerShell', 'python 20_shared/10_agents/claude-code/launch/launch.py --help', 'session-open'),
    ('worker', 'PowerShell', 'python launch\\launch.py --help 2>&1 | Select-Object -First 40', 'session-open'),
    ('reviewer', 'PowerShell', "python -I C:\\repo\\20_shared\\20_work\\scratch\\guard-regex-v2\\compare.py 2>&1 | Select-String -Pattern 'alias|git-clean|LEAK|rc|HEAD=True patched=False' | Select-Object -First 30; \"rc=$LASTEXITCODE\"", 'no-direct-delete'),
    ('worker', 'Bash', "cd /c/repo; grep -n 'bgit' 10_rulebook/denylist.json | cut -c1-60; grep -n '\"git clean \\*\"' 10_rulebook/denylist.json | cut -c1-40", 'no-direct-delete'),
    ('reviewer', 'PowerShell', "python 20_shared\\30_tools\\cli\\check\\check.py 2>&1 | Select-String 'FAIL' | Select-Object -First 15; Select-String -Path .gitleaks.toml -Pattern 'usage|api-credit|paths' | Select-Object -First 8", 'paid-guard'),
    ('worker', 'Bash', 'grep -n "api-credit\\|anthropic-key\\|40_API" /home/u/.claude/projects/C--AI/x/tool-results/bcaqtxbea.txt | cut -c1-400', 'paid-guard'),
    ('worker', 'PowerShell', "Select-String -Path C:\\Users\\u\\.claude\\projects\\C--AI\\x\\tool-results\\t.txt -Pattern 'settings\\.json|\\\\tests\\\\|90_trash' -NotMatch | ForEach-Object { $_.Line.Substring(0, [Math]::Min(200, $_.Line.Length)) }", 'unc-path'),
    ('reviewer', 'PowerShell', "Get-ChildItem 20_shared\\20_work\\scratch\\20261130\\lead47\\ab -Recurse -File | Where-Object { $_.FullName -notmatch '\\\\wt\\\\' } | Select-Object FullName,Length; git log --oneline -5", 'unc-path'),
    ('sub-lead', 'PowerShell', "cd C:\\repo\\30_workspace\\30_projects\\90_lab\\games\\fog-isle; Get-ChildItem -Recurse android -File | ?{$_.FullName -notmatch '\\\\(build|\\.gradle)\\\\'} | select -expand FullName; git status --short .", 'unc-path'),
    ('worker', 'Bash', "rg -n -l 'legacy[/\\\\]|legacy\\.' 10_rulebook 20_shared/30_tools --glob '!80_library/**' | head -40; echo ---; rg -n 'legacy' 20_shared/30_tools | cut -c1-200 | head -30", 'unc-path'),
    ('worker', 'Bash', 'cd /c/repo && grep -n "Register-ScheduledTask\\|schtasks\\|^#" 20_shared/30_tools/cli/check/check.py', 'schedule-deny'),
    ('worker', 'Bash', 'git commit -q -m "card:L0038-p3.patch 備好（New-Service、sc create、schtasks /Create）"', 'schedule-deny'),
]


@pytest.mark.parametrize('role,tool,cmd,old', ALLOW)
def test_text_positions_pass(root, data, role, tool, cmd, old):
    assert hit(root, data, role, tool, cmd) is None


@pytest.mark.parametrize('role,tool,cmd,old', ALLOW)
def test_samples_hit_the_raw_regex(data, role, tool, cmd, old):
    # The raw text still matches the old rule: the pass above comes from the token view, not a rule change.
    regs = [g['regex'] for it in data['items'] if it['id'] == old for g in it['guard']
            if tool in g.get('tools', []) and g.get('field', 'command') == 'command' and g.get('regex')]
    assert any(m.re.search(r, cmd) for r in regs)


@pytest.mark.parametrize('tool,cmd,want', [
    # push
    ('PowerShell', 'python card.py do L1 --log "改好" && git push origin main', 'push'),
    ('Bash', 'git commit -m "fix: push later" && git push', 'push'),
    ('PowerShell', 'Select-String -Pattern push a.txt; git -C repo push', 'push'),
    ('Bash', 'python -c "import os; os.system(\'git push\')"', 'push'),
    ('PowerShell', 'pwsh -Command "git commit -m x; git push"', 'push'),
    ('Bash', 'python card.py do L1 --log "git push', 'push'),
    # paid
    ('Bash', 'curl https://api.openai.com/v1/chat/completions -d "{}"', 'paid-guard'),
    ('PowerShell', 'python card.py do L1 --log "x"; Invoke-RestMethod https://api.anthropic.com/v1/messages', 'paid-guard'),
    ('Bash', 'grep -n token 20_shared/20_work/usage/api-credit/log.txt', 'paid-guard'),
    ('PowerShell', 'python brainstorm.py --apply --provider x', 'paid-guard'),
    ('Bash', 'git commit -m "$(curl -s https://api.deepseek.com/x)"', 'paid-guard'),
    # secret read
    ('PowerShell', 'Get-Content 20_shared\\40_identity\\github.key', 'identity-read'),
    ('Bash', 'cat 20_shared/40_identity/*.key', 'identity-read'),
    ('Bash', 'git log -p -- 20_shared/40_identity/', 'identity-read'),
    ('PowerShell', 'Get-Content 20_shared\\40_identity\\..\\40_identity\\a.key', 'identity-read'),
    ('PowerShell', 'python card.py do L1 --log x; Get-Content 20_shared/40_identity/a.key', 'identity-read'),
    ('Bash', 'grep -r token 20_shared/40_identity/a.key', 'identity-read'),
    # session-open: --inner runs before --dry-run; a dry run piped into a real launch still runs it
    ('PowerShell', 'python 20_shared\\10_agents\\claude-code\\launch\\launch.py worker --inner --dry-run', 'session-open'),
    ('PowerShell', 'python launch.py lead --dry-run; python launch.py lead', 'session-open'),
    # unc: a real UNC path outside quotes, or a quoted one without a regex bar
    ('PowerShell', 'Get-ChildItem \\\\server\\share', 'unc-path'),
    ('PowerShell', "Copy-Item a.txt '\\\\server\\share\\a.txt'", 'unc-path'),
    # delete outside text positions
    ('PowerShell', 'git commit -m "x"; Remove-Item a.txt', 'no-direct-delete'),
    ('Bash', 'rg -n x a.txt && rm -rf build', 'no-direct-delete'),
    ('Bash', 'grep -r -n token . && git clean -fd', 'no-direct-delete'),
    # identity: a label file read through the shell stays blocked; only .gitignore passes (a4-F14)
    ('PowerShell', 'Get-Content 20_shared\\40_identity\\a.txt.label.md', 'identity-read'),
    # review L####: a path after a flag or operator is never taken for text
    ('Bash', 'cat -- -match 20_shared/40_identity/a.key', 'identity-read'),
    ('PowerShell', "Get-Content -match '20_shared\\40_identity\\a.key'", 'identity-read'),
    ('Bash', 'grep --color x 20_shared/40_identity/a.key', 'identity-read'),
    ('Bash', 'grep --color "x" 20_shared/40_identity/a.key', 'identity-read'),
    ('Bash', 'grep --unknown-flag "x" 20_shared/40_identity/a.key', 'identity-read'),
    ('PowerShell', 'Select-String -Simple x 20_shared\\40_identity\\a.key', 'identity-read'),
    ('PowerShell', "Select-String -Simple 'x' 20_shared\\40_identity\\a.key", 'identity-read'),
    ('PowerShell', "Select-String -Pa '20_shared\\40_identity\\a.key' x", 'identity-read'),
    ('Bash', 'git show -m HEAD:20_shared/40_identity/a.key', 'identity-read'),
    ('Bash', 'git log -m -- 20_shared/40_identity/a.key', 'identity-read'),
    ('Bash', 'git -C . show -m HEAD:20_shared/40_identity/a.key', 'identity-read'),
    ('PowerShell', 'Select-String -Simple x \\\\server\\share\\a.txt', 'unc-path'),
    ('PowerShell', "Get-Item -match '\\\\server\\share\\a.txt'", 'unc-path'),
    # review L#### round 2: -- ends options; clustered short flags; positive filters; other card.py; own list
    ('Bash', 'grep -- -e 20_shared/40_identity/k.txt', 'identity-read'),
    ('Bash', 'rg -- -e 20_shared/40_identity/k.txt', 'identity-read'),
    ('Bash', 'grep -rn -- -e 20_shared/40_identity', 'identity-read'),
    ('Bash', 'grep -- "x" -e 20_shared/40_identity/k.txt', 'identity-read'),
    ('Bash', 'grep -rnf "20_shared/40_identity/k.txt" x', 'identity-read'),
    ('Bash', 'rg -nf "20_shared/40_identity/k.txt" x', 'identity-read'),
    ('Bash', 'grep -f "20_shared/40_identity/k.txt" x', 'identity-read'),
    ('Bash', 'grep --file="20_shared/40_identity/k.txt" x', 'identity-read'),
    ('PowerShell', "Get-ChildItem 20_shared -Recurse | Where-Object { $_.FullName -match '40_identity' } | Get-Content",
     'identity-read'),
    ('PowerShell', "Get-ChildItem 20_shared -Recurse | Where-Object FullName -like '*40_identity*' | Get-Content",
     'identity-read'),
    ('PowerShell', "Get-ChildItem -Recurse | ? FullName -cmatch '40_identity' | Get-Content", 'identity-read'),
    ('Bash', 'python x/card.py do L1 --log "20_shared/40_identity/k.txt"', 'identity-read'),
    ('Bash', 'python card.py do L1 --log "$(cat 20_shared/40_identity/k.txt)"', 'identity-read'),
    ('PowerShell', 'python card.py do L1 --log "$(Get-Content 20_shared\\40_identity\\k.txt)"', 'identity-read'),
    ('PowerShell', 'python card.py do L1 --log (Get-Content 20_shared\\40_identity\\k.txt)', 'identity-read'),
    ('Bash', 'git commit -m "`cat 20_shared/40_identity/k.txt`"', 'identity-read'),
    ('Bash', 'git commit -F 20_shared/40_identity/k.txt', 'identity-read'),
    ('Bash', 'git commit -m x -- -m 20_shared/40_identity/k.txt', 'identity-read'),
    ('Bash', 'findstr /g:20_shared/40_identity/k.txt "x" a.txt', 'identity-read'),
    ('PowerShell', "Select-String -Pattern 'x' -- '20_shared\\40_identity\\k.txt'", 'identity-read'),
    ('PowerShell', "Select-String 'x' -Path '20_shared\\40_identity\\k.txt'", 'identity-read'),
    ('PowerShell', "$p = '20_shared\\40_identity\\k.txt'; $p -notmatch 'x'; Get-Content $p", 'identity-read'),
    ('Bash', 'grep "x" f <20_shared/40_identity/k.txt', 'identity-read'),
    ('Bash', 'python card.py do L1 --log x <<EOF\n20_shared/40_identity/k.txt\nEOF', 'identity-read'),
    # review L#### nit: -not / ! before a negative operator makes it positive (double negation)
    ('PowerShell', "Get-ChildItem 20_shared -Recurse | Where-Object { -not ($_.FullName -notmatch '40_identity') } "
                   "| Get-Content", 'identity-read'),
    ('PowerShell', "Get-ChildItem -Recurse | Where-Object { !($_.FullName -notlike '*40_identity*') } | Get-Content",
     'identity-read'),
    ('PowerShell', "Get-ChildItem -Recurse | ? { -NOT $_.FullName -cnotmatch '40_identity' } | Get-Content",
     'identity-read'),
    ('PowerShell', "Get-ChildItem -Recurse | % { if (! ($_.FullName -inotlike '*40_identity*')) { Get-Content $_ } }",
     'identity-read'),
])
def test_real_commands_still_blocked(root, data, tool, cmd, want):
    role = 'worker' if want == 'session-open' else 'lead'
    assert hit(root, data, role, tool, cmd) == want


@pytest.mark.parametrize('tool,cmd', [
    ('Bash', 'echo "a'),
    ('Bash', 'cat <<EOF\nx'),
    ('Bash', 'echo $(id)'),
    ('Bash', 'echo `id`'),
    ('Bash', 'diff <(ls a) b'),
    ('PowerShell', 'python card.py --% do L1'),
    ('PowerShell', 'python card.py @a'),
    ('PowerShell', "Write-Output 'a"),
])
def test_lex_refuses_what_it_cannot_split(tool, cmd):
    assert m.lex(cmd, tool) is None


# a4-F02 class 2: escaped paths in regex literals of a PowerShell filter; and the case test_pay_guard.py flips.
@pytest.mark.parametrize('tool,cmd', [
    ('PowerShell', "$root='C:\\repo\\30_workspace'; $ex='\\\\(node_modules|dist)\\\\'; "
                   "Get-ChildItem $root -Recurse | Where-Object { $_.FullName -notmatch $ex }"),
    ('PowerShell', "Get-ChildItem -Recurse | Where-Object FullName -notmatch '\\\\.git\\\\'"),
    ('PowerShell', "Get-ChildItem -Recurse | ? FullName -notlike '*\\\\node_modules\\\\*'"),
    ('PowerShell', "$f = Get-ChildItem; $f | % { if ($_.FullName -notmatch '\\\\.git\\\\') { 1 } }"),
    ('PowerShell', 'cd x; python card.py do L1 --log "git clean 說明"'),
])
def test_escaped_paths_pass(root, data, tool, cmd):
    assert hit(root, data, 'lead', tool, cmd) is None


def test_match_operator_only_in_powershell():
    assert m.ShellView("cat -match 'x'", 'Bash').base == []
    assert [w.value for w in m.ShellView("$a -notmatch 'x'", 'PowerShell').base] == ['x']
    assert m.ShellView("$a -match 'x'", 'PowerShell').base == []


def test_sls_param_prefix():
    assert m.sls_param('-simple') == '-simplematch'
    assert m.sls_param('-pa') is None   # -path, -pattern: ambiguous
    assert m.sls_param('-patt') == '-pattern'


@pytest.mark.parametrize('cmd,words', [
    ('grep -n "a b" f', ['a b']),
    ('grep -n a f', []),
    ('grep -e x f', ['x']),
    ('grep --color "x" f', ['x']),
    ('grep --unknown "x" f', []),
    ('rg -g "*.py" "x" f', ['x']),
    ('git commit -m "x"', ['x']),
    ('git show -m x', []),
    ('git -C r commit -m "x"', ['x']),
    ('grep -- -e f', []),
    ('grep -- "x" f', ['x']),
    ('grep -rne "x" f', ['x']),
    ('grep -rnex f', ['-rnex']),
    ('grep -rnf p "x" f', []),
    ('grep -A3 "x" f', ['x']),
    ('grep -A 3 "x" f', ['x']),
    ('python card.py do L1 --log "x"', ['x']),
    ('python t/card.py do L1 --log "x"', []),
])
def test_text_words(cmd, words):
    assert [w.value for w in m.ShellView(cmd, 'Bash').base] == words


def test_lex_words_and_segments():
    segs = m.lex('python card.py do L1 --log "a; b" && git status', 'PowerShell')
    assert [[w.value for w in s] for s in segs] == [['python', 'card.py', 'do', 'L1', '--log', 'a; b'], ['git', 'status']]
    assert segs[0][5].quoted and not segs[0][5].bare


def test_view_masks_only_text():
    cmd = 'python card.py do L1 --log "git push" --apply; git status'
    assert m.ShellView(cmd, 'PowerShell').view('push') == 'python card.py do L1 --log "" --apply; git status'


def test_exec_words_keep_raw():
    cmd = 'bash -c "python card.py do L1 --log \'git push\'"'
    assert m.ShellView(cmd, 'Bash').view('push') == cmd


def test_fixed_values():
    # te-06: hard-coded tables compared item by item.
    assert m.SHELL_TOOLS == ('Bash', 'PowerShell')
    assert m.TEXT_FLAGS['git'] == {'-m', '--message'}
    assert m.IDENTITY_META == ('.gitignore',)
    assert m.SESSION_TARGETS == ('launch.py', 'session_stop.py', 'claude')
    assert m.PS_MATCH_OPS == {'-notmatch', '-inotmatch', '-cnotmatch', '-notlike', '-inotlike', '-cnotlike'}
    assert m.TEXT_SCRIPTS.match('card.py') and m.TEXT_SCRIPTS.match('C:\\repo\\20_shared\\30_tools\\cli\\card\\card.py')
    assert m.TEXT_SCRIPTS.match('20_shared/30_tools/cli/handoff/handoff.py') and not m.TEXT_SCRIPTS.match('x/card.py')
    assert {'bash', 'sh', 'pwsh', 'powershell', 'cmd', 'iex', 'invoke-expression', 'eval', 'start-process',
            'xargs', 'ssh', 'sudo', 'schtasks', 'add-type'} <= m.EXEC_WORDS
    assert m.GREP_CMDS == {'grep', 'egrep', 'fgrep', 'rg', 'findstr'}
    assert m.SLS_CMDS == {'select-string', 'sls'}
    assert m.GIT_MESSAGE_SUBS == {'commit', 'tag', 'merge', 'stash', 'notes'}
    assert m.GIT_VALUE_OPTS == {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--super-prefix',
                                '--config-env'}
    assert m.PS_WHERE == {'where-object', 'where', '?'}
    assert m.SLS_VALUE_PARAMS == {'-pattern', '-path', '-literalpath', '-inputobject', '-include', '-exclude',
                                  '-encoding', '-context', '-culture'}
    assert m.GREP_VALUE_FLAGS == {'-A', '-B', '-C', '-m', '-d', '-D'}
    assert '--color' in m.LONG_SWITCHES and '--color' not in m.LONG_VALUE_FLAGS
