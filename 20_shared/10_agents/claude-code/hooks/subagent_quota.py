# 用途：worker、reviewer 開子代理的數量閘：同級（與自己同 tier）同時在跑 ≤ peer_max；free_tiers 與低於自己的不限；高於自己擋；沒寫 model 擋
# 用法：PreToolUse 由 pay_guard.py 的 agent-quota 種類呼叫 decide()（加鎖檢查並記帳）；本檔當 hook 跑在 SubagentStop（扣回同 agent_type 最低等級 1 列），stdin 收 JSON
# 結束碼：恆 0；hook 不擋，擋只在 pay_guard；任何錯誤靜默放行（計數多算由 TTL 清）
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SETTING = 'common.session.subagent_quota'
TTL_SETTING = 'common.session.subagent_max_minutes'
TTL_DEFAULT = 30
LOCK_WAIT = 3   # seconds; parallel launches in one message queue on the ledger lock


def config(pp):
    v = common.get_setting(pp, SETTING)
    if not isinstance(v, dict):
        return None
    order = v.get('tier_order')
    if not (isinstance(order, list) and order and isinstance(v.get('peer_max'), int)):
        return None
    return v


def tier_of(pp, model, order):
    """Tier for an Agent `model` value: tier name, CLI alias or model id from claude-code.models.<tier>."""
    if not isinstance(model, str) or not model.strip():
        return None
    m = model.strip().lower()
    for t in order:
        if m == t:
            return t
        spec = common.get_setting(pp, 'claude-code.models.' + t)
        if isinstance(spec, dict) and m in (str(spec.get('cli_alias') or '').lower(),
                                            str(spec.get('model_id') or '').lower()):
            return t
    return None


def own_tier(pp, session, order):
    """Caller tier from its launch record (usage/launch/<session>.json): field tier, else its model."""
    rec = common.read_json(common.launch_file(pp, session), {}) or {}
    t = rec.get('tier') if isinstance(rec, dict) else None
    if isinstance(t, str) and t.split('/')[0] in order:
        return t.split('/')[0]
    return tier_of(pp, rec.get('model') if isinstance(rec, dict) else None, order)


def ledger_path(pp, session):
    return pp.sessions / (common.safe_name(session) + '.subagents.json')


def ttl_seconds(pp):
    return common.setting_int(pp, TTL_SETTING, TTL_DEFAULT) * 60


def fresh(pp, data, now=None):
    """Open entries younger than the TTL; a lost SubagentStop costs at most one TTL of over-count."""
    now = time.time() if now is None else now
    rows = data.get('open') if isinstance(data, dict) else None
    keep = ttl_seconds(pp)
    return [r for r in (rows or []) if isinstance(r, dict) and now - float(r.get('t') or 0) < keep]


def load(pp, session):
    return fresh(pp, common.read_json(ledger_path(pp, session), {}) or {})


def save(pp, session, rows):
    common.write_json(ledger_path(pp, session), {'open': rows})


def classify(pp, payload, role_name, session):
    """(hint, tier, mine): hint is a deny text or None; tier is the launch's tier; mine is the caller's tier."""
    cfg = config(pp)
    if cfg is None:
        return '設定 %s 讀不到或不完整，子代理一律擋。' % SETTING, None, None
    if role_name not in (cfg.get('roles') or []):
        return None, None, None
    ti = payload.get('tool_input') or {}
    order = cfg['tier_order']
    free = cfg.get('free_tiers') or []
    model = ti.get('model')
    if not isinstance(model, str) or not model.strip():
        return '派子代理必寫 model（%s 不限數量）。' % '、'.join(free), None, None
    want = tier_of(pp, model, order)
    if want is None:
        return 'model 認不得：%s。' % model, None, None
    mine = own_tier(pp, session, order)
    if want in free:
        return None, want, mine
    if mine is None:
        return '查不到自己的等級（%s），只能開 %s。' % (common.launch_file(pp, session).name, '、'.join(free)), None, None
    if order.index(want) > order.index(mine):
        return '子代理等級 %s 高於自己 %s，一律擋。' % (want, mine), None, None
    return None, want, mine


def decide(pp, payload, role_name, session):
    """pay_guard kind agent-quota: deny text, or None after recording the launch.

    Check and record happen in 1 locked read-modify-write so parallel launches in one message cannot all
    see a free slot. Every allowed launch of a counted role is recorded (free tiers too), so SubagentStop
    can always drop a row of the right agent_type; a launch a later guard denies stays as over-count until TTL."""
    hint, want, mine = classify(pp, payload, role_name, session)
    if hint or want is None:
        return hint
    cfg = config(pp)
    ti = payload.get('tool_input') or {}
    out = {}

    def claim(data):
        rows = fresh(pp, data)
        n = sum(1 for r in rows if r.get('tier') == mine)
        if want == mine and n >= cfg['peer_max']:
            out['hint'] = ('同級（%s）子代理已 %d 個在跑，上限 %d；改派 %s，或等跑完。'
                           % (mine, n, cfg['peer_max'], '、'.join(cfg.get('free_tiers') or [])))
        else:
            rows.append({'tier': want, 'type': str(ti.get('subagent_type') or 'general-purpose'), 't': time.time()})
        return {'open': rows}

    common.update_json(ledger_path(pp, session), claim, wait=LOCK_WAIT)
    return out.get('hint')


def on_stop(pp, payload, session):
    """SubagentStop: drop the oldest lowest-tier row of that agent_type.

    The stop carries no model and no link to its launch, so which row is unknown; dropping the lowest tier
    can only leave higher-tier rows behind (over-count until TTL), never under-count a peer slot."""
    atype = payload.get('agent_type')
    cfg = config(pp)
    order = cfg['tier_order'] if cfg else []
    rank = lambda r: order.index(r.get('tier')) if r.get('tier') in order else -1  # noqa: E731
    out = {}

    def drop(data):
        rows = fresh(pp, data)
        cand = [i for i, r in enumerate(rows) if r.get('type') == atype]
        if cand:
            rows.pop(min(cand, key=lambda i: (rank(rows[i]), i)))
            out['done'] = True
        return {'open': rows}

    common.update_json(ledger_path(pp, session), drop, wait=LOCK_WAIT)
    return bool(out)


def main(p):
    if not isinstance(p, dict):
        return
    if p.get('hook_event_name') == 'SubagentStop':
        pp = common.paths()
        on_stop(pp, p, common.session_name(p))


def run():
    try:
        main(common.read_input() or {})
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
