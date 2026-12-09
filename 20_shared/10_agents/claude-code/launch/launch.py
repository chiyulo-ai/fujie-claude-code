# 用途：開 1 個 Claude Code session：找根 → 組開場包 → 選角色設定檔 → 組 claude 指令 → 在新終端機視窗執行（Windows 用 wt，沒有就開新主控台；Linux 用 tmux，沒有就原地執行）
# 用法：python launch.py <lead|sub-lead|worker|reviewer|baseline> [--card <路徑或卡號>] [--name <session 名>] [--type <worker 型>] [--resume <session id>|--resume-owner] [--prompt <首句>] [--remote|--no-remote] [--billing subscription|api] [--no-rulebook（baseline 限定：不帶開場包與卡）] [--mode auto|wt|console|tmux|here] [--force-owner] [--dry-run] [--apply（無作用，印 WARN）]
# 結束碼：0 已送出（--dry-run 只印指令，且 3 項檢查都過）｜1 拒絕且未動（--dry-run 檢查沒過：claude CLI、hook 檔、.claude/settings.json；角色不明、卡找不到、--no-rulebook 配了非 baseline 角色或 --card、卡的 owner 是別的 session 且還在跑或看門會重開、同名 session 還在跑、開場包超過上限、設定檔壞、sub-lead 卡 Scope 沒寫夾或等級高於設定且 Decisions 沒有使用者明令行）｜2 中途失敗（視窗開不起來、找不到 claude）
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import uuid
from datetime import timedelta
from pathlib import Path

TOOL = 'launch'
HERE = Path(__file__).resolve().parent
ROLES = ('lead', 'sub-lead', 'worker', 'reviewer', 'baseline')
DEFAULT_WORKER_TYPE = 'builder'  # worker without --type (lead decision 2026-11-22, W09 #2)
NO_OWNER_ROLES = ('reviewer', 'baseline')
# Session name formats, the only table of them (C5 2026-12-02; ro-04 points here). {cid}: card id, or MMDD-HHMM
# without a card. {line}: card short name without lead-; sub-lead names always carry a term number (1, 2, ...).
# reviewer uses a short tag (window title width). baseline is free-form.
NAME_FORMATS = {'lead': r'lead\d*', 'sub-lead': r'sub-{line}-\d+',
                'worker': r'{wtype}-{cid}(-\d+)?', 'reviewer': r'rev-{cid}(-\d+)?'}
NAME_TAGS = {'sub-lead': 'sub', 'reviewer': 'rev'}
TITLE_WIDTH_DEFAULT = 40
TITLE_WIDTH_RANGE = (20, 120)
# A leading role word plus colon ('sub-lead：', 'steward:') repeats the session name. Only these words: a topic word
# such as 'session-stop：' or 'patch：' stays. Roles of ROLES plus the files in 10_rulebook/60_roles.
ROLE_WORDS = ('lead', 'sub-lead', 'steward', 'assistant', 'worker', 'reviewer', 'builder', 'designer', 'operator',
              'publicist', 'researcher', 'writer')
ROLE_PREFIX = re.compile(r'^(?:%s)\s*[：:]\s*' % '|'.join(sorted(map(re.escape, ROLE_WORDS), key=len, reverse=True)), re.I)
REMOTE_ROLES = ('lead', 'sub-lead', 'worker', 'reviewer')   # Remote Control on by default; baseline off
REVIEW_DIR = '20_shared/20_work/cards/reviews'   # review result file: <REVIEW_DIR>/<card id>.md (wf-10); '/' works on every OS (co-19)
DEFAULT_TIER = {'lead': 'strong/high', 'sub-lead': 'strong/medium', 'worker': 'strong/medium',
                'reviewer': 'strong/medium', 'baseline': 'standard/medium'}
# frontier is for lead only; a card, role file or setting asking for it on these roles is refused (maintainer 2026-11-30)
BANNED_TIERS = {'worker': ('frontier',), 'reviewer': ('frontier',), 'baseline': ('frontier',)}
# sub-lead: a tier above role_tiers.sub_lead (else DEFAULT_TIER) only when the card's Decisions hold the user's line
# naming it (maintainer 2026-11-30, lead card N; ro-04, council C4). A bare tier covers every effort of that tier.
SUB_LEAD_TIER_RE = re.compile(r'^\s*(?:[-*]\s*)?\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}\s.*?'
                              r'(?:使用者指明[:：]\s*sub-lead\s*用|User specified:\s*sub-lead uses)\s*'
                              r'(frontier|strong|standard|light)(?:\s*/\s*(low|medium|high|xhigh|max))?(?![\w/])')
TIER_RANK = ('light', 'standard', 'strong', 'frontier')   # low to high, for the sub-lead tier gate
# sub-lead card Scope must name at least 1 folder (ro-04): a path-like token with / or \
SCOPE_PATH_RE = re.compile(r'[\w.*-]+[/\\]')
LEAD_ROTATION_SETTING = 'common.models.lead_rotation'   # lead tier cycle and its start (maintainer 2026-11-30)
SEVEN_DAY_DOWN = 'common.quota.seven_day_downgrade'     # rs-08
SEVEN_DAY_LAST = 'common.quota.seven_day_last_day'
DEFAULT_MODEL = {'frontier': 'fable', 'strong': 'opus', 'standard': 'sonnet', 'light': 'haiku'}   # CLI aliases
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
BASE_ENV = {'CLAUDE_CODE_RETRY_WATCHDOG': '1', 'CLAUDE_CODE_DISABLE_FAST_MODE': '1', 'PYTHONUTF8': '1'}
CLEAR_ENV = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')
# --billing api: Claude Code runs this helper for the key (settings apiKeyHelper), so the value never sits in env,
# the settings file, the spec or the launch record. Remote Control refuses apiKeyHelper auth.
API_KEY_HELPER = HERE / 'api_key_helper.py'
# --no-rulebook (free review without the rulebook): no bundle, no card, and these hooks dropped because they inject
# rule or card text (compact_reread, subagent_context) or enforce card rules (stop_gate).
# Guards stay: permissions.deny and pay_guard (with root_guard, denylist), so red lines hold without the rulebook.
BARE_DROP_HOOKS = ('compact_reread.py', 'subagent_context.py', 'stop_gate.py')
# Paying needs the user's consent for that one launch (au-04, au-05): the lead card's Decisions hold an unused line
# 'YYYY-MM-DD HH:mm 使用者同意：API 計費 <card id>' younger than BILLING_GRANT_HOURS; a real launch spends it.
# Same shape as the schedule consent in hooks/pay_guard.py.
BILLING_GRANT_HOURS = 24
BILLING_LEDGER = 'billing_consent.json'
PROJECT_SETTINGS = '.claude/settings.json'   # project-level deny list; checked by --dry-run
PY_PATH_RE = re.compile(r'"([^"]+\.py)"|(\S+\.py)(?=\s|$)')


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


common = load_module('ai_common', HERE.parent / 'hooks' / 'common.py')


def say(level, msg):
    print('[%s] %s %s' % (TOOL, level, msg))


def rel(pp, path):
    try:
        return Path(path).resolve().relative_to(pp.root).as_posix()
    except ValueError:
        return str(path)


# ---------- decisions ----------

def role_file(pp, role, wtype):
    for name in ([wtype] if wtype else []) + [role]:
        for cand in (pp.rulebook / '60_roles' / 'functional' / (name + '.md'), pp.rulebook / '60_roles' / (name + '.md')):
            if cand.is_file():
                return cand
    return None


TIER_SETTING = 'common.models.role_tiers'


def setting_file(pp, sid):
    """First settings json holding entry `sid`, same search order as common.get_setting; None if not found."""
    for sub in (pp.settings / 'common', pp.settings / 'agents' / 'claude-code', pp.settings / 'machines'):
        for f in (sorted(sub.glob('*.json')) if sub.is_dir() else ()):
            data = common.read_json(f)
            if isinstance(data, dict) and sid in data:
                return f
            if any(e.get('id') == sid for e in common._walk_entries(data)):
                return f
    return None


def parse_tier(c):
    """'strong/high' -> ('strong', 'high'); None when not a known tier/effort pair."""
    if isinstance(c, str) and '/' in c:
        tier, effort = [x.strip() for x in c.split('/', 1)]
        if tier in DEFAULT_MODEL and effort in EFFORTS:
            return tier, effort
    return None


def lead_number(name):
    """lead -> 1, lead<N> -> 48 (pick_name's numbering); None for other names."""
    m = re.fullmatch(r'lead(\d*)', name or '')
    return (int(m.group(1)) if m.group(1) else 1) if m else None


def record_tier(pp, rec):
    """Tier a launch record ran at: its 'tier' field, else the tier whose model id or CLI alias matches."""
    if not isinstance(rec, dict):
        return None
    if rec.get('tier') in DEFAULT_MODEL:
        return rec['tier']
    model = rec.get('model')
    for t in DEFAULT_MODEL:
        if model and model in (DEFAULT_MODEL[t], pick_model(pp, t, lambda m: None)):
            return t
    return None


def lead_rotation(pp, session, warn):
    """(tier, effort, source, relaunch) for a lead from setting LEAD_ROTATION_SETTING and the launch records;
    relaunch = the session's own record decided it (rs-03, no rs-08). None = no rotation.
    lead<N> takes slot (N - start_session) mod len(cycle); earlier leads' records are not read, so an rs-08
    downgrade affects only that lead (maintainer 2026-11-30)."""
    cfg = common.get_setting(pp, LEAD_ROTATION_SETTING)
    if not isinstance(cfg, dict):
        return None
    sf = setting_file(pp, LEAD_ROTATION_SETTING)
    where = '%s：%s' % (rel(pp, sf) if sf else '設定', LEAD_ROTATION_SETTING)
    cycle = [parse_tier(x) for x in cfg.get('cycle') or []]
    start = cfg.get('start_session')
    if not cycle or None in cycle or not isinstance(start, int) or isinstance(start, bool) or start < 1:
        warn('lead 輪替設定寫法不合，略過：%s' % where)
        return None
    n = lead_number(session)
    if n is None:
        nums = [lead_number(p.name[:-5]) for p in pp.launch.glob('lead*.json')] if pp.launch.is_dir() else []
        n = max([x for x in nums if x] + [start - 1]) + 1
        warn('session 名 %s 不是 lead<N>，輪替當作 lead%d 算' % (session, n))
    if n < start:
        return None
    own = common.read_json(common.launch_file(pp, session))
    own_tier = record_tier(pp, own)
    if own_tier and own.get('effort') in EFFORTS:
        return own_tier, own['effort'], '%s（同一任重開不換，rs-03）' % rel(pp, common.launch_file(pp, session)), True
    idx = (n - start) % len(cycle)
    tier, effort = cycle[idx]
    why = '%s（lead%d＝起算 lead%d 後第 %d 任，循環第 %d／%d 格）' % (
        where, n, start, n - start + 1, idx + 1, len(cycle))
    return tier, effort, why, False


def seven_day_downgrade(pp, tier, role=None):
    """rs-08: (new tier or None, note). frontier -> the setting's tier when 7d >= percent and the reset is more than
    min_hours_to_reset away; within seven_day_last_day's hours frontier stays. Roles in the setting's exempt_roles
    keep frontier."""
    down = common.get_setting(pp, SEVEN_DAY_DOWN)
    if tier != 'frontier' or not isinstance(down, dict):
        return None, ''
    exempt = down.get('exempt_roles')
    if role and isinstance(exempt, list) and role in exempt:
        return None, 'rs-08：%s 不降級（%s exempt_roles）' % (role, SEVEN_DAY_DOWN)
    pct, reset = common.quota_window(common.read_quota(pp), 'seven_day')
    if pct is None:
        return None, 'rs-08：7 天讀數不明，不降級'
    if pct < down.get('percent', 101):
        return None, ''
    hours = (reset - common.now()).total_seconds() / 3600
    last = common.get_setting(pp, SEVEN_DAY_LAST)
    min_hours = down.get('min_hours_to_reset', 24)
    last_hours = last.get('max_hours_to_reset', min_hours) if isinstance(last, dict) else min_hours
    if hours <= last_hours:
        return None, 'rs-08：7 天 %.0f%%，離重設 %.0f 小時，最後 1 天照用 frontier（%s）' % (pct, hours, SEVEN_DAY_LAST)
    if hours > min_hours:
        to = down.get('tier')
        return (to if to in DEFAULT_MODEL else 'strong'), 'rs-08 降級：7 天 %.0f%% ≥ %s%%，離重設 %.0f 小時（%s）' % (
            pct, down.get('percent'), hours, SEVEN_DAY_DOWN)
    return None, ''


def sub_lead_tier_line(card, tier, effort):
    """The line in the card's Decisions where the user named this tier (bare, or with this effort) for the
    sub-lead, or None."""
    for ln in ((card or {}).get('sections', {}).get('decisions') or '').splitlines():
        m = SUB_LEAD_TIER_RE.match(ln)
        if m and m.group(1) == tier and m.group(2) in (None, effort):
            return ln.strip()
    return None


def sub_lead_named(card):
    """(tier, effort or None, line) of the last user line naming a sub-lead tier in the card's Decisions, or None.
    Before, that line only unlocked a higher card tier and never raised a lower one."""
    got = None
    for ln in ((card or {}).get('sections', {}).get('decisions') or '').splitlines():
        m = SUB_LEAD_TIER_RE.match(ln)
        if m:
            got = (m.group(1), m.group(2), ln.strip())
    return got


def tier_above(tier, effort, base):
    """True when tier/effort ranks above base ('strong/medium'): tier first, then effort."""
    bt, be = parse_tier(base) or DEFAULT_TIER['sub-lead'].split('/')
    return (TIER_RANK.index(tier), EFFORTS.index(effort)) > (TIER_RANK.index(bt), EFFORTS.index(be))


def sub_lead_base(pp):
    """(base tier text, source) the sub-lead tier gate compares with: role_tiers.sub_lead, else DEFAULT_TIER."""
    table = common.get_setting(pp, TIER_SETTING)
    v = table.get('sub_lead') if isinstance(table, dict) else None
    if parse_tier(v):
        return v, '%s.sub_lead' % TIER_SETTING
    return DEFAULT_TIER['sub-lead'], 'launch.py 內建 DEFAULT_TIER[sub-lead]'


def check_scope(card):
    """ro-04: a sub-lead card's Scope names at least 1 folder. Raises ValueError otherwise."""
    if not card:
        raise ValueError('開 sub-lead 要給 --card：卡的 Scope 至少寫 1 個夾（ro-04）')
    scope = (card.get('sections') or {}).get('scope') or ''
    if not SCOPE_PATH_RE.search(scope):
        raise ValueError('sub-lead 卡的 Scope 沒寫夾（ro-04）：%s；在 ## Scope 寫至少 1 個夾，例 `30_workspace/30_projects/<專案>/`'
                         % card['path'])


def pick_tier(pp, role, card, rfile, warn, session=None):
    """(tier, effort, source), then rs-08. lead: rotation setting (own launch record on a relaunch) > role_tiers >
    built-in; no card, no role file: the lead tier lives in the setting only (gv-02).
    Others: card > role file > settings > built-in. source = '<file>：<field>' plus the reasons."""
    cands = []   # (tier text, source, relaunch: keep the own record's tier, no rs-08)
    if role == 'lead':
        got = lead_rotation(pp, session, warn)
        if got:
            cands.append(('%s/%s' % got[:2], got[2], got[3]))
    else:
        if card:
            cands.append((common.card_field(card, 'tier'), '%s：tier' % rel(pp, card['path']), False))
        if rfile:
            cands.append((common.parse_front_matter(rfile.read_text(encoding='utf-8-sig'))[0].get('tier'),
                          '%s：tier' % rel(pp, rfile), False))
    table = common.get_setting(pp, TIER_SETTING)
    if isinstance(table, dict):
        key = role.replace('-', '_')
        sf = setting_file(pp, TIER_SETTING)
        cands.append((table.get(key), '%s：%s.%s' % (rel(pp, sf) if sf else '設定', TIER_SETTING, key), False))
    builtin = 'launch.py 內建：DEFAULT_TIER[%s]' % role
    cands.append((DEFAULT_TIER[role], builtin, False))
    for c, src, relaunch in cands:
        got = parse_tier(c)
        if not got:
            if c is not None:
                warn('等級寫法不合，略過：%s（%s）' % (c, src))
            continue
        tier, effort = got
        if tier in BANNED_TIERS.get(role, ()):
            raise ValueError('%s 不能用 %s 級（rs-02；維護者 2026-11-30）：%s；改成 strong/medium 再開'
                             % (role, tier, src))
        if role == 'sub-lead':
            named = sub_lead_named(card)
            if named and tier_above(named[0], named[1] or effort, '%s/%s' % (tier, effort)):
                want = named[0] + ('/' + named[1] if named[1] else '/' + effort)
                path = rel(pp, card['path']) if card else '卡'
                raise ValueError('sub-lead 等級 %s/%s（%s）低於卡的 Decisions 使用者指明的 %s（%s）：未開；'
                                 '把 %s 檔頭改成 tier: %s 再照原指令重開；不照指明開就先問使用者'
                                 % (tier, effort, src, want, named[2], path, want))
            base, base_src = sub_lead_base(pp)
            if tier_above(tier, effort, base):
                line = sub_lead_tier_line(card, tier, effort)
                name = tier if tier == 'frontier' else '%s/%s' % (tier, effort)
                if not line:
                    # print the ways that work; launch.py has no tier argument on purpose (ro-04)
                    cid = common.card_field(card, 'id') if card else ''
                    how = ('python 20_shared/30_tools/cli/card/card.py do %s --decision "使用者指明：sub-lead 用 %s" --apply'
                           '（工具自動加時刻）' % (cid, name)) if cid else '先用 --card 帶 sub-lead 卡'
                    sf = setting_file(pp, TIER_SETTING)
                    raise ValueError('sub-lead 不能用 %s 級：高於 %s（%s；ro-04，維護者 2026-11-30）：%s；使用者指明要開時，'
                                     '在 sub-lead 卡的 Decisions 記 1 行「YYYY-MM-DD HH:mm 使用者指明：sub-lead 用 %s」，'
                                     '再照原指令重開：%s；只寫 %s 不帶 /effort 涵蓋所有 effort；要調高全部 sub-lead 改設定 %s 的 %s.sub_lead；'
                                     'launch.py 沒有等級參數'
                                     % (name, base, base_src, src, name, how, tier, rel(pp, sf) if sf else '設定',
                                        TIER_SETTING))
                src += '；卡的 Decisions：%s' % line
        if not relaunch:
            to, note = seven_day_downgrade(pp, tier, role)
            tier = to or tier
            src += '；' + note if note else ''
        return tier, effort, src
    tier, effort = DEFAULT_TIER[role].split('/')
    return tier, effort, builtin


def pick_model(pp, tier, warn):
    v = common.get_setting(pp, 'claude-code.models.' + tier)
    if isinstance(v, dict):
        for k in ('model_id', 'cli_alias', 'model'):
            if isinstance(v.get(k), str) and v[k]:
                return v[k]
    if isinstance(v, str) and v:
        return v
    warn('讀不到設定 claude-code.models.%s，用內建預設 %s' % (tier, DEFAULT_MODEL[tier]))
    return DEFAULT_MODEL[tier]


def line_name(card):
    """Card short name without lead- (sub-lead names sub-<line>-<term>, maintainer 2026-12-07)."""
    short = common.card_short(card['path'])
    return short[5:] if short.startswith('lead-') else short


def title_width(pp):
    """Setting claude-code.launch.title_max_width clamped to TITLE_WIDTH_RANGE."""
    low, high = TITLE_WIDTH_RANGE
    return min(max(common.setting_int(pp, 'claude-code.launch.title_max_width', TITLE_WIDTH_DEFAULT), low), high)


def used_lead_numbers(pp):
    """lead<N> numbers already taken by a launch record or a session file ('lead' counts as 1)."""
    nums = set()
    for d in (pp.launch, pp.sessions):
        if d.is_dir():
            nums |= {lead_number(p.stem) for p in d.glob('lead*.json')}
    nums.discard(None)
    return nums


def check_name(role, wtype, card, name, warn):
    """--name against NAME_FORMATS (C5: WARN only for now). Returns True when it fits."""
    fmt = NAME_FORMATS.get(role)
    if not fmt:
        return True
    cid = common.card_id(card['path'], card['meta']) if card else ''
    stamp = r'\d{4}-\d{4}'
    pat = fmt.format(wtype=re.escape(wtype or role), cid=re.escape(cid) if cid else stamp,
                     line=re.escape(line_name(card)) if card else stamp)
    if re.fullmatch(pat, name):
        return True
    warn('--name %s 不合 %s 的格式（%s；表在 launch.py NAME_FORMATS）' % (name, role, pat))
    return False


def reusable_owner(pp, card, base):
    """Card L#### D3: the card's owner when it is this base name (or base-<n>), not running, and the watch will not
    reopen it; the relaunch then keeps that name, so owner, stop gate and accept still point at the live session."""
    owner = common.safe_name(common.card_field(card, 'owner') or '') if card else ''
    if not owner or not re.fullmatch(re.escape(base) + r'(-\d+)?', owner):
        return ''
    if common.session_process_alive(pp, owner) is True or watch_will_restart(pp, card):
        return ''
    return owner


def pick_name(pp, role, wtype, card, given, resume):
    if given:
        return common.safe_name(given)
    if role == 'lead':
        # C5: lead<N>, N = largest number in the records + 1; a resume keeps the largest
        used = used_lead_numbers(pp) | {lead_number(common.card_field(card, k)) for k in ('owner', 'previous')
                                        if card and common.card_field(card, k)}
        used.discard(None)
        top = max(used) if used else 0
        return 'lead%d' % (max(top, 1) if resume else top + 1)
    elif role == 'sub-lead':
        base = '%s-%s' % (NAME_TAGS[role], (line_name(card) if card else '') or time.strftime('%m%d-%H%M'))
    else:
        cid = common.card_id(card['path'], card['meta']) if card else ''
        base = '%s-%s' % (NAME_TAGS.get(role) or wtype or role, cid or time.strftime('%m%d-%H%M'))
    base = common.safe_name(base)
    term = role == 'sub-lead'  # sub-<line>-<term>: the term number is always there
    if resume and not term:
        return base
    if role not in NO_OWNER_ROLES:
        owner = reusable_owner(pp, card, base)
        if owner and not (term and owner == base):
            return owner
    name, n = ('%s-1' % base if term else base), 1
    while common.launch_file(pp, name).exists() or common.session_file(pp, name).exists():
        n += 1
        name = '%s-%d' % (base, n)
    if resume:  # sub-lead only: the latest term
        return '%s-%d' % (base, max(n - 1, 1))
    return name


def first_prompt(pp, role, card, resume, given):
    if given:
        return given
    # templates shared with records.py, which skips them as launcher text
    fp = load_module('ai_first_prompts', pp.cli / 'records' / 'first_prompts.py').ZH
    if not card:
        return fp['no_lead'] if role == 'lead' else fp['no_card']
    shown = rel(pp, card['path'])
    if role == 'reviewer':
        cid = common.card_id(card['path'], card['meta']) or card['path'].stem
        return fp['review'].format(card=shown, out='%s/%s.md' % (REVIEW_DIR, cid))
    return fp['resume' if resume else 'start'].format(card=shown)


def strip_bare_hooks(settings):
    """--no-rulebook: remove hook entries whose script is in BARE_DROP_HOOKS; drop groups and events left empty.
    Returns the removed script names."""
    removed = []
    hooks = settings.get('hooks') or {}
    for ev in list(hooks):
        groups = []
        for g in hooks[ev]:
            keep = []
            for h in g.get('hooks', []):
                name = next((Path(x).name for x in (h.get('args') or []) + [h.get('command') or '']
                             if Path(str(x)).name in BARE_DROP_HOOKS), None)
                if name:
                    removed.append(name)
                else:
                    keep.append(h)
            if keep:
                groups.append(dict(g, hooks=keep))
        if groups:
            hooks[ev] = groups
        else:
            del hooks[ev]
    return sorted(set(removed))


def root_anchor(posix_root):
    """Permission-rule absolute form of a POSIX-style root: d:/repo -> //d/repo, /srv/repo -> //srv/repo."""
    if re.match(r'^[A-Za-z]:/', posix_root):
        return '//' + posix_root[0].lower() + posix_root[2:]
    return '/' + posix_root


def resolve_settings(pp, role, warn):
    """Role settings with ${CLAUDE_PROJECT_DIR} replaced by the absolute root, ${AI_ROOT_ANCHOR} by the root in
    permission-rule form (a single leading / in a --settings file anchors at that file's folder), and python replaced
    by this interpreter."""
    src = HERE / 'settings' / (role + '.settings.json')
    data = json.loads(src.read_text(encoding='utf-8-sig'))
    root = pp.root.as_posix()
    exe = sys.executable
    anchor = root_anchor(root)

    def walk(o):
        if isinstance(o, dict):
            if o.get('type') == 'command' and o.get('command') == 'python' and 'args' in o:
                o['command'] = exe
            return {k: walk(v) for k, v in o.items()}
        if isinstance(o, list):
            return [walk(v) for v in o]
        if isinstance(o, str):
            return o.replace('${CLAUDE_PROJECT_DIR}', root).replace('${AI_ROOT_ANCHOR}', anchor)
        return o
    data = walk(data)
    sl = data.get('statusLine')
    if isinstance(sl, dict) and isinstance(sl.get('command'), str) and sl['command'].startswith('python '):
        if os.name != 'nt' and not shutil.which('python'):
            sl['command'] = '"%s" %s' % (exe, sl['command'][len('python '):])
    window = (common.by_role(common.get_setting(pp, 'common.session.compact_window'), role, None)
              or common.by_role(common.get_setting(pp, 'common.session.compact_fuse'), role, None))
    if window and window >= 100000:
        data['autoCompactWindow'] = window
    if data.get('permissions', {}).get('denyInsteadOfPrompting') is not True:
        warn('角色設定檔沒有 permissions.denyInsteadOfPrompting: true：%s' % src.name)
    return src, data


def hook_scripts(settings):
    """Absolute .py paths named by command entries (hooks, statusLine) of resolved settings, in order, no repeats."""
    found = []

    def add(s):
        if isinstance(s, str) and s.endswith('.py') and Path(s).is_absolute() and s not in found:
            found.append(s)

    def walk(o):
        if isinstance(o, dict):
            if o.get('type') == 'command':
                for arg in o.get('args') or []:
                    add(arg)
                for m in PY_PATH_RE.finditer(o.get('command') or ''):
                    add(m.group(1) or m.group(2))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(settings)
    return found


def preflight(pp, settings):
    """--dry-run checks: claude CLI on PATH, hook scripts, project settings. [(level, message)]."""
    out = []
    exe = os.environ.get('AI_CLAUDE_BIN') or shutil.which('claude')   # same lookup as run_inner
    if exe:
        out.append(('OK', '找到 claude CLI：%s' % exe))
    else:
        out.append(('FAIL', '找不到 claude CLI（PATH 裡沒有）｜修法：照官方說明裝 Claude Code，或把 claude 所在夾加進 PATH，開新終端機再跑'))
    hooks = hook_scripts(settings)
    missing = [h for h in hooks if not Path(h).is_file()]
    for h in missing:
        out.append(('FAIL', '缺 hook 檔：%s｜修法：從 fujie-claude-code 補回 20_shared/10_agents/claude-code/hooks/' % rel(pp, h)))
    if hooks and not missing:
        out.append(('OK', 'hook 檔 %d 個都在' % len(hooks)))
    ps = Path(pp.root) / PROJECT_SETTINGS
    if not ps.is_file():
        out.append(('FAIL', '缺 %s｜修法：從 fujie-claude-code 複製 %s 到根' % (PROJECT_SETTINGS, PROJECT_SETTINGS)))
    else:
        try:
            json.loads(ps.read_text(encoding='utf-8-sig'))
            out.append(('OK', '%s 在且是合法 JSON' % PROJECT_SETTINGS))
        except (ValueError, OSError) as e:
            out.append(('FAIL', '%s 讀不了：%s｜修法：修正 JSON，或從 fujie-claude-code 重新複製' % (PROJECT_SETTINGS, e)))
    return out


def launch_env(pp, role, session, card, wtype):
    env = dict(BASE_ENV)
    deny = common.read_json(pp.denylist, {}) or {}
    for item in deny.get('items', []):
        scope = item.get('scope', [])
        if 'all' in scope or 'roles' in scope or role in scope:
            env.update(item.get('env', {}))
    env.update(AI_ROOT=str(pp.root), AI_SESSION=session, AI_ROLE=role, AI_CARD=str(card['path']) if card else '',
               AI_WORKER_TYPE=wtype or '')
    return env


def merge_exceptions(pp, role, card, settings, warn):
    """Council C4: project exceptions whose project folder the card's Scope names, and which denylist.py
    active_exceptions finds in force for this role, go into this session's permissions.allow and autoMode.allow.
    Fail-closed: hold, hash or consent mismatch, uncommitted pins, or any error = nothing merged (WARN).
    Returns the merged '<set>/<item>' labels."""
    if not card:
        return []
    data = common.read_json(pp.denylist, {}) or {}
    scope = ((card.get('sections') or {}).get('scope') or '').replace('\\', '/')
    files = set()
    for e in data.get('project_exceptions') or []:
        p = e.get('path') if isinstance(e, dict) else None
        if isinstance(p, str) and '/' in p and re.search(re.escape(p.rsplit('/', 1)[0]) + r'(?![\w.-])', scope):
            files.add(p)
    if not files:
        return []
    try:
        dmod = load_module('ai_denylist', pp.cli / 'denylist' / 'denylist.py')
        items, warns = dmod.active_exceptions(pp.root, data, role)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, SyntaxError) as e:
        warn('專案例外不併（讀不到或驗不過）：%s' % e)
        return []
    for w in warns:
        if any(f in w for f in files) or '結構壞' in w:
            warn('專案例外 %s' % w)
    allow = settings.setdefault('permissions', {}).setdefault('allow', [])
    auto = settings.setdefault('autoMode', {}).setdefault('allow', ['$defaults'])
    merged = []
    for it in items:
        if it.get('file') not in files:
            continue
        allow.extend(r for r in it.get('permissions_allow') or [] if r not in allow)
        if it.get('automode_allow') and it['automode_allow'] not in auto:
            auto.append(it['automode_allow'])
        merged.append('%s/%s' % (it['exception_set'], it['id']))
    return merged


def want_remote(role, a):
    if a.no_remote or getattr(a, 'billing', 'subscription') == 'api':
        return False
    return a.remote or role in REMOTE_ROLES


def apply_billing(settings, billing, cache_ttl=None):
    """api: point apiKeyHelper at the helper. subscription: drop any apiKeyHelper, so a relaunch of the same
    session (by hand or by the watch) without --billing api goes back to the subscription login.
    cache_ttl: the role's value from setting claude-code.handoff.api_cache_ttl; written as promptCacheTtl under
    api only (official default under an API key is 5m; subscription is already 1h); dropped otherwise, so a
    relaunch under subscription or with no value for the role does not keep a stale one."""
    settings.pop('apiKeyHelper', None)
    settings.pop('promptCacheTtl', None)
    if billing == 'api':
        settings['apiKeyHelper'] = '"%s" "%s"' % (sys.executable, API_KEY_HELPER)
        if cache_ttl in ('5m', '1h'):
            settings['promptCacheTtl'] = cache_ttl
    return settings


def billing_consent(pp, cid, spend=False, ref=None):
    """Key of an unused consent line for `cid` in the lead card's Decisions, or None. spend=True marks it used."""
    ref = ref or common.now()
    cand = common.lead_card(pp)
    card = common.read_card(cand) if cand else None
    if not card or not cid:
        return None
    ledger = Path(common.state_dir()) / BILLING_LEDGER
    used = (common.read_json(ledger, {}) or {}).get('used', [])
    for ln in (card['sections'].get('decisions') or '').splitlines():
        m = re.match(r'^\s*(?:[-*]\s*)?(\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})\s.*?(?:使用者同意[:：]\s*API\s*計費|User approved:\s*API billing)\s*`?([A-Za-z]\d+)`?\s*(?:$|[。；;（(\s])', ln)
        if not m or m.group(2) != cid:
            continue
        start = common.parse_iso(m.group(1))
        if not start or start > ref or ref > start + timedelta(hours=BILLING_GRANT_HOURS):
            continue
        key = '%s|%s' % (m.group(1), cid)
        if key in used:
            continue
        if spend:
            common.update_json(ledger, lambda d: d.setdefault('used', []).append(key))
        return key
    return None


def note_billing_change(pp, card, session, billing):
    """Relaunching a session under another billing (the watch never passes --billing) leaves 1 line in the card's Log."""
    rec = common.read_json(common.launch_file(pp, session))
    if not card or not isinstance(rec, dict):
        return None
    before = rec.get('billing') or 'subscription'
    if before == billing:
        return None
    line = '%s 啟動器：%s 計費方式 %s → %s' % (common.now().strftime('%Y-%m-%d %H:%M'), session, before, billing)
    card_log(pp, card, line)
    return line


def card_log(pp, card, line):
    try:
        cmod = load_module('ai_card', pp.cli / 'card' / 'card.py')
        cmod.edit_card(card['path'], lambda ct: ct.append('Log', line), True)
    except Exception:
        common.write_text(card['path'], common.append_log(common.read_card(card['path'])['text'], line))


def send_review(pp, card, session):
    """log 送審 on the task card once the reviewer is up; the session is open either way, so failure only warns."""
    tool = pp.cli / 'card' / 'card.py'
    argv = [sys.executable, str(tool), '--root', str(pp.root), 'send-review', str(card['path']), '--reviewer', session, '--apply']
    try:
        r = subprocess.run(argv, cwd=str(pp.root), capture_output=True, timeout=60)
        out, code = (r.stdout + r.stderr).decode('utf-8', 'replace').strip(), r.returncode
    except (OSError, subprocess.SubprocessError) as e:
        out, code = str(e), -1
    last = out.splitlines()[-1] if out else '無輸出'
    if code == 0:
        say('OK', '已送審：%s' % last)
        return True
    say('WARN', '送審沒記進任務卡（結束碼 %s：%s）；照跑：python "%s" send-review %s --reviewer %s --apply'
        % (code, last, rel(pp, tool), rel(pp, card['path']), session))
    return False


def build_argv(bundle_path, settings_path, model, effort, session, remote, resume, prompt, remote_name=None):
    argv = ['--append-system-prompt-file', str(bundle_path)] if bundle_path else []
    argv += ['--settings', str(settings_path), '--model', model, '--effort', effort, '--permission-mode', 'auto',
             '--name', session]
    if remote:
        argv += ['--remote-control', remote_name or session]
    if resume:
        argv += ['--resume', resume]
    argv.append(prompt)
    if '-p' in argv[:-1] or '--print' in argv[:-1]:
        raise ValueError('不得用 -p')
    return argv


def quote(argv):
    return ' '.join('"%s"' % a.replace('"', '\\"') if (not a or any(c in a for c in ' \t"\'；，。')) else a for a in argv)


def fill_owner(pp, card, session, role, warn):
    """An empty owner would let the stop gate and the watch ignore the card: write the session name in."""
    owner = common.card_field(card, 'owner')
    if role in NO_OWNER_ROLES or (owner and common.safe_name(owner) == session):
        return False
    stamp = common.now().strftime('%Y-%m-%d %H:%M')
    if owner and (role == 'lead' or common.session_process_alive(pp, owner) is True):
        warn('卡的 owner 是 %s，不是 %s：收工閘門不會管這個 session（交棒先跑 handoff.py start）' % (owner, session))
        return False
    # the old owner is not running, so this session takes the card over
    line = ('%s 啟動器：owner 由 %s 改為 %s（%s 已不在跑）' % (stamp, owner, session, owner) if owner
            else '%s 啟動器：owner 設為 %s' % (stamp, session))
    try:
        cmod = load_module('ai_card', pp.cli / 'card' / 'card.py')

        def fn(ct):
            ct.set_head('owner', session)
            ct.append('Log', line)
        cmod.edit_card(card['path'], fn, True)
    except Exception:
        text = common.append_log(common.set_front_field(card['text'], 'owner', session), line)
        common.write_text(card['path'], text)
    return True


def watch_will_restart(pp, card):
    """Same filter as watch.py run(): status doing, drive auto, owner set, no pause flag."""
    return (str(common.card_field(card, 'status') or '').lower() == 'doing'
            and str(common.card_field(card, 'drive') or 'auto').lower() == 'auto'
            and bool(common.card_field(card, 'owner')) and not pp.pause.exists())


def owner_guard(pp, card, session, force, warn, role='worker'):
    """One card, one session pushing it (K04): refuse when the owner is another session still running.
    Handoff passes: handoff.py start writes the receiver's name as owner before printing the launch command,
    so the receiver launches with owner == its own name. Owner dead: refuse too when the watch will reopen it
    (not for lead, whom the user may start fresh); else old behaviour."""
    owner = common.card_field(card, 'owner')
    if not owner or common.safe_name(owner) == session:
        return
    if common.session_process_alive(pp, owner) is not True:
        if role == 'lead' or not watch_will_restart(pp, card):
            return
        if force:
            warn('看門會重開 %s，--force-owner 照開 %s：同一張卡會有 2 個 session' % (owner, session))
            return
        # lead<N> 23:2x: launched builder-L####-2 by hand while the watch reopened builder-L####
        raise ValueError('看門會重開 %s（卡 status doing、drive auto），不要手動 launch %s；確定要並開帶 --force-owner'
                         % (owner, session))
    if force:
        warn('卡的 owner %s 還在跑，--force-owner 照開 %s：同一張卡會有 2 個 session' % (owner, session))
        return
    raise ValueError('卡的 owner %s 還在跑（%s），不開 %s：交棒先跑 handoff.py start；確定要並開帶 --force-owner'
                     % (owner, rel(pp, common.launch_file(pp, owner)), session))


def same_name_guard(pp, session):
    """One name, one process: on 2026-11-29 the watch and handoff's printed command both
    launched lead<N>, because --name skips the uniqueness check and owner_guard passes when owner == session.
    No launch record or a dead pid: old behaviour. --force-owner does not override this."""
    if common.session_process_alive(pp, session) is not True:
        return
    rec = common.read_json(common.launch_file(pp, session), {}) or {}
    raise ValueError('同名 session %s 還在跑（pid %s，%s 開；%s），不開第 2 個：要重開先關舊的'
                     % (session, rec.get('pid'), rec.get('started_at'), rel(pp, common.launch_file(pp, session))))


# ---------- window ----------

def pick_mode(mode):
    if mode != 'auto':
        return mode
    if os.name == 'nt':
        return 'wt' if shutil.which('wt') or shutil.which('wt.exe') else 'console'
    return 'tmux' if shutil.which('tmux') else 'here'


def quiet_startupinfo():
    """視窗最小化、不啟用：不閃、不搶前景。非 Windows 回 None。"""
    if os.name != 'nt':
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
    return si


def text_width(s):
    """Display width: East Asian wide and fullwidth chars count 2, the rest 1."""
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in s)


def fit_width(s, width):
    """s cut so its display width is at most width; a cut ends with '…' (width 1)."""
    if text_width(s) <= width:
        return s
    out, used = '', 0
    for ch in s:
        w = text_width(ch)
        if used + w > width - 1:
            break
        out, used = out + ch, used + w
    return out + '…' if width >= 1 else ''


def display_name(role, session, card, given=None, width=TITLE_WIDTH_DEFAULT):
    """The one display string: window title and Remote Control name. --title wins;
    every role = session｜card title without its leading role word, the whole cut to `width` display columns;
    no card = session name. wt.exe treats ';' as a command separator, so it is replaced. --name stays the session name."""
    t = given or ''
    if not t:
        ct = ROLE_PREFIX.sub('', str(common.card_field(card, 'title') or '').strip(), count=1).strip() if card else ''
        if ct.lower() in (role, session.lower()):
            ct = ''  # a card titled just 'lead' adds nothing
        t = '%s｜%s' % (session, ct) if ct else session
        if ct and text_width(session) + text_width('｜') < width:
            t = fit_width(t, width)
    return t.replace(';', ' ')


window_title = display_name


def open_window(mode, pp, session, spec_path, show=False, title=None):
    inner = [sys.executable, str(Path(__file__).resolve()), '--inner', str(spec_path), '--name', session]
    si = None if show else quiet_startupinfo()
    if mode == 'wt':
        # --suppressApplicationTitle：不讓 Claude Code 把標題蓋回 session 名（代價：標題沒有忙碌符號）
        subprocess.Popen(['wt.exe', '-w', 'new', '--title', title or session, '--suppressApplicationTitle', '-d', str(pp.root)] + inner, cwd=str(pp.root), startupinfo=si)
    elif mode == 'console':
        subprocess.Popen(inner, cwd=str(pp.root), creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0), startupinfo=si)
    elif mode == 'tmux':
        subprocess.run(['tmux', 'new-session', '-d', '-s', session, '-c', str(pp.root)] + inner, check=True)
    elif mode == 'here':
        return run_inner(spec_path)
    else:
        raise ValueError('視窗模式不明：%s' % mode)
    return None


def run_inner(spec_path):
    """Runs inside the new window: set the environment, start claude, write the launch record, wait."""
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    pp = common.paths(spec['root'])
    env = {k: v for k, v in os.environ.items()
           if not (k.upper().startswith('CLAUDE') or k.upper() in CLEAR_ENV)}
    env.update(spec['env'])
    os.environ['AI_ROOT'] = spec['root']
    exe = spec.get('claude_bin') or os.environ.get('AI_CLAUDE_BIN') or shutil.which('claude')   # claude_bin: tests only
    if not exe:
        say('FAIL', '找不到 claude（PATH 裡沒有）')
        return 2
    cmd = ([sys.executable, exe] if exe.lower().endswith('.py') else [exe]) + spec['argv']
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(spec['session'])
        except Exception:
            pass
    proc = subprocess.Popen(cmd, cwd=spec['root'], env=env)
    rec = {k: spec.get(k) for k in ('session', 'role', 'type', 'card', 'tier', 'model', 'effort', 'settings', 'bundle',
                                    'resume', 'spec_id', 'mode', 'billing')}
    rec.update(pid=proc.pid, pid_created=common.pid_created(proc.pid), launcher_pid=os.getpid(),
               started_at=common.iso(common.now()), started_epoch=round(time.time(), 2), cwd=spec['root'])
    common.write_json(common.launch_file(pp, spec['session']), rec)
    try:
        code = proc.wait()
    except KeyboardInterrupt:
        code = proc.wait()
    common.update_json(common.launch_file(pp, spec['session']),
                       lambda d: d.update(exited_at=common.iso(common.now()), exit_code=code))
    return 0     # the window closes either way; the exit code is in the launch record


def wait_receipt(pp, session, spec_id, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        rec = common.read_json(common.launch_file(pp, session))
        if isinstance(rec, dict) and rec.get('spec_id') == spec_id and rec.get('pid'):
            return rec
        time.sleep(0.3)
    return None


# ---------- main ----------

def plan(a, pp, warn):
    """Everything decided before any file is written. Raises ValueError with the refusal reason."""
    role, wtype = a.role, a.wtype
    if wtype == 'reviewer' and role == 'worker':
        role = 'reviewer'
    if role == 'worker' and not wtype:
        wtype = DEFAULT_WORKER_TYPE
    if role not in ROLES:
        raise ValueError('角色不明：%s（可用：%s）' % (role, '、'.join(ROLES)))
    bare = getattr(a, 'bare', False)
    if bare and (role != 'baseline' or a.card):
        raise ValueError('--no-rulebook 只配 baseline 角色、不帶 --card（自由審查不帶規章與卡）')
    card = None
    if a.card:
        cpath = common.resolve_card(pp, a.card)
        if not cpath:
            raise ValueError('卡找不到：%s' % a.card)
        card = common.read_card(cpath)
    elif role == 'lead':
        cpath = common.lead_card(pp)
        if cpath:
            card = common.read_card(cpath)
        else:
            warn('找不到 lead 卡（20_shared\\20_work\\cards\\<id>_lead.md）')
    if getattr(a, 'resume_owner', False) and role == 'lead' and not a.resume:
        owner = common.card_field(card, 'owner') if card else ''
        sid = (common.read_json(common.session_file(pp, owner), {}) or {}).get('session_id') if owner else ''
        if sid:
            a.resume, a.name = sid, a.name or owner
        else:
            warn('lead 卡的 owner（%s）沒有可接回的 session_id，開新的 lead' % (owner or '空'))
    if role == 'sub-lead':
        check_scope(card)
    rfile = role_file(pp, role, wtype)
    session = pick_name(pp, role, wtype, card, a.name, a.resume)
    if a.name:
        check_name(role, wtype, card, session, warn)
    tier, effort, tier_src = pick_tier(pp, role, card, rfile, warn, session)
    same_name_guard(pp, session)
    if card and role not in NO_OWNER_ROLES:
        owner_guard(pp, card, session, getattr(a, 'force_owner', False), warn, role)
    if bare:
        bmod, bres = None, dict(ok=True, bare=True, warnings=[], errors=[])
    else:
        bmod = load_module('ai_bundle', pp.cli / 'bundle' / 'bundle.py')
        bres = bmod.build(pp.root, role, card['path'] if card else None, wtype, session)
    src, settings = resolve_settings(pp, role, warn)
    dropped = strip_bare_hooks(settings) if bare else []
    exceptions = merge_exceptions(pp, role, card, settings, warn)
    billing = getattr(a, 'billing', 'subscription') or 'subscription'
    cid = common.card_id(card['path'], card['meta']) if card else ''
    if billing == 'api':
        if not card:
            raise ValueError('--billing api 要給 --card：同意是對 1 張卡')
        if not billing_consent(pp, cid):
            raise ValueError('--billing api 會花錢，要使用者當次同意：lead 在 lead 卡 Decisions 記 1 行'
                             '「YYYY-MM-DD HH:mm 使用者同意：API 計費 %s」，%d 小時內有效，用過 1 次就失效' % (cid, BILLING_GRANT_HOURS))
    ttls = common.get_setting(pp, 'claude-code.handoff.api_cache_ttl', {}) or {}
    apply_billing(settings, billing, ttls.get(role) if isinstance(ttls, dict) else None)
    if billing == 'api' and a.remote:
        warn('--billing api 不能用 Remote Control（官方：API 金鑰與 apiKeyHelper 都不支援），已改成不開')
    return dict(billing=billing, cid=cid, role=role, wtype=wtype, card=card, tier=tier, effort=effort, tier_src=tier_src, model=pick_model(pp, tier, warn),
                session=session, bmod=bmod, bres=bres, bare=bare, dropped=dropped, settings_src=src, settings=settings, exceptions=exceptions,
                prompt=first_prompt(pp, role, card, a.resume, a.prompt), mode=pick_mode(a.mode),
                env=launch_env(pp, role, session, card, wtype))


def main(argv=None):
    common.reconfigure_stdout()
    ap = argparse.ArgumentParser(prog=TOOL, description='開 1 個 Claude Code session')
    ap.add_argument('role', nargs='?')
    ap.add_argument('--card')
    ap.add_argument('--name')
    ap.add_argument('--type', dest='wtype')
    ap.add_argument('--resume')
    ap.add_argument('--resume-owner', action='store_true', help='lead：接回 lead 卡 owner 的 session；查不到就開新的')
    ap.add_argument('--prompt')
    ap.add_argument('--remote', action='store_true', help='強制開 Remote Control')
    ap.add_argument('--no-remote', action='store_true', help='強制不開 Remote Control')
    ap.add_argument('--mode', default='auto', choices=('auto', 'wt', 'console', 'tmux', 'here'))
    ap.add_argument('--show', action='store_true', help='視窗照常顯示並取得前景（使用者自己開的才用）；預設最小化、不搶前景')
    ap.add_argument('--title', help='視窗標題（預設：<session 名>｜<卡 title 去角色字首>，總顯示寬度截到設定 claude-code.launch.title_max_width；沒卡＝session 名）')
    ap.add_argument('--billing', default='subscription', choices=('subscription', 'api'),
                    help='api：本 session 改用 API 金鑰計費（apiKeyHelper，自動不開 Remote Control）；不帶＝訂閱，重開時不沿用')
    ap.add_argument('--no-rulebook', dest='bare', action='store_true',
                    help='自由審查：baseline 角色（可省略），不帶開場包、卡，拿掉注入規章的 hook；守門照掛')
    ap.add_argument('--force-owner', action='store_true', help='卡的 owner 是別的 session 且還在跑時照開（同一張卡會有 2 個 session）')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--apply', action='store_true', help='無作用（不帶 --dry-run 就會開）；只印 WARN')
    ap.add_argument('--inner', help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.inner:
        return run_inner(a.inner)
    if a.bare and not a.role:
        a.role = 'baseline'
    if a.apply:
        say('WARN', '--apply 沒有作用：launch.py 預設就會開 session，乾跑用 --dry-run')
    if not a.role:
        say('FAIL', '要給角色：%s' % '、'.join(ROLES))
        return 1
    try:
        pp = common.paths(common.find_root(HERE))
    except OSError as e:
        say('FAIL', str(e))
        return 1
    warns = []
    try:
        p = plan(a, pp, warns.append)
    except (ValueError, OSError, KeyError) as e:
        say('FAIL', str(e))
        return 1
    for w in p['bres']['warnings']:
        say('WARN', '開場包：%s' % w)
    for w in warns:
        say('WARN', w)
    session, bres = p['session'], p['bres']
    title = display_name(p['role'], session, p['card'], a.title, title_width(pp))
    bundle_path = None if p['bare'] else pp.bundles / (session + '.md')
    settings_path = pp.launch / (session + '.settings.json')
    if not bres['ok']:
        if a.resume and bundle_path.is_file():
            say('WARN', '開場包組不出來（%s），沿用上次的：%s' % ('；'.join(bres['errors']), bundle_path))
        else:
            print(p['bmod'].report(bres))
            say('FAIL', '開場包沒過，不開 session')
            return 1
    args = build_argv(bundle_path, settings_path, p['model'], p['effort'], session, want_remote(p['role'], a), a.resume, p['prompt'], title)
    if a.dry_run:
        print('root=%s' % pp.root)
        print('role=%s%s' % (p['role'], '（型 %s）' % p['wtype'] if p['wtype'] else ''))
        print('card=%s' % (rel(pp, p['card']['path']) if p['card'] else '無'))
        print('name=%s' % session)
        print('title=%s' % title)
        print('tier=%s/%s model=%s' % (p['tier'], p['effort'], p['model']))
        print('tier 來源=%s' % p['tier_src'])
        print('settings=%s → %s' % (rel(pp, p['settings_src']), rel(pp, settings_path)))
        if p['bare']:
            print('bundle=無（--no-rulebook）；拿掉的 hook=%s' % ('、'.join(p['dropped']) or '無'))
        else:
            print('bundle=%s（組合 %s，計入 %d／%d 字，全檔 %d 字）' % (rel(pp, bundle_path), bres['combo'], bres['counted'], bres['limit'], bres['total']))
        print('window=%s' % p['mode'])
        print('exceptions=%s' % ('、'.join(p['exceptions']) or '無'))
        print('billing=%s%s' % (p['billing'], '（apiKeyHelper=%s）' % p['settings']['apiKeyHelper'] if p['billing'] == 'api' else ''))
        print('env 清除=CLAUDE*、%s' % '、'.join(CLEAR_ENV))
        for k in sorted(p['env']):
            print('env 設定 %s=%s' % (k, p['env'][k]))
        print('command=claude %s' % quote(args))
        checks = preflight(pp, p['settings'])
        for level, msg in checks:
            say(level, msg)
        bad = sum(1 for level, _ in checks if level == 'FAIL')
        if bad:
            say('FAIL', '乾跑檢查 %d 項沒過，照上面修法補齊再開；未開視窗、未寫檔' % bad)
            return 1
        say('OK', '乾跑，未開視窗、未寫檔')
        return 0
    try:
        if not p['bare']:
            if bres['ok']:
                p['bmod'].write(bundle_path, bres['text'])
            base = p['bmod'].build(pp.root, 'baseline', session='subagent')
            if base['ok']:
                p['bmod'].write(pp.bundles / 'baseline.md', base['text'])
            else:
                say('WARN', '子代理用的 baseline 開場包沒組成：%s' % '；'.join(base['errors']))
        if p['billing'] == 'api' and not billing_consent(pp, p['cid'], spend=True):
            say('FAIL', 'API 計費的同意已用掉或過期，不開 session')
            return 1
        common.write_json(settings_path, p['settings'])
        changed = note_billing_change(pp, p['card'], session, p['billing'])
        if changed:
            say('WARN', '計費方式改了，已記進卡的 Log：%s' % changed)
        if p['card'] and not a.resume and fill_owner(pp, p['card'], session, p['role'], lambda m: say('WARN', m)):
            say('OK', '卡的 owner 原本是空的，已設為 %s' % session)
        spec_id = uuid.uuid4().hex
        spec = dict(root=str(pp.root), session=session, role=p['role'], type=p['wtype'], tier=p['tier'], model=p['model'],
                    effort=p['effort'], card=str(p['card']['path']) if p['card'] else '', settings=str(settings_path),
                    bundle=str(bundle_path) if bundle_path else '', resume=a.resume or '', argv=args, env=p['env'], spec_id=spec_id, mode=p['mode'],
                    billing=p['billing'],
                    claude_bin=os.environ.get('AI_CLAUDE_BIN', ''))
        spec_path = pp.launch / (session + '.spec.json')
        common.write_json(spec_path, spec)
        code = open_window(p['mode'], pp, session, spec_path, a.show, title)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        say('FAIL', '開不起來：%s' % e)
        return 2
    if p['mode'] == 'here':
        return code or 0
    wait = common.setting_int(pp, 'claude-code.launch.receipt_seconds', 30)
    rec = wait_receipt(pp, session, spec_id, min(max(wait, 5), 60))
    if rec:
        end = time.time() + 4          # a wrong flag or a broken settings file makes claude exit at once
        while time.time() < end and not rec.get('exited_at'):
            time.sleep(0.5)
            rec = common.read_json(common.launch_file(pp, session)) or rec
        if rec.get('exited_at'):
            say('FAIL', '%s 啟動後立刻結束（結束碼 %s）；指令見 %s' % (session, rec.get('exit_code'), spec_path))
            return 2
        say('OK', '已開 %s（%s/%s，pid %s，%s）' % (session, p['tier'], p['effort'], rec['pid'], p['mode']))
        if p['role'] == 'reviewer' and p['card'] and not a.resume:
            send_review(pp, p['card'], session)
        return 0
    say('WARN', '已送出 %s，但 %d 秒內沒等到啟動紀錄：%s' % (session, wait, common.launch_file(pp, session)))
    return 2


if __name__ == '__main__':
    sys.exit(main())
