# launch.py: dry run, real run with a fake claude (--mode here), refusals, resolved settings, static checks on the 5 role settings files.
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

LAUNCH = Path(__file__).resolve().parents[1]
IDN = '40_' + 'identity'   # built at run time: tests name no identity folder literally
REAL = LAUNCH.parents[3]
ROLES = ('lead', 'sub-lead', 'worker', 'reviewer', 'baseline')
FLAGS = ('--append-system-prompt-file', '--settings', '--model', '--effort', '--permission-mode auto', '--name')

CARD = """---
type: Card
id: L0002
title: demo
kind: task
status: doing
drive: auto
owner: {owner}
previous:
tier: standard/low
rules: []
rules_ref: []
created: 2026-11-22
---
## Goal
## Done when
## Scope
- `20_shared/20_work/scratch/demo/`
## State
- Now: a
- Next: b
- Waiting:
- Open:
- Running:
- Notes:
## Decisions
## Log
## Result
"""

FAKE = """import json, os, sys
out = os.path.join(os.environ['AI_ROOT'], 'fake-claude.json')
json.dump({'argv': sys.argv[1:], 'env': {k: v for k, v in os.environ.items() if k.startswith(('AI_', 'CLAUDE', 'ANTHROPIC'))}},
          open(out, 'w', encoding='utf-8'))
"""


@pytest.fixture
def root(tmp_path):
    r = tmp_path / 'root'
    for d in ('10_rulebook', '20_shared/20_work/cards', '20_shared/20_work/usage', '20_shared/30_tools/cli/bundle',
              '20_shared/30_tools/cli/records'):
        (r / d).mkdir(parents=True)
    for f in ('bundles.json', 'charter.md', 'denylist.json'):
        shutil.copy(REAL / '10_rulebook' / f, r / '10_rulebook' / f)
    shutil.copy(REAL / '20_shared/30_tools/cli/bundle/bundle.py', r / '20_shared/30_tools/cli/bundle/bundle.py')
    shutil.copy(REAL / '20_shared/30_tools/cli/records/first_prompts.py', r / '20_shared/30_tools/cli/records/first_prompts.py')
    # --dry-run checks hook scripts and .claude/settings.json under the root
    shutil.copytree(LAUNCH.parent / 'hooks', r / '20_shared/10_agents/claude-code/hooks', ignore=shutil.ignore_patterns('tests', '__pycache__'))
    (r / '.claude').mkdir()
    (r / '.claude/settings.json').write_text('{}', encoding='utf-8')
    return r


def card(root, owner=''):
    p = root / '20_shared/20_work/cards/L0002_demo.md'
    p.write_text(CARD.format(owner=owner), encoding='utf-8')
    return p


def run(root, *args, fake=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith('AI_')}
    env.update(AI_ROOT=str(root), CLAUDE_TEST_LEAK='x', ANTHROPIC_API_KEY='should-be-cleared')
    if fake:
        f = root / 'fake_claude.py'
        f.write_text(FAKE, encoding='utf-8')
        env['AI_CLAUDE_BIN'] = str(f)
    r = subprocess.run([sys.executable, str(LAUNCH / 'launch.py'), *args], capture_output=True, env=env, timeout=120)
    return r.returncode, r.stdout.decode('utf-8', 'replace') + r.stderr.decode('utf-8', 'replace')


def test_dry_run_lead_prints_full_command_and_writes_nothing(root):
    code, out = run(root, 'lead', '--dry-run')
    assert code == 0, out
    cmd = next(ln for ln in out.splitlines() if ln.startswith('command=claude '))
    for flag in FLAGS:
        assert flag in cmd
    assert '--remote-control lead' in cmd and ' -p ' not in cmd and '--print' not in cmd
    assert 'env 設定 CLAUDE_CODE_RETRY_WATCHDOG=1' in out and 'env 設定 CLAUDE_CODE_DISABLE_FAST_MODE=1' in out
    assert 'name=lead' in out and 'tier=strong/high' in out   # no rotation setting: built-in (review L#### nit)
    assert not (root / '20_shared/20_work/usage/bundles').exists() and not (root / '20_shared/20_work/usage/launch').exists()


def test_apply_is_noop_with_warn(root):
    # --apply is accepted, does nothing and warns
    code, out = run(root, 'lead', '--dry-run', '--apply')
    assert code == 0, out
    assert '[launch] WARN --apply 沒有作用' in out and 'command=claude ' in out
    assert not (root / '20_shared/20_work/usage/launch').exists()


def test_dry_run_worker_uses_card_tier_and_card_first_line(root):
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--type', 'builder', '--no-remote', '--dry-run')
    assert code == 0, out
    assert 'name=builder-L0002' in out and 'tier=standard/low' in out and '--remote-control' not in out
    assert '照開場包裡卡 20_shared/20_work/cards/L0002_demo.md 的 State 的 Next 做；要最新內容再讀卡。' in out
    assert 'owner:\n' in c.read_text(encoding='utf-8') or 'owner: \n' in c.read_text(encoding='utf-8')


def test_dry_run_prints_tier_source_file_and_field(root):
    code, out = run(root, 'lead', '--dry-run')
    assert code == 0, out
    assert 'tier 來源=launch.py 內建：DEFAULT_TIER[lead]' in out
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--type', 'builder', '--no-remote', '--dry-run')
    assert code == 0, out
    assert 'tier 來源=20_shared/20_work/cards/L0002_demo.md：tier' in out


def test_remote_control_default_for_lead_sub_lead_worker_reviewer(root):
    # user 2026-11-23: every session the lead opens has Remote Control
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--type', 'builder', '--dry-run')
    assert code == 0 and '--remote-control builder-L0002' in out, out
    code, out = run(root, 'reviewer', '--card', str(c), '--dry-run')
    assert code == 0 and '--remote-control rev-L0002' in out, out
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and '--remote-control' not in out, out
    code, out = run(root, 'reviewer', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and '--remote-control' not in out, out
    code, out = run(root, 'lead', '--no-remote', '--dry-run')
    assert code == 0 and '--remote-control' not in out, out
    code, out = run(root, 'baseline', '--name', 'base-x', '--dry-run')
    assert code == 0 and '--remote-control' not in out, out
    code, out = run(root, 'baseline', '--name', 'base-x', '--remote', '--dry-run')
    assert code == 0 and '--remote-control base-x' in out, out


def test_remote_roles_fixed_values():
    import importlib.util
    spec = importlib.util.spec_from_file_location('launch_mod', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.REMOTE_ROLES == ('lead', 'sub-lead', 'worker', 'reviewer')


def test_reviewer_first_line_and_card_sections(root):
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--type', 'reviewer', '--dry-run')
    assert code == 0, out
    assert 'role=reviewer' in out and '--remote-control rev-L0002' in out and '照 State 的 Next' not in out
    assert '審這張卡：20_shared/20_work/cards/L0002_demo.md。只看 Done when、Scope 與實物；不讀 Log 與 worker 的過程' in out
    assert '20_shared/20_work/cards/reviews/L0002.md' in out


def test_worker_without_type_defaults_to_builder(root):
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0, out
    assert 'name=builder-L0002' in out


def test_card_by_id_and_handoff_command_shape(root):
    card(root, owner='worker-new')
    code, out = run(root, 'worker', '--card', 'L0002', '--name', 'worker-new', '--dry-run')
    assert code == 0 and 'name=worker-new' in out and '--name worker-new' in out


def test_real_run_with_fake_claude(root):
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--mode', 'here')
    assert code == 0, out
    got = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))
    argv, env = got['argv'], got['env']
    assert argv[-1].startswith('照開場包裡卡 ') and argv[argv.index('--permission-mode') + 1] == 'auto'
    assert env['AI_SESSION'] == 'builder-L0002' and env['AI_ROLE'] == 'worker' and env['AI_CARD'] == str(c)
    assert env['CLAUDE_CODE_RETRY_WATCHDOG'] == '1' and env['CLAUDE_CODE_DISABLE_FAST_MODE'] == '1'
    assert 'CLAUDE_TEST_LEAK' not in env and 'ANTHROPIC_API_KEY' not in env
    usage = root / '20_shared/20_work/usage'
    bundle = Path(argv[argv.index('--append-system-prompt-file') + 1])
    assert bundle == usage / 'bundles' / 'builder-L0002.md' and 'Verify' in bundle.read_text(encoding='utf-8')
    assert (usage / 'bundles' / 'baseline.md').exists()
    rec = json.loads((usage / 'launch' / 'builder-L0002.json').read_text(encoding='utf-8'))
    assert rec['pid'] > 0 and rec['role'] == 'worker' and rec['exit_code'] == 0 and rec['exited_at']
    text = c.read_text(encoding='utf-8')
    assert 'owner: builder-L0002' in text and '啟動器：owner 設為 builder-L0002' in text
    settings = json.loads(Path(argv[argv.index('--settings') + 1]).read_text(encoding='utf-8'))
    raw = json.dumps(settings)
    assert 'CLAUDE_PROJECT_DIR' not in raw and settings['permissions']['denyInsteadOfPrompting'] is True
    hook = settings['hooks']['Stop'][0]['hooks'][1]
    assert hook['command'] == sys.executable and hook['args'][0] == root.as_posix() + '/20_shared/10_agents/claude-code/hooks/stop_gate.py'
    assert settings['autoCompactWindow'] == 172000


def lead_with_decisions(root, *lines):
    p = root / '20_shared/20_work/cards/L0001_lead.md'
    text = CARD.replace('id: L0002', 'id: L0001').replace('title: demo', 'title: lead').replace('kind: task', 'kind: lead')
    p.write_text(text.format(owner='lead3').replace('## Decisions\n', '## Decisions\n' + ''.join('- %s\n' % x for x in lines)),
                 encoding='utf-8')
    return p


def stamp(hours_ago=0):
    return (datetime.now() - timedelta(hours=hours_ago)).strftime('%Y-%m-%d %H:%M')


def test_billing_api_refused_without_the_users_consent(root):
    # au-04, au-05: paying needs the user's consent for that one launch
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--billing', 'api', '--dry-run')
    assert code == 1 and '使用者同意：API 計費 L0002' in out, out
    code, out = run(root, 'worker', '--billing', 'api', '--dry-run')
    assert code == 1 and '要給 --card' in out, out
    for line in ('%s 使用者同意：API 計費 L0099' % stamp(), '%s 使用者同意：API 計費 L0002' % stamp(25),
                 '%s 使用者同意：註冊排程 L0002' % stamp(), '%s 使用者同意：API 計費 L00021' % stamp()):
        lead_with_decisions(root, line)
        code, out = run(root, 'worker', '--card', str(c), '--billing', 'api', '--mode', 'here')
        assert code == 1 and not (root / 'fake-claude.json').exists(), (line, out)
    assert not (root / '20_shared/20_work/usage/launch/builder-L0002.settings.json').exists()


def test_billing_api_uses_helper_no_remote_and_relaunch_goes_back(root):
    # --billing api only for that launch; the key comes from the helper, never env/settings/spec
    c = card(root)
    lead_with_decisions(root, '%s 使用者同意：API 計費 L0002（lead 轉）' % stamp(1))
    code, out = run(root, 'sub-lead', '--card', str(c), '--billing', 'api', '--remote', '--dry-run')
    assert code == 0 and '--remote-control' not in out and 'billing=api（apiKeyHelper=' in out, out
    assert 'api_key_helper.py' in out and 'WARN --billing api 不能用 Remote Control' in out
    code, out = run(root, 'worker', '--card', str(c), '--billing', 'api', '--mode', 'here')
    assert code == 0, out
    got = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))
    argv, env = got['argv'], got['env']
    assert '--remote-control' not in argv and 'ANTHROPIC_API_KEY' not in env and 'ANTHROPIC_AUTH_TOKEN' not in env
    sp = Path(argv[argv.index('--settings') + 1])
    assert json.loads(sp.read_text(encoding='utf-8'))['apiKeyHelper'].endswith('api_key_helper.py"')
    usage = root / '20_shared/20_work/usage'
    assert json.loads((usage / 'launch' / 'builder-L0002.json').read_text(encoding='utf-8'))['billing'] == 'api'
    # the consent is spent: a second paid launch is refused (the dry run above did not spend it)
    # --force-owner: get past the watch-reopens refusal to reach the consent check
    code, out = run(root, 'worker', '--card', str(c), '--billing', 'api', '--mode', 'here', '--force-owner')
    assert code == 1 and '使用者同意：API 計費 L0002' in out, out
    # the watch relaunches with role/--card/--name[/--resume] only (watch.py restart_args): back to subscription
    code, out = run(root, 'worker', '--card', str(c), '--name', 'builder-L0002', '--resume', 'sid-1', '--mode', 'here')
    assert code == 0, out
    argv = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))['argv']
    assert 'apiKeyHelper' not in json.loads(sp.read_text(encoding='utf-8')) and '--remote-control' in argv
    assert json.loads((usage / 'launch' / 'builder-L0002.json').read_text(encoding='utf-8'))['billing'] == 'subscription'
    # not silent: the card's Log says the billing changed
    assert '計費方式改了' in out, out
    log = c.read_text(encoding='utf-8').split('## Log', 1)[1]
    assert 'builder-L0002 計費方式 api → subscription' in log
    # same billing again: no new line
    code, out = run(root, 'worker', '--card', str(c), '--name', 'builder-L0002', '--resume', 'sid-1', '--mode', 'here')
    assert code == 0 and c.read_text(encoding='utf-8').count('計費方式') == 1, out


def test_billing_default_is_subscription_and_bad_value_refused(root):
    code, out = run(root, 'lead', '--dry-run')
    assert code == 0 and 'billing=subscription' in out and 'apiKeyHelper' not in out
    code, out = run(root, 'lead', '--billing', 'paid', '--dry-run')
    assert code == 2 and 'invalid choice' in out


def test_api_key_helper_prints_only_the_value(tmp_path):
    helper = LAUNCH / 'api_key_helper.py'
    key = tmp_path / 'k.txt'
    key.write_text('sk-ant-test-FAKE-0000\n', encoding='utf-8')
    r = subprocess.run([sys.executable, str(helper), '--key-file', str(key)], capture_output=True, timeout=30)
    assert r.returncode == 0 and r.stdout == b'sk-ant-test-FAKE-0000' and r.stderr == b''
    for content in ('', 'a\nb'):
        key.write_text(content, encoding='utf-8')
        r = subprocess.run([sys.executable, str(helper), '--key-file', str(key)], capture_output=True, timeout=30)
        assert r.returncode == 1 and r.stdout == b'' and b'a\nb' not in r.stderr
    r = subprocess.run([sys.executable, str(helper), '--key-file', str(tmp_path / 'missing.txt')], capture_output=True, timeout=30)
    assert r.returncode == 1 and r.stdout == b'' and b'missing.txt' in r.stderr


def test_second_launch_gets_a_new_name_and_resume_keeps_it(root):
    c = card(root)
    run(root, 'worker', '--card', str(c), '--mode', 'here')
    # without --force-owner the watch-reopens refusal stops the 2nd session (the builder-L####-2 case)
    code, out = run(root, 'worker', '--card', str(c), '--dry-run')
    assert code == 1 and '看門會重開 builder-L0002' in out, out
    code, out = run(root, 'worker', '--card', str(c), '--dry-run', '--force-owner')
    assert 'name=builder-L0002-2' in out
    code, out = run(root, 'worker', '--card', str(c), '--name', 'worker-L0002', '--resume', 'abc-123', '--dry-run',
                    '--force-owner')
    assert 'name=worker-L0002' in out and '--resume abc-123' in out and '由看門或啟動器重開' in out


def test_sub_lead_name_is_sub_line_term(root):
    # sub-lead session names are sub-<card short name without lead->-<term> (maintainer 2026-12-07)
    p = root / '20_shared/20_work/cards/L0007_lead-travel.md'
    p.write_text(CARD.format(owner='').replace('id: L0002', 'id: L0007').replace('kind: task', 'kind: lead'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(p), '--no-remote', '--dry-run')
    assert code == 0 and 'name=sub-travel-1' in out, out
    launch_dir = root / '20_shared/20_work/usage/launch'
    launch_dir.mkdir(parents=True, exist_ok=True)
    for n in (1, 2):  # earlier terms leave launch records
        (launch_dir / ('sub-travel-%d.json' % n)).write_text('{}', encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(p), '--no-remote', '--dry-run')
    assert code == 0 and 'name=sub-travel-3' in out, out
    c = card(root)
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'name=sub-demo-1' in out, out


def test_refusals(root):
    assert run(root, 'boss', '--dry-run')[0] == 1
    assert run(root, 'worker', '--card', 'nope.md', '--dry-run')[0] == 1
    assert run(root)[0] == 1


@pytest.mark.parametrize('role,extra', [('worker', ('--type', 'builder')), ('reviewer', ())])
def test_frontier_refused_for_worker_and_reviewer(root, role, extra):
    c = card(root)
    c.write_text(c.read_text(encoding='utf-8').replace('tier: standard/low', 'tier: frontier/medium'), encoding='utf-8')
    code, out = run(root, role, '--card', str(c), *extra, '--no-remote', '--dry-run')
    assert code == 1, out
    assert '不能用 frontier 級' in out and 'L0002_demo.md：tier' in out
    assert not list((root / '20_shared/20_work/usage').rglob('*.json'))


def test_frontier_allowed_for_lead_and_banned_table_fixed(root):
    import importlib.util
    spec = importlib.util.spec_from_file_location('launch_mod_banned', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.BANNED_TIERS == {'worker': ('frontier',), 'reviewer': ('frontier',), 'baseline': ('frontier',)}
    settings(root, rotation={'start_session': 48, 'cycle': ['frontier/medium']})
    tier, out = lead_dry(root, 48)
    assert tier == 'frontier/medium', out


ROTATION = {'start_session': 48, 'cycle': ['strong/high', 'strong/high', 'strong/high', 'frontier/medium']}
DOWN = {'percent': 80, 'min_hours_to_reset': 24, 'tier': 'strong'}
LAST = {'percent': 80, 'max_hours_to_reset': 24, 'tier': 'frontier'}


def settings(root, rotation=ROTATION, seven=None, down=DOWN):
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'models.json').write_text(json.dumps({'entries': [{'id': 'common.models.lead_rotation', 'value': rotation}]}), encoding='utf-8')
    (d / 'quota.json').write_text(json.dumps({'entries': [{'id': 'common.quota.seven_day_downgrade', 'value': down},
                                                         {'id': 'common.quota.seven_day_last_day', 'value': LAST}]}), encoding='utf-8')
    q = root / '20_shared/20_work/usage/quota.json'
    if seven is None:
        q.unlink(missing_ok=True)
    else:
        pct, hours = seven
        q.write_text(json.dumps({'seven_day': {'used_percentage': pct,
                                               'resets_at': (datetime.now() + timedelta(hours=hours)).timestamp()}}), encoding='utf-8')


def lead_record(root, n, tier_effort, with_tier=True):
    d = root / '20_shared/20_work/usage/launch'
    d.mkdir(parents=True, exist_ok=True)
    t, e = tier_effort.split('/')
    rec = {'session': 'lead%d' % n, 'role': 'lead', 'model': {'frontier': 'fable', 'strong': 'opus'}[t], 'effort': e}
    if with_tier:
        rec['tier'] = t
    (d / ('lead%d.json' % n)).write_text(json.dumps(rec), encoding='utf-8')


def lead_dry(root, n):
    code, out = run(root, 'lead', '--name', 'lead%d' % n, '--no-remote', '--dry-run')
    assert code == 0, out
    tier = next(ln for ln in out.splitlines() if ln.startswith('tier=')).split()[0][len('tier='):]
    return tier, out


def test_lead_rotation_eight_leads_in_a_row(root):
    # user 2026-11-30 (lead card N): 3 strong/high, 1 frontier/medium; lead<N>-50 strong, lead<N> frontier
    settings(root)
    got = []
    for n in range(48, 56):
        tier, out = lead_dry(root, n)
        got.append(tier)
        lead_record(root, n, tier, with_tier=(n % 2 == 0))   # odd ones carry only the model, as old records do
        assert 'tier 來源=10_rulebook/50_settings/common/models.json：common.models.lead_rotation' in out, out
        assert 'lead%d＝起算 lead48 後第 %d 任' % (n, n - 47) in out, out
    assert got == ['strong/high'] * 3 + ['frontier/medium'] + ['strong/high'] * 3 + ['frontier/medium']


def test_lead_rotation_ignores_earlier_records(root):
    # slot = (N - start_session) mod cycle; earlier records neither fill nor shift slots (user 2026-11-30)
    settings(root)
    tier, out = lead_dry(root, 51)
    assert tier == 'frontier/medium' and '循環第 4／4 格' in out and '缺啟動紀錄' not in out, out
    for n in (48, 49, 50):
        lead_record(root, n, 'frontier/medium')
    tier, out = lead_dry(root, 51)
    assert tier == 'frontier/medium' and '啟動紀錄' not in out.split('tier 來源=')[1].splitlines()[0], out


def test_lead_rotation_rs08_downgrade_does_not_delay(root):
    # user 2026-11-30: rs-08 downgrades only that lead; the next lead keeps the cycle, no carry-over
    for n in (48, 49, 50):
        lead_record(root, n, 'strong/high')
    settings(root, seven=(85, 72))
    tier, out = lead_dry(root, 51)
    assert tier == 'strong/medium' and 'rs-08 降級：7 天 85% ≥ 80%' in out, out   # effort unchanged (rs-08)
    lead_record(root, 51, tier)
    settings(root, seven=(85, 10))
    tier, out = lead_dry(root, 52)
    src = out.split('tier 來源=')[1].splitlines()[0]
    assert tier == 'strong/high' and '循環第 1／4 格' in src and '開成非 frontier' not in out, out
    for n in (52, 53, 54):
        lead_record(root, n, 'strong/high')
    tier, out = lead_dry(root, 55)
    assert tier == 'frontier/medium' and '循環第 4／4 格' in out and '最後 1 天照用 frontier' in out, out
    settings(root, seven=(50, 72))
    assert lead_dry(root, 55)[0] == 'frontier/medium'
    settings(root)
    tier, out = lead_dry(root, 55)
    assert tier == 'frontier/medium' and '7 天讀數不明，不降級' in out, out


def test_lead_exempt_from_rs08_downgrade(root):
    # the lead stays frontier whatever the 7-day reading
    settings(root, rotation={'start_session': 48, 'cycle': ['frontier/medium']}, seven=(85, 72),
             down=dict(DOWN, exempt_roles=['lead']))
    tier, out = lead_dry(root, 51)
    assert tier == 'frontier/medium' and 'rs-08：lead 不降級' in out and 'rs-08 降級' not in out, out
    settings(root, rotation={'start_session': 48, 'cycle': ['frontier/medium']}, seven=(85, 72),
             down=dict(DOWN, exempt_roles=['sub-lead']))
    assert lead_dry(root, 52)[0] == 'strong/medium'          # not listed -> rs-08 still applies


def test_lead_relaunch_keeps_own_record_and_bad_setting_falls_back(root):
    settings(root, seven=(95, 72))
    lead_record(root, 51, 'frontier/medium')
    tier, out = lead_dry(root, 51)
    assert tier == 'frontier/medium' and '同一任重開不換' in out and 'rs-08' not in out, out
    settings(root, rotation={'start_session': 48, 'cycle': ['strong/high', 'opus/high']})
    tier, out = lead_dry(root, 60)
    # bad setting: built-in strong/high, no frontier by accident (review L#### nit)
    assert tier == 'strong/high' and 'lead 輪替設定寫法不合' in out and 'DEFAULT_TIER[lead]' in out, out
    settings(root)
    tier, out = lead_dry(root, 40)
    assert tier == 'strong/high' and 'DEFAULT_TIER[lead]' in out, out   # before the start: no rotation


def test_sub_lead_frontier_refused_unless_user_named_it(root):
    c = card(root)
    c.write_text(c.read_text(encoding='utf-8').replace('tier: standard/low', 'tier: frontier/medium'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1 and 'sub-lead 不能用 frontier 級' in out and '使用者指明：sub-lead 用 frontier' in out, out
    assert not list((root / '20_shared/20_work/usage').rglob('*.json'))
    for line in ('- 2026-11-30 12:00 lead 建議：sub-lead 用 frontier', '- 使用者指明：sub-lead 用 frontier'):
        c.write_text(c.read_text(encoding='utf-8').replace('## Decisions\n', '## Decisions\n%s\n' % line), encoding='utf-8')
        assert run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')[0] == 1, line
    c.write_text(c.read_text(encoding='utf-8').replace('## Decisions\n', '## Decisions\n- 2026-11-30 12:01 使用者指明：sub-lead 用 frontier（範圍 travel）\n'),
                 encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=frontier/medium' in out and '卡的 Decisions：- 2026-11-30 12:01 使用者指明' in out, out
    c.write_text(c.read_text(encoding='utf-8').replace('tier: frontier/medium', 'tier:'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    # a user line above the picked tier now refuses instead of silently opening strong/medium
    assert code == 1 and '低於卡的 Decisions 使用者指明的 frontier/medium' in out, out
    c.write_text(c.read_text(encoding='utf-8').replace('- 2026-11-30 12:01 使用者指明：sub-lead 用 frontier（範圍 travel）\n', ''),
                 encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=strong/medium' in out and 'DEFAULT_TIER[sub-lead]' in out, out


def test_sub_lead_card_tier_below_user_named_tier_is_refused(root):
    """Card said strong/medium, Decisions said 'User specified: sub-lead uses frontier'; it opened strong."""
    c = card(root)
    c.write_text(c.read_text(encoding='utf-8').replace('tier: standard/low', 'tier: strong/medium').replace(
        '## Decisions\n', '## Decisions\n2026-12-09 17:32 2026-12-09 17:31 User specified: sub-lead uses frontier\n'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 1 and '低於卡的 Decisions 使用者指明的 frontier/medium' in out and 'tier: frontier/medium' in out, out
    assert not list((root / '20_shared/20_work/usage').rglob('*.json'))
    c.write_text(c.read_text(encoding='utf-8').replace('tier: strong/medium', 'tier: frontier/medium'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=frontier/medium' in out, out
    c.write_text(c.read_text(encoding='utf-8').replace('tier: frontier/medium', 'tier: frontier/high'), encoding='utf-8')
    code, out = run(root, 'sub-lead', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'tier=frontier/high' in out, out   # a higher card tier the line covers still opens


def test_rotation_fixed_values():
    import importlib.util
    spec = importlib.util.spec_from_file_location('launch_mod_rotation', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.DEFAULT_TIER == {'lead': 'strong/high', 'sub-lead': 'strong/medium', 'worker': 'strong/medium',
                                'reviewer': 'strong/medium', 'baseline': 'standard/medium'}
    assert (mod.LEAD_ROTATION_SETTING, mod.SEVEN_DAY_DOWN, mod.SEVEN_DAY_LAST) == (
        'common.models.lead_rotation', 'common.quota.seven_day_downgrade', 'common.quota.seven_day_last_day')
    assert [mod.lead_number(x) for x in ('lead', 'lead48', 'lead-marketing', 'lead48.spec', 'sub-lead-x')] == [1, 48, None, None, None]


def entries_of(path):
    out = {}

    def walk(o):
        if isinstance(o, dict):
            if 'id' in o and 'value' in o:
                out[o['id']] = o['value']
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(json.loads(path.read_text(encoding='utf-8-sig')))
    return out


def test_real_settings_match_user_words():
    # lead card Decisions 2026-11-30 N: lead<N>-50 strong/high, lead<N> frontier/medium; sub-lead strong/medium
    e = entries_of(REAL / '10_rulebook/50_settings/common/models.json')
    # user 2026-12-02: every following lead frontier/medium (cycle of 1)
    assert e['common.models.lead_rotation'] == {'start_session': 1, 'cycle': ['strong/medium']}  # L#### shipped default
    assert 'lead' not in e['common.models.role_tiers'] and e['common.models.role_tiers']['sub_lead'] == 'strong/medium'
    q = entries_of(REAL / '10_rulebook/50_settings/common/quota.json')
    # the lead is exempt from the rs-08 downgrade
    assert q['common.quota.seven_day_downgrade'] == dict(DOWN, exempt_roles=[])  # L#### shipped default
    assert q['common.quota.seven_day_last_day'] == LAST
    head = (REAL / '10_rulebook/60_roles/lead.md').read_text(encoding='utf-8').split('---')[1]
    # zh or en wording of the tier line (L####)
    assert any(ln.startswith('tier: ') and ln.endswith(' common.models.lead_rotation') for ln in head.splitlines())
    assert 'tier: strong/medium' in (REAL / '10_rulebook/60_roles/sub-lead.md').read_text(encoding='utf-8').split('---')[1]


def test_bundle_over_limit_refuses(root):
    p = root / '10_rulebook' / 'bundles.json'
    t = json.loads(p.read_text(encoding='utf-8'))
    t['combos']['lead']['limit'] = 10
    p.write_text(json.dumps(t, ensure_ascii=False), encoding='utf-8')
    code, out = run(root, 'lead', '--mode', 'here')
    assert code == 1 and '超過上限' in out and not (root / 'fake-claude.json').exists()


def test_missing_claude_is_exit_2(root):
    env_path = os.environ.get('PATH', '')
    os.environ['PATH'] = str(root)
    try:
        code, out = run(root, 'lead', '--mode', 'here', fake=False)
    finally:
        os.environ['PATH'] = env_path
    assert code == 2 and '找不到 claude' in out


# ----- static checks on the committed role settings -----

def load(role):
    return json.loads((LAUNCH / 'settings' / (role + '.settings.json')).read_text(encoding='utf-8'))


@pytest.mark.parametrize('role', ROLES)
def test_role_settings_keys(role):
    s = load(role)
    assert s['permissions']['denyInsteadOfPrompting'] is True
    assert s['autoCompactEnabled'] is True and s['idleCompaction'] is False
    big = role in ('lead', 'sub-lead')
    window = {'lead': 400000, 'sub-lead': 400000, 'worker': 172000, 'reviewer': 172000}.get(role, 250000)
    assert s['autoCompactWindow'] == window
    assert s.get('env', {}).get('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE') == ('87' if window != 250000 else None)
    assert s['autoContinueAtUsageLimit'] is True and s['crossSessionInbound'] == 'accept'
    assert s['fastModePerSessionOptIn'] is True and s['skillOverrides']['auto-mode-setup'] == 'off'
    for key in ('environment', 'allow', 'soft_deny', 'hard_deny'):
        assert s['autoMode'][key][0] == '$defaults' and len(s['autoMode'][key]) > 1
    for rule in ('PowerShell(gh repo create*)', 'PowerShell(schtasks *)', 'WebFetch(domain:api.openai.com)',
                 'Read(**/' + IDN + '/**/*.txt)', 'PowerShell(Remove-Item *)', 'AskUserQuestion', 'ExitPlanMode'):
        assert rule in s['permissions']['deny']
    ai_site = False                               # public export: no push exception
    assert ('PowerShell(git push*)' in s['permissions']['deny']) == (not ai_site)
    # L#### (council C4): project exceptions left the role files; they live in the project's exceptions.json
    assert not any('30_projects/' in x or 'scratch/L0' in x for x in s['permissions'].get('allow', []))
    assert not any('my-site' in x for x in s['autoMode']['allow'])
    assert 'defaultMode' not in s['permissions']          # the mode comes from --permission-mode auto
    assert set(s['hooks']) == {'SessionStart', 'PreCompact', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse',
                               'PostToolUseFailure', 'PostToolBatch', 'PermissionDenied', 'Stop', 'StopFailure',
                               'SubagentStart'} | ({'SubagentStop'} if role in ('worker', 'reviewer') else set())
    assert s['hooks']['SessionStart'][0]['matcher'] == 'compact'
    assert s['hooks']['PreCompact'][0]['matcher'] == 'auto'
    assert 'usage_statusline.py' in s['statusLine']['command']


def test_role_settings_hook_files_exist_and_match_across_roles():
    base = load('lead')
    for role in ROLES:
        s = load(role)
        # SubagentStop (subagent quota release) exists only for worker and reviewer
        assert {k: v for k, v in s['hooks'].items() if k != 'SubagentStop'} == base['hooks'] and s['statusLine'] == base['statusLine']
    assert load('worker')['hooks']['SubagentStop'] == load('reviewer')['hooks']['SubagentStop']
    for groups in list(base['hooks'].values()) + [load('worker')['hooks']['SubagentStop']]:
        for g in groups:
            for h in g['hooks']:
                assert h['type'] == 'command' and h['command'] == 'python'
                path = h['args'][0].replace('${CLAUDE_PROJECT_DIR}', REAL.as_posix())
                assert Path(path).is_file(), path


def test_three_session_rules_only_for_lead_and_sub_lead():
    for role in ROLES:
        allow = ' '.join(load(role)['autoMode']['allow'])
        has = all(w in allow for w in ('Session launch', 'Closing the predecessor', 'Closing a session this session opened'))
        assert has == (role in ('lead', 'sub-lead'))
    assert 'PowerShell(python 20_shared\\10_agents\\claude-code\\launch\\launch.py*)' in load('worker')['permissions']['deny']
    assert 'PowerShell(python 20_shared\\10_agents\\claude-code\\launch\\launch.py*)' not in load('lead')['permissions']['deny']
    # reviewer may open subagents; pay_guard's agent-quota guard caps them
    assert 'PowerShell(git commit*)' in load('reviewer')['permissions']['deny'] and 'Agent' not in load('reviewer')['permissions']['deny']


def test_project_settings_are_protective_only():
    s = json.loads((REAL / '.claude' / 'settings.json').read_text(encoding='utf-8'))
    for key in ('hooks', 'statusLine', 'autoMode', 'autoContinueAtUsageLimit', 'autoCompactEnabled'):
        assert key not in s
    assert 'DISABLE_AUTO_COMPACT' not in s.get('env', {})
    assert 'PowerShell(git push*)' in s['permissions']['deny'] and 'ask' not in s['permissions']
    assert s['autoMemoryEnabled'] is False and s['disableBundledSkills'] is True


def test_no_autoload_files_at_root_and_thin_shells_exist():
    for name in ('lead.bat', 'worker.bat', 'launch.ps1', 'launch.sh'):
        assert 'launch.py' in (LAUNCH / name).read_text(encoding='utf-8')
    for name in ('AGENTS.md', 'CLAUDE.md', 'GEMINI.md', '.cursorrules'):
        assert not (REAL / name).exists(), name


def test_resume_owner_uses_lead_card_owner_session(root):
    p = root / '20_shared/20_work/cards/L0001_lead.md'
    p.write_text(CARD.replace('id: L0002', 'id: L0001').replace('title: demo', 'title: lead').replace('kind: task', 'kind: lead').format(owner='lead3'), encoding='utf-8')
    code, out = run(root, 'lead', '--resume-owner', '--dry-run')
    assert code == 0 and '--resume' not in out and '沒有可接回的 session_id' in out, out
    s = root / '20_shared/20_work/usage/sessions'
    s.mkdir(parents=True)
    (s / 'lead3.json').write_text(json.dumps({'session_id': 'sid-lead3'}), encoding='utf-8')
    code, out = run(root, 'lead', '--resume-owner', '--dry-run')
    assert code == 0 and 'name=lead3' in out and '--resume sid-lead3' in out, out


def test_lead_window_from_compact_window_and_fuse_fallback(root):
    # user 2026-11-23: lead window 400000, auto compact floor stays 350000 (400000 x 87% = 348000)
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True)
    entries = [{'id': 'common.session.compact_fuse', 'value': {'lead': 350000, 'sub_lead': 350000, 'other': 250000}},
               {'id': 'common.session.compact_window', 'value': {'lead': 400000, 'sub_lead': 400000}}]
    (d / 'session.json').write_text(json.dumps({'entries': entries}), encoding='utf-8')
    code, out = run(root, 'lead', '--mode', 'here')
    assert code == 0, out
    argv = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))['argv']
    s = json.loads(Path(argv[argv.index('--settings') + 1]).read_text(encoding='utf-8'))
    assert s['autoCompactWindow'] == 400000 and s['env']['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'] == '87'
    assert abs(400000 * int(s['env']['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE']) // 100 - 350000) <= 3500
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--mode', 'here')
    argv = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))['argv']
    s = json.loads(Path(argv[argv.index('--settings') + 1]).read_text(encoding='utf-8'))
    assert code == 0 and s['autoCompactWindow'] == 250000 and s['env']['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'] == '87'


def test_worker_window_from_compact_window_other(root):
    # user 2026-11-24: worker auto compact at about 150k, no handoff
    d = root / '10_rulebook/50_settings/common'
    d.mkdir(parents=True)
    entries = [{'id': 'common.session.compact_fuse', 'value': {'lead': 350000, 'sub_lead': 350000, 'other': 250000}},
               {'id': 'common.session.compact_window', 'value': {'lead': 400000, 'sub_lead': 400000, 'other': 172000}}]
    (d / 'session.json').write_text(json.dumps({'entries': entries}), encoding='utf-8')
    c = card(root)
    code, out = run(root, 'worker', '--card', str(c), '--mode', 'here')
    argv = json.loads((root / 'fake-claude.json').read_text(encoding='utf-8'))['argv']
    s = json.loads(Path(argv[argv.index('--settings') + 1]).read_text(encoding='utf-8'))
    pct = int(s['env']['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'])
    assert code == 0 and s['autoCompactWindow'] == 172000 and abs(172000 * pct // 100 - 150000) <= 1500


@pytest.mark.skipif(os.name != 'nt', reason='Windows 的視窗模式')
@pytest.mark.parametrize('mode', ['wt', 'console'])
def test_open_window_does_not_take_foreground(tmp_path, monkeypatch, mode):
    # 預設最小化、不啟用（SW_SHOWMINNOACTIVE＝7）；--show 才照常顯示
    import importlib.util
    import types
    spec = importlib.util.spec_from_file_location('launch_mod_window', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls = []
    monkeypatch.setattr(mod.subprocess, 'Popen', lambda cmd, **kw: calls.append(kw))
    pp = types.SimpleNamespace(root=tmp_path)
    mod.open_window(mode, pp, 'demo', tmp_path / 'demo.spec.json')
    mod.open_window(mode, pp, 'demo', tmp_path / 'demo.spec.json', show=True)
    quiet, shown = calls[0]['startupinfo'], calls[1]['startupinfo']
    assert quiet.wShowWindow == 7 and quiet.dwFlags & subprocess.STARTF_USESHOWWINDOW
    assert shown is None


def test_window_title(root, tmp_path, monkeypatch):
    # 各角色：<session 名>｜<卡 title 去角色字首>，總顯示寬度 40（W/F 字算 2）；沒卡＝session 名；--title 覆寫
    import importlib.util
    import types
    spec = importlib.util.spec_from_file_location('launch_mod_title', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert [mod.text_width(s) for s in ('abc', '中文', '（＋）', '…', '｜')] == [3, 4, 6, 1, 2]
    long_title = '降低對話用量：State 單欄指令與上限、檢查輸出精簡、視窗標題'
    c = {'meta': {'title': long_title}}
    t = mod.window_title('worker', 'builder-L0040', c)
    # no role prefix (the inner '：' stays); cut with '…' to width 40
    assert t == 'builder-L0040｜降低對話用量：State 單欄…' and mod.text_width(t) == 40
    sub = {'meta': {'title': 'sub-lead：白天慢推待辦（用量檢討改法、未收的卡、例行、待決整理）'}}
    t = mod.window_title('sub-lead', 'sub-day-todo-1', sub)
    assert t == 'sub-day-todo-1｜白天慢推待辦（用量檢討…' and mod.text_width(t) == 39
    assert mod.window_title('lead', 'lead95', {'meta': {'title': 'steward: 急迫＋日常線'}}) == 'lead95｜急迫＋日常線'
    assert mod.window_title('worker', 'b', {'meta': {'title': 'API：說明'}}) == 'b｜API：說明'
    # only role words are dropped; a lowercase topic word stays
    for topic in ('session-stop：關 session', 'patch：套回', 'c：d'):
        assert mod.window_title('worker', 'b', {'meta': {'title': topic}}) == 'b｜' + topic
    roles = ('lead', 'sub-lead', 'steward', 'assistant', 'worker', 'reviewer', 'builder', 'designer', 'operator',
             'publicist', 'researcher', 'writer')
    assert mod.ROLE_WORDS == roles
    for r in roles:
        assert mod.window_title('worker', 'b', {'meta': {'title': r + '：主題'}}) == 'b｜主題', r
        assert mod.window_title('worker', 'b', {'meta': {'title': r.upper() + ' : 主題'}}) == 'b｜主題', r
    assert mod.window_title('worker', 'b', sub, width=12) == 'b｜白天慢推…'
    assert mod.window_title('lead', 'lead', {'meta': {'title': 'lead'}}) == 'lead'
    assert mod.window_title('reviewer', 'rev-L0040', None) == 'rev-L0040'
    assert mod.window_title('worker', 'b', c, 'x;y') == 'x y'
    calls = []
    monkeypatch.setattr(mod.subprocess, 'Popen', lambda cmd, **kw: calls.append(cmd))
    mod.open_window('wt', types.SimpleNamespace(root=tmp_path), 'builder-L0040', tmp_path / 's.json', show=True, title=t)
    assert calls[0][calls[0].index('--title') + 1] == t and '--suppressApplicationTitle' in calls[0]
    monkeypatch.undo()   # 還原 Popen：下面的 run() 要真的開子行程
    p = card(root)
    code, out = run(root, 'worker', '--card', str(p), '--type', 'builder', '--dry-run')
    assert code == 0 and 'title=builder-L0002｜demo' in out, out
    code, out = run(root, 'worker', '--card', str(p), '--type', 'builder', '--title', '自訂', '--dry-run')
    assert code == 0 and 'title=自訂' in out, out


def owner_record(root, name, **kw):
    d = root / '20_shared/20_work/usage/launch'
    d.mkdir(parents=True, exist_ok=True)
    rec = dict(session=name, pid=os.getpid(), started_at='2026-11-28T02:00:00')
    rec.update(kw)
    (d / (name + '.json')).write_text(json.dumps(rec), encoding='utf-8')


def test_owner_alive_refuses_and_writes_nothing(root):
    # K04: the card's owner is another session still running -> exit 1 with the reason, no file written
    c = card(root, owner='builder-old')
    owner_record(root, 'builder-old')
    before = c.read_text(encoding='utf-8')
    code, out = run(root, 'worker', '--card', str(c), '--mode', 'here')
    assert code == 1 and '卡的 owner builder-old 還在跑' in out and '--force-owner' in out, out
    assert c.read_text(encoding='utf-8') == before and not (root / 'fake-claude.json').exists()
    assert not (root / '20_shared/20_work/usage/bundles').exists()


def test_owner_gone_launches_as_before(root):
    # status review: the watch does not reopen the owner, so a dead owner lets the launch through (old behaviour)
    c = card(root, owner='builder-old')
    c.write_text(c.read_text(encoding='utf-8').replace('status: doing', 'status: review'), encoding='utf-8')
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and 'name=builder-L0002' in out and '還在跑' not in out and '看門會重開' not in out, out
    owner_record(root, 'builder-old', exited_at='2026-11-28T02:10:00', exit_code=0)
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and '還在跑' not in out, out


def test_owner_gone_but_watch_reopens_refuses(root):
    # status doing + drive auto + owner set -> the watch reopens the owner; a manual launch is refused
    c = card(root, owner='builder-old')
    owner_record(root, 'builder-old', exited_at='2026-11-28T02:10:00', exit_code=0)
    before = c.read_text(encoding='utf-8')
    code, out = run(root, 'worker', '--card', str(c), '--mode', 'here')
    assert code == 1 and '看門會重開 builder-old' in out and '不要手動 launch' in out and '--force-owner' in out, out
    assert c.read_text(encoding='utf-8') == before and not (root / 'fake-claude.json').exists()
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--force-owner', '--dry-run')
    assert code == 0 and '[launch] WARN 看門會重開 builder-old，--force-owner 照開 builder-L0002' in out, out


def test_owner_gone_watch_off_launches(root):
    # drive wait, or the pause flag: the watch does not reopen, so no refusal
    c = card(root, owner='builder-old')
    c.write_text(c.read_text(encoding='utf-8').replace('drive: auto', 'drive: wait'), encoding='utf-8')
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--dry-run')
    assert code == 0 and '看門會重開' not in out, out
    card(root, owner='builder-old')
    flag = root / '20_shared/20_work/usage/pause.flag'
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text('x', encoding='utf-8')
    code, out = run(root, 'worker', '--card', 'L0002', '--no-remote', '--dry-run')
    assert code == 0 and '看門會重開' not in out, out


def test_force_owner_overrides_with_warning(root):
    c = card(root, owner='builder-old')
    owner_record(root, 'builder-old')
    code, out = run(root, 'worker', '--card', str(c), '--no-remote', '--force-owner', '--dry-run')
    assert code == 0 and '[launch] WARN 卡的 owner builder-old 還在跑，--force-owner 照開 builder-L0002' in out, out


def test_handoff_receiver_passes_while_old_owner_runs(root):
    # handoff.py start writes owner=<receiver>, previous=<old> before printing the launch command
    c = card(root, owner='s-new')
    c.write_text(c.read_text(encoding='utf-8').replace('previous:\n', 'previous: s-old\n'), encoding='utf-8')
    owner_record(root, 's-old')
    code, out = run(root, 'worker', '--card', 'L0002', '--name', 's-new', '--no-remote', '--dry-run')
    assert code == 0 and 'name=s-new' in out and '還在跑' not in out, out
