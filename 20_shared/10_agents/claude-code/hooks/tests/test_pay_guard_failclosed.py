# pay_guard.py on an internal error (a4-F10, user 2026-12-02): push, paid-guard, identity-read block; the rest passes.
import json
import shutil
from pathlib import Path

import pytest

import common
from conftest import HOOKS, load, run_script
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

m = load('pay_guard')
REAL = Path(HOOKS).resolve().parents[3] / '10_rulebook' / 'denylist.json'
BAD = {'id': 'zz-bad', 'name': 'broken', 'scope': ['all'],
       'guard': [{'tools': ['Bash', 'PowerShell'], 'field': 'command', 'regex': '('},
                 {'tools': ['Read', 'Write'], 'field': 'file_path', 'regex': '('},
                 {'tools': ['WebFetch'], 'field': 'url', 'regex': '('}]}


def broken_root(root, break_red=False):
    data = json.loads(REAL.read_text(encoding='utf-8'))
    data['items'].insert(0, BAD)                              # check() raises re.error before any real guard runs
    if break_red:
        for item in data['items']:
            if item.get('id') in m.FAIL_CLOSED_IDS:
                for g in item.get('guard', []):
                    g['regex'] = '('                          # the fail-closed pass fails too: FALLBACK_RES decide
    (root / '10_rulebook' / 'denylist.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return {'AI_ROOT': str(root), 'AI_SESSION': 'worker-L0001', 'AI_ROLE': 'worker'}


def go(root, env, tool, **ti):
    p = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': ti, 'cwd': str(root)}
    code, out = run_script('pay_guard', p, env)
    assert code == 0
    return json.loads(out)['hookSpecificOutput'] if out else None


def last_log(root):
    return common.paths(root).blocked.read_text(encoding='utf-8').splitlines()[-1].split('\t')


def test_fail_closed_ids_fixed_list():
    assert m.FAIL_CLOSED_IDS == ('push', 'push-git', 'push-git-c', 'paid-guard', 'identity-read')
    assert m.FALLBACK_FIELDS == ('command', 'file_path', 'notebook_path', 'path', 'url')
    assert [x[0] for x in m.FALLBACK_RES] == ['push', 'paid-guard', 'identity-read']


def test_fail_closed_ids_exist_in_denylist():
    ids = {i.get('id') for i in json.loads(REAL.read_text(encoding='utf-8'))['items']}
    assert set(m.FAIL_CLOSED_IDS) <= ids


@pytest.mark.parametrize('break_red', [False, True])
@pytest.mark.parametrize('tool,ti,want', [
    ('PowerShell', {'command': 'git push origin main'}, 'push'),
    ('Bash', {'command': 'gh pr create --fill'}, 'push'),
    ('Bash', {'command': 'curl https://api.openai.com/v1/chat'}, 'paid-guard'),
    ('PowerShell', {'command': 'Get-Content 20_shared\\20_work\\usage\\api-credit\\x.txt'}, 'paid-guard'),
    ('PowerShell', {'command': f'Get-Content 20_shared\\{IDN}\\k.txt'}, 'identity-read'),
    ('Read', {'file_path': f'{C_DRIVE}\\r\\20_shared\\{IDN}\\k.txt'}, 'identity-read'),
])
def test_red_line_blocks_on_error(root, tool, ti, want, break_red):
    env = broken_root(root, break_red)
    out = go(root, env, tool, **ti)
    assert out and out['permissionDecision'] == 'deny' and want in out['permissionDecisionReason']
    cols = last_log(root)
    assert cols[2] == 'hook-error' and want in cols[4] and '擋下' in cols[4] and 'Error' in cols[5]


@pytest.mark.parametrize('break_red', [False, True])
@pytest.mark.parametrize('tool,ti', [
    ('PowerShell', {'command': 'git status'}),
    ('PowerShell', {'command': 'Remove-Item x.txt'}),            # not a fail-closed class: layer 1 handles it
    ('Bash', {'command': 'git stash push -m wip'}),
    ('Read', {'file_path': f'{C_DRIVE}\\r\\README.md'}),
])
def test_other_calls_still_pass_on_error(root, tool, ti, break_red):
    env = broken_root(root, break_red)
    assert go(root, env, tool, **ti) is None
    cols = last_log(root)
    assert cols[2] == 'hook-error' and '放行' in cols[4]


def test_ai_site_push_blocked_on_error(root):
    env = broken_root(root)
    cmd = 'git -C 20_shared/20_work/scratch/L0366/my-site-web push origin main'
    out = go(root, env, 'PowerShell', command=cmd)          # L####: no except_commands left to honour
    assert out and out['permissionDecision'] == 'deny' and 'push' in out['permissionDecisionReason']


def test_no_error_no_change(root):
    shutil.copy(REAL, root / '10_rulebook' / 'denylist.json')
    env = {'AI_ROOT': str(root), 'AI_SESSION': 'worker-L0001', 'AI_ROLE': 'worker'}
    assert go(root, env, 'PowerShell', command='git status') is None
    assert not common.paths(root).blocked.exists()
