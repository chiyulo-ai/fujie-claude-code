# launch.py council C4 (card L####, K7): sub-lead card Scope must name a folder, sub-lead tier above role_tiers needs
# the user's line in Decisions, project exceptions merge by card Scope (hold = not in force). Temp roots only;
# reuses the fixtures of test_launch.py; nothing real starts.
import hashlib
import importlib.util
import json
import shutil
import subprocess

import pytest

from test_launch import LAUNCH, REAL, card, root, run  # noqa: F401  (root is a pytest fixture)

PROJ = 'proj/demo'
EXC = PROJ + '/exceptions.json'
CONSENT = 'records/consent.md'
QUOTE = '使用者點名：demo 例外'
ITEMS = [
    {'id': 'E1', 'roles': ['sub-lead', 'worker'], 'commands': ['npx demo deploy'], 'source': 's', 'card': 'L0002',
     'review_after': '2099-01-01', 'permissions_allow': ['PowerShell(npx demo deploy*)', 'Bash(npx demo deploy*)'],
     'automode_allow': 'demo deploy allowed'},
    {'id': 'E2', 'roles': ['worker'], 'commands': ['git -C x push origin main'], 'source': 's', 'card': 'L0002',
     'review_after': '2099-01-01', 'permissions_allow': ['PowerShell(git -C x push origin main)'],
     'automode_allow': 'demo push allowed'},
]


def load_launch():
    spec = importlib.util.spec_from_file_location('launch_k7', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def set_scope(c, text):
    body = c.read_text(encoding='utf-8')
    head, rest = body.split('## Scope\n', 1)
    c.write_text(head + '## Scope\n' + (text + '\n' if text else '') + rest[rest.index('## State'):], encoding='utf-8')


def set_tier(c, tier):
    c.write_text(c.read_text(encoding='utf-8').replace('tier: standard/low', 'tier: %s' % tier), encoding='utf-8')


def add_decision(c, line):
    c.write_text(c.read_text(encoding='utf-8').replace('## Decisions\n', '## Decisions\n%s\n' % line), encoding='utf-8')


# ----- Scope -----

@pytest.mark.parametrize('scope', ['', '- 範圍 travel', '- 不做：推送'])
def test_sub_lead_scope_without_folder_fails(root, scope):
    c = card(root)
    set_scope(c, scope)
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1 and 'Scope 沒寫夾（ro-04）' in out, out
    assert not (root / '20_shared/20_work/usage/launch').exists()


def test_sub_lead_without_card_fails(root):
    code, out = run(root, 'sub-lead', '--no-remote', '--dry-run')
    assert code == 1 and '開 sub-lead 要給 --card' in out, out


@pytest.mark.parametrize('scope', ['- `30_workspace/30_projects/40_brand/my-site/`', '- 30_workspace\\30_projects\\x',
                                   '- patch 涵蓋：`launch/tests/`'])
def test_sub_lead_scope_with_folder_ok(root, scope):
    c = card(root)
    set_scope(c, scope)
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0, out


def test_worker_empty_scope_not_checked(root):
    c = card(root)
    set_scope(c, '')
    assert run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')[0] == 0


# ----- sub-lead tier gate -----

def role_tiers(root, value):
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'models.json').write_text(json.dumps({'entries': [{'id': 'common.models.role_tiers', 'value': value}]}),
                                   encoding='utf-8')


@pytest.mark.parametrize('tier', ['strong/medium', 'strong/low', 'standard/max', 'light/high'])
def test_sub_lead_tier_at_or_below_base_needs_no_line(root, tier):
    c = card(root)
    set_tier(c, tier)
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=%s' % tier in out, out


@pytest.mark.parametrize('tier,name', [('strong/high', 'strong/high'), ('strong/max', 'strong/max'),
                                       ('frontier/low', 'frontier')])
def test_sub_lead_tier_above_base_refused_without_line(root, tier, name):
    c = card(root)
    set_tier(c, tier)
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1 and 'sub-lead 不能用 %s 級：高於 strong/medium' % name in out, out
    assert '使用者指明：sub-lead 用 %s」' % name in out and 'DEFAULT_TIER[sub-lead]' in out, out


def test_sub_lead_tier_refusal_prints_ways_to_lift(root):
    # the refusal names the card.py line for this card, the bare-tier form and the setting
    c = card(root)
    set_tier(c, 'strong/high')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1, out
    assert 'card.py do L0002 --decision "使用者指明：sub-lead 用 strong/high" --apply' in out, out
    assert '只寫 strong 不帶 /effort' in out and 'common.models.role_tiers.sub_lead' in out, out
    assert 'launch.py 沒有等級參數' in out, out


@pytest.mark.parametrize('line,ok', [
    ('- 2026-12-03 01:30 使用者指明：sub-lead 用 strong/high', True),
    ('- 2026-12-03 01:30 使用者指明：sub-lead 用 strong', True),          # bare tier covers every effort
    ('- 2026-12-03 01:30 User specified: sub-lead uses strong/high', True),
    ('- 2026-12-03 01:30 使用者指明：sub-lead 用 strong/max', False),     # other effort
    ('- 2026-12-03 01:30 使用者指明：sub-lead 用 frontier', False),       # other tier
    ('- 2026-12-03 01:30 lead 建議：sub-lead 用 strong/high', False),
    ('- 使用者指明：sub-lead 用 strong/high', False),                     # no time stamp
])
def test_sub_lead_tier_above_base_needs_matching_line(root, line, ok):
    c = card(root)
    set_tier(c, 'strong/high')
    add_decision(c, line)
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert (code == 0) == ok, out
    if ok:
        assert 'tier=strong/high' in out and '卡的 Decisions：%s' % line in out, out


def test_sub_lead_base_follows_role_tiers_setting(root):
    c = card(root)
    set_tier(c, 'strong/high')
    role_tiers(root, {'sub_lead': 'strong/high'})
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=strong/high' in out, out
    c.write_text(c.read_text(encoding='utf-8').replace('tier: strong/high', 'tier: strong/xhigh'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1 and '高於 strong/high（common.models.role_tiers.sub_lead' in out, out


def test_worker_tier_gate_unchanged(root):
    c = card(root)
    set_tier(c, 'strong/max')
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=strong/max' in out, out


def test_tier_rank_fixed_values():
    mod = load_launch()
    assert mod.TIER_RANK == ('light', 'standard', 'strong', 'frontier')
    assert mod.EFFORTS == ('low', 'medium', 'high', 'xhigh', 'max')
    assert mod.tier_above('strong', 'high', 'strong/medium') and mod.tier_above('frontier', 'low', 'strong/max')
    assert not mod.tier_above('strong', 'medium', 'strong/medium') and not mod.tier_above('standard', 'max', 'strong/low')


# ----- project exceptions by card Scope -----

def git(r, *args):
    subprocess.run(['git', '-C', str(r), '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'core.autocrlf=false',
                    *args], check=True, capture_output=True)


@pytest.fixture
def xroot(tmp_path):
    """Temp git root with denylist.py, a project exceptions file pinned in denylist.json, and a consent record."""
    r = tmp_path / 'xroot'
    for d in ('10_rulebook', '20_shared/20_work/cards', '20_shared/30_tools/cli/denylist', PROJ, 'records'):
        (r / d).mkdir(parents=True)
    shutil.copy(REAL / '20_shared/30_tools/cli/denylist/denylist.py', r / '20_shared/30_tools/cli/denylist/denylist.py')
    (r / EXC).write_text(json.dumps({'version': 1, 'items': ITEMS}, ensure_ascii=False), encoding='utf-8')
    (r / CONSENT).write_text('- 2026-12-03 01:30 %s\n' % QUOTE, encoding='utf-8')
    pin(r, hold=False)
    git(r, 'init', '-q')
    git(r, 'add', '-A')
    git(r, 'commit', '-qm', 'base')
    return r


def pin(r, hold, sha=None):
    sha = sha or hashlib.sha256((r / EXC).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
    entry = {'id': 'demo', 'path': EXC, 'sha256': sha, 'consent': [{'file': CONSENT, 'quote': QUOTE}], 'hold': hold}
    (r / '10_rulebook/denylist.json').write_text(json.dumps({'project_exceptions': [entry], 'items': []},
                                                            ensure_ascii=False), encoding='utf-8')


def merge(r, role, scope, settings=None):
    mod = load_launch()
    pp = mod.common.paths(r)
    c = {'path': r / '20_shared/20_work/cards/L0002_demo.md', 'meta': {}, 'sections': {'scope': scope}}
    s = settings if settings is not None else {'permissions': {'allow': ['Read(x)']}, 'autoMode': {'allow': ['$defaults']}}
    warns = []
    got = mod.merge_exceptions(pp, role, c, s, warns.append)
    return got, s, warns


def test_exceptions_merged_when_scope_names_project(xroot):
    got, s, warns = merge(xroot, 'worker', '- `%s/`' % PROJ)
    assert got == ['demo/E1', 'demo/E2'] and warns == [], warns
    assert s['permissions']['allow'] == ['Read(x)', 'PowerShell(npx demo deploy*)', 'Bash(npx demo deploy*)',
                                         'PowerShell(git -C x push origin main)']
    assert s['autoMode']['allow'] == ['$defaults', 'demo deploy allowed', 'demo push allowed']


def test_exceptions_filtered_by_role(xroot):
    got, s, _ = merge(xroot, 'sub-lead', '- proj\\demo\\src')
    assert got == ['demo/E1'] and 'PowerShell(git -C x push origin main)' not in s['permissions']['allow']
    assert merge(xroot, 'reviewer', '- `%s/`' % PROJ)[0] == []


@pytest.mark.parametrize('scope', ['', '- `proj/other/`', '- `proj/demo-x/`', '- `proj/`'])
def test_exceptions_not_merged_when_scope_misses_project(xroot, scope):
    got, s, warns = merge(xroot, 'worker', scope)
    assert got == [] and warns == [] and s['permissions']['allow'] == ['Read(x)']


def test_hold_true_merges_nothing(xroot):
    pin(xroot, hold=True)
    git(xroot, 'commit', '-qam', 'hold')
    got, s, warns = merge(xroot, 'worker', '- `%s/`' % PROJ)
    assert got == [] and s['permissions']['allow'] == ['Read(x)'] and s['autoMode']['allow'] == ['$defaults']
    assert len(warns) == 1 and '不生效：hold' in warns[0], warns


def test_bad_sha_merges_nothing(xroot):
    pin(xroot, hold=False, sha='0' * 64)
    git(xroot, 'commit', '-qam', 'bad sha')
    got, _, warns = merge(xroot, 'worker', '- `%s/`' % PROJ)
    assert got == [] and 'sha256 不符' in warns[0], warns


def test_uncommitted_exception_file_merges_nothing(xroot):
    (xroot / EXC).write_text(json.dumps({'version': 1, 'items': ITEMS}, indent=1), encoding='utf-8')
    pin(xroot, hold=False)          # pin matches the new content, but neither change is committed
    got, _, warns = merge(xroot, 'worker', '- `%s/`' % PROJ)
    assert got == [] and '未提交改動' in warns[0], warns


def test_missing_denylist_tool_merges_nothing(xroot):
    (xroot / '20_shared/30_tools/cli/denylist/denylist.py').unlink()
    got, s, warns = merge(xroot, 'worker', '- `%s/`' % PROJ)
    assert got == [] and s['permissions']['allow'] == ['Read(x)'] and '專案例外不併' in warns[0], warns


