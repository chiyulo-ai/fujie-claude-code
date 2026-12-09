# Tests for subagent_quota.py and pay_guard's agent-quota guard: peer cap, free tiers, higher tier, model required.
import json
import shutil
from pathlib import Path

import pytest

import common
from conftest import HOOKS, load, run_script

pg = load('pay_guard')
sq = load('subagent_quota')
REPO = Path(HOOKS).resolve().parents[3]
REAL_DENY = REPO / '10_rulebook' / 'denylist.json'
REAL_SESSION = REPO / '10_rulebook' / '50_settings' / 'common' / 'session.json'
SESSION = 'worker-L0001'
QUOTA = {'peer_max': 2, 'free_tiers': ['standard', 'light'],
         'tier_order': ['light', 'standard', 'strong', 'frontier'], 'roles': ['worker', 'reviewer']}
MODELS = {'frontier': ('claude-fable-5-2', 'fable'), 'strong': ('claude-opus-5-5', 'opus'),
          'standard': ('claude-sonnet-5-5', 'sonnet'), 'light': ('claude-haiku-5-5', 'haiku')}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def set_tier(root, tier, session=SESSION):
    write_json(root / '20_shared' / '20_work' / 'usage' / 'launch' / (session + '.json'), {'tier': tier + '/medium'})


@pytest.fixture
def env(root):
    shutil.copy(REAL_DENY, root / '10_rulebook' / 'denylist.json')
    st = root / '10_rulebook' / '50_settings'
    write_json(st / 'common' / 'session.json', {'entries': [
        {'id': sq.SETTING, 'value': QUOTA}, {'id': sq.TTL_SETTING, 'value': 30}]})
    write_json(st / 'agents' / 'claude-code' / 'models.json', {'entries': [
        {'id': 'claude-code.models.' + t, 'value': {'model_id': mid, 'cli_alias': a}} for t, (mid, a) in MODELS.items()]})
    set_tier(root, 'strong')
    return json.loads(REAL_DENY.read_text(encoding='utf-8'))


def payload(**ti):
    ti.setdefault('subagent_type', 'Explore')
    ti.setdefault('prompt', 'x')
    return {'tool_name': 'Agent', 'tool_input': ti, 'tool_use_id': 'u', 'cwd': ''}


def launch(root, data, role='worker', session=SESSION, **ti):
    """pay_guard check (the agent-quota guard records an allowed launch). Returns (blocking item id or None, hint)."""
    pp = common.paths(root)
    p = payload(**ti)
    r = pg.check(pp, data, p, role)
    if r:
        return r[0]['id'], r[1].get('hint', '')
    return None, ''


def stop(atype='Explore'):
    return run_script('subagent_quota', {'hook_event_name': 'SubagentStop', 'agent_id': 'x', 'agent_type': atype})


def peers(root, tier='strong'):
    return sum(1 for r in sq.load(common.paths(root), SESSION) if r['tier'] == tier)


def test_peer_second_passes_third_blocked(root, env):
    assert launch(root, env, model='opus')[0] is None
    assert launch(root, env, model='claude-opus-5-5')[0] is None
    item, hint = launch(root, env, model='opus')
    assert item == 'subagent'
    assert '上限 2' in hint and 'common.session.subagent_quota' in hint


def test_sonnet_fifth_passes(root, env):
    for _ in range(5):
        assert launch(root, env, model='sonnet')[0] is None
    assert launch(root, env, model='haiku')[0] is None
    assert peers(root) == 0   # free tiers are recorded but never count against the peer cap


def test_free_tiers_do_not_use_peer_slots(root, env):
    for _ in range(4):
        launch(root, env, model='sonnet')
    assert launch(root, env, model='opus')[0] is None
    assert launch(root, env, model='opus')[0] is None


def test_higher_tier_blocked(root, env):
    item, hint = launch(root, env, model='fable')
    assert item == 'subagent' and '高於自己' in hint
    assert launch(root, env, model='claude-fable-5-2')[0] == 'subagent'


def test_missing_model_blocked(root, env):
    item, hint = launch(root, env)
    assert item == 'subagent' and '必寫 model' in hint
    assert launch(root, env, model='  ')[0] == 'subagent'
    assert launch(root, env, model='gpt-9')[0] == 'subagent'


def test_lower_than_own_tier_is_free(root, env):
    set_tier(root, 'frontier')
    for _ in range(3):
        assert launch(root, env, model='opus')[0] is None
    assert launch(root, env, model='fable')[0] is None
    assert launch(root, env, model='fable')[0] is None
    assert launch(root, env, model='fable')[0] == 'subagent'


def test_reviewer_same_rules_and_types(root, env):
    set_tier(root, 'strong', 'reviewer-W1')
    assert launch(root, env, 'reviewer', 'reviewer-W1', model='sonnet')[0] is None
    assert launch(root, env, 'reviewer', 'reviewer-W1', model='fable')[0] == 'subagent'
    assert launch(root, env, 'reviewer', 'reviewer-W1', model='sonnet', subagent_type='general-purpose')[0] == 'subagent'


def test_lead_untouched(root, env):
    assert launch(root, env, 'lead', model='fable', subagent_type='general-purpose')[0] is None
    assert launch(root, env, 'lead', subagent_type='general-purpose')[0] is None


def test_unknown_own_tier_only_free(root, env):
    (root / '20_shared' / '20_work' / 'usage' / 'launch' / (SESSION + '.json')).unlink()
    assert launch(root, env, model='sonnet')[0] is None
    assert launch(root, env, model='opus')[0] == 'subagent'


def test_missing_setting_blocks(root, env):
    write_json(root / '10_rulebook' / '50_settings' / 'common' / 'session.json', {'entries': []})
    item, hint = launch(root, env, model='sonnet')
    assert item == 'subagent' and '讀不到' in hint


def test_stop_frees_a_slot(root, env, monkeypatch):
    monkeypatch.setenv('AI_SESSION', SESSION)
    launch(root, env, model='opus')
    launch(root, env, model='opus')
    assert launch(root, env, model='opus')[0] == 'subagent'
    code, out = stop()
    assert code == 0 and out == ''
    assert peers(root) == 1
    assert launch(root, env, model='opus')[0] is None


def test_free_stop_never_frees_a_peer_slot(root, env, monkeypatch):
    # opus Explore + sonnet Explore in one message; the sonnet one ends first
    monkeypatch.setenv('AI_SESSION', SESSION)
    launch(root, env, model='opus')
    launch(root, env, model='sonnet')
    launch(root, env, model='opus')
    stop()
    assert peers(root) == 2
    assert launch(root, env, model='opus')[0] == 'subagent'


def test_stop_only_drops_its_agent_type(root, env, monkeypatch):
    monkeypatch.setenv('AI_SESSION', SESSION)
    launch(root, env, model='opus')
    launch(root, env, model='sonnet', subagent_type='Plan')
    stop('Plan')
    assert peers(root) == 1 and [r['type'] for r in sq.load(common.paths(root), SESSION)] == ['Explore']
    stop('web-fetch')
    assert peers(root) == 1


def test_parallel_launches_respect_cap(root, env):
    # 3 same-tier launches at once; check and record share 1 lock, so only 2 pass
    import threading
    pp = common.paths(root)
    res, gate = [], threading.Barrier(3)

    def go():
        gate.wait()
        res.append(sq.decide(pp, payload(model='opus'), 'worker', SESSION))

    ts = [threading.Thread(target=go) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(r is None for r in res) == [False, True, True]
    assert peers(root) == 2


def test_entries_expire_after_ttl(root, env):
    pp = common.paths(root)
    launch(root, env, model='opus')
    launch(root, env, model='opus')
    rows = sq.load(pp, SESSION)
    for r in rows:
        r['t'] -= 31 * 60
    sq.save(pp, SESSION, rows)
    assert sq.load(pp, SESSION) == []
    assert launch(root, env, model='opus')[0] is None


def test_hook_exits_zero_on_bad_input(root):
    assert run_script('subagent_quota', b'not json')[0] == 0


def test_real_setting_fixed_values():
    data = json.loads(REAL_SESSION.read_text(encoding='utf-8'))
    entries = data.get('entries') if isinstance(data, dict) else data
    v = next(e for e in entries if e.get('id') == sq.SETTING)['value']
    assert v['peer_max'] == 2
    assert v['free_tiers'] == ['standard', 'light']
    assert v['tier_order'] == ['light', 'standard', 'strong', 'frontier']
    assert v['roles'] == ['worker', 'reviewer']


def test_real_denylist_wiring():
    item = next(i for i in json.loads(REAL_DENY.read_text(encoding='utf-8'))['items'] if i['id'] == 'subagent')
    assert item['deny_roles'] == ['baseline']
    kinds = {g.get('kind'): g for g in item['guard']}
    assert kinds['agent-quota']['roles'] == ['worker', 'reviewer']
    assert kinds['agent-types']['roles'] == ['worker', 'reviewer']
    assert kinds['agent-types']['allow'] == ['Explore', 'Plan', 'claude-code-guide', 'web-fetch']
