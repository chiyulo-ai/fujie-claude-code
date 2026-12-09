# pay_guard.py: runs against the real 10_rulebook\denylist.json copied into a throwaway root.
import json
import shutil
from pathlib import Path

import pytest

import common
from conftest import HOOKS, call_main, load, make_card, run_script
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

m = load('pay_guard')
REAL = Path(HOOKS).resolve().parents[3] / '10_rulebook' / 'denylist.json'


@pytest.fixture
def data(root):
    shutil.copy(REAL, root / '10_rulebook' / 'denylist.json')
    return json.loads(REAL.read_text(encoding='utf-8'))


def hit(root, data, role, tool, **ti):
    r = m.check(common.paths(root), data, {'tool_name': tool, 'tool_input': ti, 'cwd': str(root)}, role)
    return r[0]['id'] if r else None


@pytest.mark.parametrize('tool,cmd,want', [
    ('PowerShell', 'git push origin main', 'push'),
    ('Bash', 'cd x && git -C repo push', 'push'),
    ('PowerShell', 'git stash push -m wip', None),
    ('PowerShell', 'gh pr create --fill', 'push'),
    ('PowerShell', 'schtasks /Create /TN x /TR y /SC MINUTE', 'schedule-deny'),
    ('PowerShell', 'Register-ScheduledTask -TaskName x', 'schedule-deny'),
    ('PowerShell', 'Get-ScheduledTask -TaskName x', None),
    ('Bash', 'crontab -l', None),
    ('Bash', 'curl https://api.openai.com/v1/chat/completions -H "Authorization: Bearer x"', 'paid-guard'),
    ('PowerShell', 'Invoke-RestMethod https://api.deepseek.com/chat', 'paid-guard'),
    ('PowerShell', 'claude -p "hi"', 'no-print-mode'),
    ('PowerShell', 'claude --version', None),
    ('PowerShell', 'Remove-Item x.txt', 'no-direct-delete'),
    ('PowerShell', 'cd a; rm -Recurse b', 'no-direct-delete'),
    ('PowerShell', 'pwsh -File Remove-SafeItem.ps1 -Path x', None),
    ('Bash', 'rm -rf build', 'no-direct-delete'),
    ('Bash', 'rm notes.tmp', None),
    ('PowerShell', 'git clean -fd', 'no-direct-delete'),
    ('PowerShell', 'git reset --hard HEAD~1', 'no-direct-delete'),
    ('PowerShell', 'git -C repo clean -fd', 'no-direct-delete'),
    ('Bash', 'git --no-pager rm -rf x', 'no-direct-delete'),
    ('PowerShell', 'del x', 'no-direct-delete'),
    ('Bash', 'git --git-dir x clean -fd', 'no-direct-delete'),
    ('PowerShell', 'git --work-tree x reset --hard', 'no-direct-delete'),
    ('PowerShell', 'git.exe clean -fd', 'no-direct-delete'),
    ('PowerShell', 'git -C "my repo" clean -fd', 'no-direct-delete'),
    ('Bash', f'git --work-tree \'{C_DRIVE}/a b\' reset --hard', 'no-direct-delete'),
    ('PowerShell', f'git --git-dir="{C_DRIVE}/x y/.git" -c core.a=1 --no-pager clean -xdf', 'no-direct-delete'),
    ('Bash', 'git -C \'a b\' -c \'user.name=A B\' rm -r x', 'no-direct-delete'),
    ('PowerShell', f'& "{C_DRIVE}\\Program Files\\Git\\cmd\\git.exe" -C "{D_DRIVE}\\w s" reset --hard', 'no-direct-delete'),
    ('PowerShell', 'GIT -C Repo CLEAN -FD', 'no-direct-delete'),
    ('PowerShell', 'git status; git -C "a b" clean -fd', 'no-direct-delete'),
    ('Bash', 'git fetch && git --work-tree "x y" reset --hard origin/main', 'no-direct-delete'),
    ('Bash', 'git -C ~/a\\ b clean -fd', 'no-direct-delete'),
    ('PowerShell', 'git -C (Join-Path $a b) clean -fd', 'no-direct-delete'),
    ('Bash', 'git -C "$(dirname "$f")" reset --hard', 'no-direct-delete'),
    ('PowerShell', 'git.cmd clean -fd', 'no-direct-delete'),
    ('PowerShell', 'git -c alias.wipe=\'clean -fd\' wipe', 'no-direct-delete'),
    ('Bash', 'git -C repo -c "alias.nuke=reset --hard" nuke', 'no-direct-delete'),
    ('Bash', 'git -c alias.x=\'!rm -rf .\' x', 'no-direct-delete'),
    ('Bash', 'git-clean -fd', 'no-direct-delete'),
    ('PowerShell', 'git-rm -r x', 'no-direct-delete'),
    ('PowerShell', 'git -c alias.st=status st', None),
    ('PowerShell', 'python card.py do L0001 --next "git add 只加自己的檔" --log "見 usage/clean-review/lead22.md" --apply', None),
    ('PowerShell', 'python card.py do L0148 --log "git add 後 clean 掉暫存" --apply', None),
    ('Bash', 'git config alias.wipe \'clean -fd\'; git wipe', 'no-direct-delete'),
    ('Bash', 'git lfs clean x', 'no-direct-delete'),
    ('PowerShell', 'python 20_shared\\30_tools\\cli\\card\\card.py do L1 --log \'git rm -r 的說明\' --apply', None),
    ('Bash', 'python3 -I 20_shared/30_tools/cli/handoff/handoff.py --note "reset --hard 前先 git stash"', None),
    ('PowerShell', 'python card.py do L1 --log x; git clean -fd', 'no-direct-delete'),
    ('Bash', 'python card.py do L1 --log x && git reset --hard', 'no-direct-delete'),
    ('Bash', 'python card.py do L1 --log x | git clean -fd', 'no-direct-delete'),
    ('Bash', 'python card.py do L1 --log x\ngit clean -fd', 'no-direct-delete'),
    ('Bash', 'python card.py do L1 --log "$(git clean -fd)"', 'no-direct-delete'),
    ('Bash', 'python card.py do L1 --log "`git clean -fd`"', 'no-direct-delete'),
    ('PowerShell', 'python card.py do L1 --log $(git clean -fd)', 'no-direct-delete'),
    ('Bash', 'python card.py "a\\" ; git clean -fd ; "', 'no-direct-delete'),
    ('PowerShell', 'python mycard.py --log "git clean -fd"', 'no-direct-delete'),
    ('PowerShell', 'cd x; python card.py do L1 --log "git clean 說明"', None),   # text flag value
    ('PowerShell', 'python card.py "x”; git clean -fd; “"', 'no-direct-delete'),
    ('PowerShell', 'python card.py \'x’; git clean -fd; ‘\'', 'no-direct-delete'),
    ('PowerShell', 'python card.py --% do L1 --log "git clean 說明"', 'no-direct-delete'),
    ('PowerShell', 'python card.py @a --log "git clean 說明"', 'no-direct-delete'),
    ('PowerShell', 'python card.py do L1 --log "git rm -r 前先確認，見「說明」。" --apply', None),
    ('PowerShell', f'Get-Content 20_shared\\{IDN}\\x.txt', 'identity-read'),
    ('PowerShell', 'git commit -m x --no-verify', 'no-skip-hooks'),
    ('PowerShell', 'git commit -m "normal"', None),
    ('PowerShell', 'python -m pytest tests -q', None),
])
def test_shell_patterns_for_lead(root, data, tool, cmd, want):
    assert hit(root, data, 'lead', tool, command=cmd) == want


AI_SITE = '30_workspace/30_projects/40_brand/my-site'
WRANGLER = 'npx wrangler deploy -c wrangler.static.jsonc'


@pytest.fixture
def live(root, data, monkeypatch):
    """The my-site exception in force in the throwaway root: real exceptions.json, consent lines, hold false, clean git."""
    e = data['project_exceptions'][0]
    dst = root / e['path']
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REAL.parents[1] / e['path'], dst)
    for c in e['consent']:
        f = root / c['file']
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text((f.read_text(encoding='utf-8') if f.exists() else '') + c['quote'] + '\n', encoding='utf-8')
    monkeypatch.setattr(m.denylist_tool(), 'git_dirty', lambda r, rels: [])
    e['hold'] = False
    return data


def hit_at(root, data, role, cmd, cwd='', tool='PowerShell'):
    p = {'tool_name': tool, 'tool_input': {'command': cmd}, 'cwd': str(root / cwd) if cwd else str(root)}
    r = m.check(common.paths(root), data, p, role)
    return r[0]['id'] if r else None


# L#### (council C4): my-site push passes only while the exception is in force (L#### had made it always blocked)
PUSH_WEB = 'git -C 20_shared/20_work/scratch/L0366/my-site-web push origin main'


SRC = AI_SITE + '/src'
WEB_SRC = '20_shared/20_work/scratch/L0366/my-site-web/src'


def test_new_service_is_blocked_even_for_lead(root, data):
    assert hit(root, data, 'lead', 'PowerShell', command='New-Service -Name x -BinaryPathName y.exe') == 'schedule-deny'
    assert hit(root, data, 'lead', 'PowerShell', command='sc.exe create x binPath= y.exe') == 'schedule-deny'
    assert hit(root, data, 'worker', 'Bash', command='sc create x binPath= y.exe') == 'schedule-deny'


def test_startup_run_key_is_blocked_even_for_lead(root, data):
    key = 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run'
    assert hit(root, data, 'lead', 'PowerShell', command='New-ItemProperty -Path %s -Name x -Value y.exe' % key) == 'schedule-deny'
    assert hit(root, data, 'lead', 'PowerShell', command='reg add HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run /v x /d y.exe') == 'schedule-deny'


def test_paid_domain_webfetch(root, data):
    assert hit(root, data, 'worker', 'WebFetch', url='https://api.openai.com/v1/models') == 'paid-guard'
    assert hit(root, data, 'worker', 'WebFetch', url='https://code.claude.com/docs/en/hooks') is None


def test_worker_cannot_open_sessions_lead_can(root, data):
    cmd = 'python 20_shared\\10_agents\\claude-code\\launch\\launch.py worker --card L0002'
    assert hit(root, data, 'worker', 'PowerShell', command=cmd) == 'session-open'
    assert hit(root, data, 'lead', 'PowerShell', command=cmd) is None
    assert hit(root, data, 'reviewer', 'PowerShell', command='claude --resume x') == 'session-open'


# Card L#### D1: block only commands that run a session opener or closer; a command that only names one passes.
@pytest.mark.parametrize('tool,cmd', [
    ('PowerShell', 'cd C:\\repo && python -I 20_shared\\30_tools\\cli\\session-stop\\session_stop.py --apply'),
    ('PowerShell', 'claude'),
    ('PowerShell', f'& "{C_DRIVE}\\Users\\u\\.local\\bin\\claude.exe" -c'),
    ('PowerShell', 'pwsh -NoProfile -ExecutionPolicy Bypass -File .\\20_shared\\10_agents\\claude-code\\launch\\launch.ps1 -Role worker'),
    ('PowerShell', 'cmd /c 20_shared\\10_agents\\claude-code\\launch\\lead.bat'),
    ('PowerShell', 'Start-Process -FilePath claude -ArgumentList x'),
    ('PowerShell', 'Get-Content a.txt | python launch.py worker'),
    ('PowerShell', 'pwsh -Command "python launch.py lead"'),
    ('Bash', './20_shared/10_agents/claude-code/launch/launch.sh worker'),
    ('Bash', 'AI_ROLE=worker python3 20_shared/10_agents/claude-code/launch/launch.py worker'),
    ('Bash', 'bash -c "python3 20_shared/30_tools/cli/session-stop/session_stop.py --apply"'),
])
def test_session_open_blocks_running_commands(root, data, tool, cmd):
    assert hit(root, data, 'worker', tool, command=cmd) == 'session-open'


@pytest.mark.parametrize('tool,cmd', [
    ('PowerShell', "Select-String -Path a.md -Pattern 'launch.py'"),
    ('PowerShell', "Select-String -Pattern 'session-open|launch.py|session_stop.py' -Path 10_rulebook\\denylist.json"),
    ('Bash', 'grep -rn session_stop.py 20_shared/30_tools'),
    ('Bash', 'grep -n "launch\\.py\\*" 20_shared/10_agents/claude-code/launch/tests/test_launch.py'),
    ('PowerShell', 'echo "python launch.py worker"'),
    ('PowerShell', 'Get-Content 20_shared\\10_agents\\claude-code\\launch\\launch.py -TotalCount 5'),
    ('PowerShell', 'git add 20_shared/10_agents/claude-code/launch/launch.py'),
    ('PowerShell', 'python card.py do L1 --log "改 launch.py、session_stop.py 與 claude 執行檔" --apply'),
    ('PowerShell', "Set-Content -Path a.md -Value 'claude --resume x'"),
    ('PowerShell', 'python -m pytest 20_shared\\10_agents\\claude-code\\launch\\tests -q'),
    ('PowerShell', 'python -m pytest tests\\test_launch.py -q'),
    ('PowerShell', 'git diff -- 20_shared/10_agents/claude-code/launch/worker.bat'),
    ('PowerShell', 'Get-ChildItem 20_shared\\10_agents\\claude-code -Name'),
])
def test_session_open_lets_mentions_through(root, data, tool, cmd):
    assert hit(root, data, 'worker', tool, command=cmd) is None


def test_commit_denied_for_reviewer_only(root, data):
    assert hit(root, data, 'reviewer', 'PowerShell', command='git commit -m x') == 'commit'
    assert hit(root, data, 'worker', 'PowerShell', command='git commit -m x') is None


def test_subagent_types(root, data):
    # worker now also needs `model` and the quota setting; counts are in test_subagent_quota.py
    assert hit(root, data, 'worker', 'Agent', subagent_type='Explore', prompt='x') == 'subagent'
    assert hit(root, data, 'worker', 'Agent', subagent_type='general-purpose', prompt='x') == 'subagent'
    assert hit(root, data, 'worker', 'Agent', prompt='x') == 'subagent'
    assert hit(root, data, 'lead', 'Agent', subagent_type='general-purpose', prompt='x') is None


def test_write_outside_root(root, data, tmp_path):
    assert hit(root, data, 'lead', 'Write', file_path=f'{C_DRIVE}\\AI\\x.md' if common.os.name == 'nt' else '/opt/other/x.md') == 'outside-root-write'
    assert hit(root, data, 'lead', 'Write', file_path=str(root / '30_workspace' / 'a.md')) is None
    import tempfile
    assert hit(root, data, 'lead', 'Write', file_path=str(Path(tempfile.gettempdir()) / 'ai-test' / 'a.txt')) is None


@pytest.mark.parametrize('role', ['lead', 'worker'])
def test_archive_write(root, data, role):
    """lc-16: file tools and shell writes into 90_archive are blocked; reading and copying out pass."""
    arc = root / '90_archive' / 'old' / 'a.md'
    assert hit(root, data, role, 'Edit', file_path=str(arc)) == 'archive-write'
    assert hit(root, data, role, 'Write', file_path=str(arc)) == 'archive-write'
    assert hit(root, data, role, 'Read', file_path=str(arc)) is None
    assert hit(root, data, role, 'Write', file_path=str(root / '30_workspace' / 'a.md')) is None
    assert hit(root, data, role, 'PowerShell', command='Move-Item 90_archive\\old 30_workspace\\x') == 'archive-write'
    assert hit(root, data, role, 'PowerShell', command='Copy-Item 90_archive\\old\\a.md 30_workspace\\a.md') is None
    assert hit(root, data, role, 'PowerShell',
               command='python 20_shared/30_tools/cli/archive/archive.py run --apply') is None


def outside_guard(data):
    item = next(i for i in data['items'] if i['id'] == 'outside-root-write')
    return item['guard'][0]


def test_outside_root_except_ships_empty(data):
    assert outside_guard(data)['except'] == []


def test_outside_root_except_lets_only_that_folder_through(root, data, tmp_path):
    entry = tmp_path / 'home' / 'Desktop' / '入口'       # a sample except folder; nothing is written
    data['temp_ok'] = False                             # tmp_path sits in the temp folder, which is allowed by default
    outside_guard(data)['except'] = [str(entry)]
    assert hit(root, data, 'lead', 'Write', file_path=str(entry / '開 lead.bat')) is None
    assert hit(root, data, 'lead', 'Write', file_path=str(entry / 'sub' / 'a.txt')) is None
    assert hit(root, data, 'lead', 'Write', file_path=str(tmp_path / 'home' / 'Desktop' / 'x.bat')) == 'outside-root-write'
    assert hit(root, data, 'lead', 'Write', file_path=str(tmp_path / 'home' / 'Desktop' / '入口2' / 'x.bat')) == 'outside-root-write'
    assert hit(root, data, 'lead', 'Write', file_path=str(entry / '..' / 'x.bat')) == 'outside-root-write'
    old = f'{C_DRIVE}\\AI\\x.md' if common.os.name == 'nt' else '/opt/other/x.md'
    assert hit(root, data, 'worker', 'Write', file_path=old) == 'outside-root-write'


def test_outside_root_except_expands_home(root, data, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path / 'u'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'u'))
    data['temp_ok'] = False
    outside_guard(data)['except'] = ['~/Desktop/shortcuts']
    assert hit(root, data, 'lead', 'Write', file_path=str(tmp_path / 'u' / 'Desktop' / 'shortcuts' / 'a.bat')) is None
    assert hit(root, data, 'lead', 'Write', file_path=str(tmp_path / 'u' / 'Desktop' / 'a.bat')) == 'outside-root-write'


SCHEDULE = {'entries': [{'id': 'common.schedule.registered', 'kind': 'map',
                         'value': {'laptop': ['AI-watch'], 'linux': []}}]}


def schedule_setup(root, monkeypatch, decisions):
    f = root / '10_rulebook' / '50_settings' / 'common' / 'schedule.json'
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(SCHEDULE, ensure_ascii=False), encoding='utf-8')
    make_card(root, name='L0001_lead.md', kind='lead', owner='lead', decisions=decisions)
    monkeypatch.setenv('AI_NOW', '2026-11-22T16:10:00')


RUN_WATCH = 'pwsh -File 20_shared\\30_tools\\cli\\watch\\Register-Watch.ps1'


def test_schedule_script_fixed_values(data):
    item = next(i for i in data['items'] if i['id'] == 'schedule-deny')
    g = next(x for x in item['guard'] if x.get('kind') == 'schedule-script')
    assert g['scripts'] == {'Register-Watch.ps1': 'AI-watch', 'register-watch.bat': 'AI-watch'}
    assert g['registry'] == 'common.schedule.registered' and g['consent_roles'] == ['lead']


@pytest.mark.parametrize('cmd,want', [
    (RUN_WATCH, 'schedule-deny'),
    ('& .\\20_shared\\30_tools\\cli\\watch\\Register-Watch.ps1', 'schedule-deny'),
    ('cmd /c 20_shared\\30_tools\\cli\\watch\\register-watch.bat', 'schedule-deny'),
    ('git add 20_shared/30_tools/cli/watch/Register-Watch.ps1', None),
    ('Get-Content 20_shared\\30_tools\\cli\\watch\\Register-Watch.ps1 -TotalCount 3', None),
])
def test_schedule_script_without_consent_is_blocked(root, data, monkeypatch, cmd, want):
    schedule_setup(root, monkeypatch, '')
    assert hit(root, data, 'lead', 'PowerShell', command=cmd) == want


def test_schedule_consent_once_for_lead_only(root, data, monkeypatch):
    schedule_setup(root, monkeypatch, '2026-11-22 16:05 使用者同意：註冊排程 `AI-watch`（原話：自己處理）')
    assert hit(root, data, 'worker', 'PowerShell', command=RUN_WATCH) == 'schedule-deny'   # only the lead
    assert hit(root, data, 'lead', 'PowerShell', command=RUN_WATCH) is None
    assert hit(root, data, 'lead', 'PowerShell', command=RUN_WATCH) == 'schedule-deny'     # spent after one use
    assert hit(root, data, 'lead', 'PowerShell', command='Register-ScheduledTask -TaskName AI-watch') == 'schedule-deny'


def test_schedule_consent_name_not_registered_is_blocked(root, data, monkeypatch):
    schedule_setup(root, monkeypatch, '2026-11-22 16:05 使用者同意：註冊排程 AI-other')
    g = next(x for x in next(i for i in data['items'] if i['id'] == 'schedule-deny')['guard'] if x.get('kind') == 'schedule-script')
    g['scripts']['Register-Other.ps1'] = 'AI-other'
    assert hit(root, data, 'lead', 'PowerShell', command='pwsh -File Register-Other.ps1') == 'schedule-deny'


@pytest.mark.parametrize('line', [
    '2026-11-22 16:05 使用者同意：註冊排程 AI-watch、AI-other',       # 2 names in 1 line
    '2026-11-21 16:05 使用者同意：註冊排程 AI-watch',                 # older than 24 hours
    '2026-11-22 16:30 使用者同意：註冊排程 AI-watch',                 # in the future
    '2026-11-22 16:05 使用者授權：改規章、改設定',                     # another kind of grant
])
def test_schedule_consent_line_must_be_exact(root, data, monkeypatch, line):
    schedule_setup(root, monkeypatch, line)
    assert hit(root, data, 'lead', 'PowerShell', command=RUN_WATCH) == 'schedule-deny'


def test_autoload_files_and_secrets(root, data):
    assert hit(root, data, 'lead', 'Write', file_path=str(root / '30_workspace' / 'CLAUDE.md')) == 'autoload-files'
    assert hit(root, data, 'lead', 'Write', file_path=str(root / '.claude' / 'skills' / 'x' / 'SKILL.md')) == 'autoload-files'
    assert hit(root, data, 'worker', 'Edit', file_path=str(root / '30_workspace' / '.env')) == 'identity-read'


def test_rulebook_edit_roles_and_grant(root, data, monkeypatch):
    rule = str(root / '10_rulebook' / '00_general' / 'conduct.md')
    assert hit(root, data, 'worker', 'Edit', file_path=rule) == 'rulebook-edit'
    assert hit(root, data, 'worker', 'Write', file_path=str(root / '10_rulebook' / '80_library' / 'src.md')) is None
    assert hit(root, data, 'lead', 'Edit', file_path=rule) == 'rulebook-edit'
    card = make_card(root, name='L0001_lead.md', kind='lead', owner='lead-1',
                     decisions='- 2026-11-22 01:13 使用者授權：改規章、改設定（至 2026-11-22 10:00）')
    monkeypatch.setenv('AI_CARD', str(card))
    monkeypatch.setenv('AI_NOW', '2026-11-22T03:00:00')
    assert hit(root, data, 'lead', 'Edit', file_path=rule) is None
    assert hit(root, data, 'sub-lead', 'Edit', file_path=rule) == 'rulebook-edit'     # a grant only helps the lead
    monkeypatch.setenv('AI_NOW', '2026-11-22T11:00:00')
    assert hit(root, data, 'lead', 'Edit', file_path=rule) == 'rulebook-edit'         # expired


def test_reviewer_writes_only_work_folder(root, data):
    assert hit(root, data, 'reviewer', 'Write', file_path=str(root / '20_shared' / '20_work' / 'cards' / 'L1_x.md')) is None
    assert hit(root, data, 'reviewer', 'Edit', file_path=str(root / '30_workspace' / 'p' / 'a.py')) == 'reviewer-write'


def test_card_scope_is_opt_in(root, data, monkeypatch):
    inside, outside = str(root / '30_workspace' / '30_projects' / 'p' / 'a.py'), str(root / '30_workspace' / 'q' / 'b.py')
    card = make_card(root, scope='- 全專案')
    monkeypatch.setenv('AI_CARD', str(card))
    assert hit(root, data, 'worker', 'Write', file_path=outside) is None       # no 可寫 line: not enforced
    card = make_card(root, scope='- 可寫：`30_workspace\\30_projects\\p`\n- 可讀：`10_rulebook`')
    assert hit(root, data, 'worker', 'Write', file_path=inside) is None
    assert hit(root, data, 'worker', 'Write', file_path=outside) == 'scope-write'
    assert hit(root, data, 'worker', 'Edit', file_path=str(card)) is None      # the card itself is always writable


def test_protocol_deny_json_and_blocked_log(root, data):
    env = {'AI_ROOT': str(root), 'AI_SESSION': 'worker-L0001', 'AI_ROLE': 'worker'}
    code, out = run_script('pay_guard', {'hook_event_name': 'PreToolUse', 'tool_name': 'PowerShell',
                                         'tool_input': {'command': 'git push'}, 'cwd': str(root)}, env)
    o = json.loads(out)['hookSpecificOutput']
    assert code == 0 and o['permissionDecision'] == 'deny'
    assert '已擋下' in o['permissionDecisionReason'] and '記進卡的 Open，改做下一項' in o['permissionDecisionReason']
    line = common.paths(root).blocked.read_text(encoding='utf-8').strip().split('\t')
    assert line[1] == 'worker-L0001' and line[2] == 'pay_guard:push' and 'git push' in line[5]


def test_second_block_of_same_rule_adds_repeat_note(root, data):
    env = {'AI_ROOT': str(root), 'AI_SESSION': 'worker-L0001', 'AI_ROLE': 'worker'}
    push = {'hook_event_name': 'PreToolUse', 'tool_name': 'PowerShell', 'tool_input': {'command': 'git push'}, 'cwd': str(root)}
    delete = dict(push, tool_input={'command': 'Remove-Item x.txt'})

    def reason(p, e=env):
        return json.loads(run_script('pay_guard', p, e)[1])['hookSpecificOutput']['permissionDecisionReason']
    assert '遭同一規則擋' not in reason(push)                              # 1st block: plain message
    assert '遭同一規則擋' not in reason(delete)                            # other rule: own count
    assert '本 session 第 2 次遭同一規則擋' in reason(push)
    assert '本 session 第 3 次遭同一規則擋' in reason(push)
    assert '遭同一規則擋' not in reason(push, dict(env, AI_SESSION='worker-L0002'))   # other session: own count


def test_protocol_allow_is_silent_and_root_guard_runs(root, data):
    env = {'AI_ROOT': str(root), 'AI_SESSION': 's', 'AI_ROLE': 'lead'}
    ok = {'hook_event_name': 'PreToolUse', 'tool_name': 'PowerShell', 'tool_input': {'command': 'git status'}, 'cwd': str(root)}
    assert run_script('pay_guard', ok, env) == (0, '')
    top = dict(ok, tool_name='Write', tool_input={'file_path': str(root / 'junk.txt'), 'content': 'x'})
    out = json.loads(run_script('pay_guard', top, env)[1])['hookSpecificOutput']
    assert out['permissionDecision'] == 'deny' and '白名單' in out['permissionDecisionReason']
    assert run_script('pay_guard', b'nope', env) == (0, '')


def test_exception_allows_and_logs_hook_error(root, monkeypatch):
    monkeypatch.setenv('AI_ROOT', str(root))
    monkeypatch.setenv('AI_SESSION', 'worker-L0001')

    def boom(p):
        raise ValueError('bad config')
    monkeypatch.setattr(m, 'main', boom)
    assert call_main(m.run, {'tool_name': 'PowerShell', 'tool_input': {'command': 'git status'}}) == ''
    # a plain call still fails open (layer 1 permissions.deny holds); red-line classes: test_pay_guard_failclosed.py
    lines = common.paths(root).blocked.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 1
    cols = lines[0].split('\t')
    assert cols[1] == 'worker-L0001' and cols[2] == 'hook-error' and 'pay_guard' in cols[4] and 'bad config' in cols[5]


def test_missing_denylist_fails_closed_on_red_lines(root):
    # push is denied by the built-in fallback; a plain call still passes
    env = {'AI_ROOT': str(root), 'AI_SESSION': 's', 'AI_ROLE': 'lead'}
    p = {'hook_event_name': 'PreToolUse', 'tool_name': 'PowerShell', 'tool_input': {'command': 'git push'}, 'cwd': str(root)}
    code, out = run_script('pay_guard', p, env)
    assert code == 0 and '"deny"' in out and 'push' in out
    p['tool_input'] = {'command': 'git status'}
    assert run_script('pay_guard', p, env) == (0, '')


BS = 'python 20_shared\\30_tools\\cli\\brainstorm\\brainstorm.py "手機上的小說閱讀器"'


@pytest.mark.parametrize('role', ['lead', 'worker'])
@pytest.mark.parametrize('cmd,want', [
    (BS, None),
    (BS + ' --max-usd 2 --apply', None),
    (BS + ' --tier light --samples 10 --apply', None),
    (BS + ' --mode batch --rounds 2 --apply --out x', None),
    (BS + ' --key-file other.txt', None),
    (BS + ' --apply --key-file other.txt', 'paid-guard'),
    (BS + ' --endpoint http://example.net --apply', 'paid-guard'),
    (BS + ' --apply --provider deepseek', 'paid-guard'),
    (BS + ' --config my.json --apply', 'paid-guard'),
    (BS + ' --endpoint https://api.anthropic.com --apply', 'paid-guard'),
    ('Get-Content 20_shared\\20_work\\usage\\api-credit\\key.txt', 'paid-guard'),
    ('python other.py --key-file 20_shared/20_work/usage/api-credit/key.txt', 'paid-guard'),
    ('python -c "import urllib.request as u; u.urlopen(\'https://api.anthropic.com/v1/messages\')"', 'paid-guard'),
    ('Get-Content 20_shared\\20_work\\usage\\quota.json', None),
])
def test_brainstorm_exception(root, data, role, cmd, want):
    assert hit(root, data, role, 'PowerShell', command=cmd) == want


def test_key_folder_not_writable(root, data):
    key = str(root / '20_shared' / '20_work' / 'usage' / 'api-credit' / 'key.txt')
    assert hit(root, data, 'lead', 'Write', file_path=key, content='x') == 'paid-guard'
    assert hit(root, data, 'worker', 'Edit', file_path=key) == 'paid-guard'
    other = str(root / '20_shared' / '20_work' / 'usage' / 'quota.json')
    assert hit(root, data, 'lead', 'Write', file_path=other, content='x') is None


# Tail of the key path named in the allow texts (identity folder); moved out of usage\api-credit\ by L####.
KEY_TEXT = '10_使用者\\40_API金鑰\\anthropic-key.txt'


HC = 'python 20_shared\\30_tools\\cli\\handoff\\handoff.py takeover L0001 --now "x" --next "y" --apply'
CRV = 'python 20_shared\\30_tools\\cli\\handoff\\clean_review.py --card L0001 --prev lead10 --apply'


@pytest.mark.parametrize('role', ['lead', 'worker'])
@pytest.mark.parametrize('cmd,want', [
    (HC, None),
    (CRV, None),
    (CRV.replace(' --apply', ''), None),
])
def test_review_exception_passes_guard(root, data, role, cmd, want):
    assert hit(root, data, role, 'PowerShell', command=cmd) == want


# L#### (council C4): lead edits the exception file only on a line naming it; the batch grant does not count
EXC_FILE = AI_SITE + '/exceptions.json'


@pytest.mark.parametrize('line,want', [
    ('- 2026-11-22 01:13 使用者授權：改規章、改設定（至 2026-11-22 10:00）', 'project-exceptions-edit'),
    ('- 2026-11-22 01:13 使用者同意：改 %s（加 E3）' % EXC_FILE, None),
    ('- 2026-11-22 01:13 使用者同意：改 %s' % EXC_FILE.replace('/', '\\'), None),
    ('- 2026-11-22 01:13 User approved: edit %s' % EXC_FILE, None),
    ('- 2026-11-22 01:13 使用者同意：改 30_workspace/30_projects/40_brand/other/exceptions.json', 'project-exceptions-edit'),
    ('- 2026-11-21 01:13 使用者同意：改 %s' % EXC_FILE, 'project-exceptions-edit'),             # older than 24 hours
    ('- 2026-11-22 04:00 使用者同意：改 %s' % EXC_FILE, 'project-exceptions-edit'),             # in the future
    ('- 2026-11-22 01:13 改 %s' % EXC_FILE, 'project-exceptions-edit'),                        # no consent label
])
def test_exception_file_needs_named_consent(root, data, monkeypatch, line, want):
    card = make_card(root, name='L0001_lead.md', kind='lead', owner='lead-1', decisions=line)
    monkeypatch.setenv('AI_CARD', str(card))
    monkeypatch.setenv('AI_NOW', '2026-11-22T03:00:00')
    assert hit(root, data, 'lead', 'Edit', file_path=str(root / EXC_FILE)) == want
    assert hit(root, data, 'worker', 'Edit', file_path=str(root / EXC_FILE)) in ('project-exceptions-edit', 'rulebook-edit')


def test_named_consent_does_not_open_the_rulebook(root, data, monkeypatch):
    card = make_card(root, name='L0001_lead.md', kind='lead', owner='lead-1',
                     decisions='- 2026-11-22 01:13 使用者同意：改 %s' % EXC_FILE)
    monkeypatch.setenv('AI_CARD', str(card))
    monkeypatch.setenv('AI_NOW', '2026-11-22T03:00:00')
    assert hit(root, data, 'lead', 'Edit', file_path=str(root / '10_rulebook' / 'denylist.json')) == 'rulebook-edit'


def test_named_consent_hint_in_reason(root, data, monkeypatch):
    p = {'tool_name': 'Edit', 'tool_input': {'file_path': str(root / EXC_FILE)}, 'cwd': str(root)}
    monkeypatch.setenv('AI_ROLE', 'lead')
    out = json.loads(call_main(m.run, p))['hookSpecificOutput']
    assert out['permissionDecision'] == 'deny' and '使用者同意：改 <檔的完整相對路徑>' in out['permissionDecisionReason']


# L####: protected-shell-write also reads words (cd, redirects, write commands, copy targets, variables, Join-Path)
@pytest.mark.parametrize('tool,cmd', [
    ('PowerShell', 'cd 10_rulebook; Set-Content x.md -Value y'),
    ('Bash', 'cd 20_shared/10_agents/claude-code/hooks && echo x > pay_guard.py'),
    ('PowerShell', '$p = "10_rulebook\\denylist.json"; Set-Content $p -Value x'),
    ('Bash', 'p=10_rulebook/denylist.json; echo x > "$p"'),
    ('PowerShell', 'Set-Content (Join-Path 10_rulebook denylist.json) -Value x'),
    ('PowerShell', 'python -c "open(\'10_rulebook/x.md\',\'w\').write(\'y\')"'),
    ('PowerShell', 'Copy-Item -Destination 20_shared\\10_agents\\x.py -Path y.py'),
    ('Bash', 'curl -o 10_rulebook/x.md https://example.com'),
    ('PowerShell', 'Invoke-WebRequest https://example.com -OutFile %s' % EXC_FILE),
    ('PowerShell', 'Set-Location .claude; New-Item settings.json'),
    ('Bash', 'robocopy x 20_shared/30_tools/cli/denylist a.py'),
    ('PowerShell', 'git restore --source HEAD~3 -- 10_rulebook'),
])
def test_shell_write_words(root, data, tool, cmd):
    assert hit(root, data, 'worker', tool, command=cmd) == 'protected-shell-write'
    assert hit(root, data, 'sub-lead', tool, command=cmd) == 'protected-shell-write'
    assert hit(root, data, 'lead', tool, command=cmd) != 'protected-shell-write'


@pytest.mark.parametrize('tool,cmd', [
    ('PowerShell', 'Get-Content 10_rulebook\\denylist.json -Encoding utf8'),
    ('PowerShell', 'Copy-Item 10_rulebook\\denylist.json 20_shared\\20_work\\scratch\\x\\'),
    ('PowerShell', 'git diff 10_rulebook/denylist.json > 20_shared/20_work/scratch/x.patch'),
    ('PowerShell', 'python -m pytest 20_shared/10_agents/claude-code/hooks/tests -q -p no:cacheprovider'),
    ('PowerShell', 'python -c "import json; print(json.load(open(\'10_rulebook/denylist.json\', encoding=\'utf-8\'))[\'version\'])"'),
    ('PowerShell', 'cd 10_rulebook; Get-Content denylist.json'),
    ('PowerShell', 'python card.py do L1 --log "改 10_rulebook/x.md" --apply'),
    ('Bash', 'echo x > 20_shared/20_work/scratch/L0511/out.txt'),
    ('PowerShell', 'Get-ChildItem 10_rulebook 2>&1 | Select-Object -First 3'),
    ('Bash', 'cat 10_rulebook/denylist.json 2>/dev/null | head -n 3'),
    ('PowerShell', 'git add 30_workspace/30_projects/40_brand/my-site/exceptions.json'),
])
def test_shell_reads_pass(root, data, tool, cmd):
    assert hit(root, data, 'worker', tool, command=cmd) is None
