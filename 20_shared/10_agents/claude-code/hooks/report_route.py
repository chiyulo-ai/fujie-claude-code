# 用途：回報收件者檢查（由 pay_guard.py 在同一個行程內呼叫）。worker、reviewer、sub-lead 用 SendMessage 送給 lead 名（角色名 lead、lead<數字>、lead-<數字>）或 sub-lead 名（sl-<卡號>[-n]；舊式 sub-lead-<範圍>[-n] 照認）但不是該卡現任 owner 時：reroute 給改送現任的 tool_input，decide 給擋下理由並提示現任
# 用法：pay_guard.py 呼叫 reroute(payload, pp, role) 或 decide(payload, pp, role)；角色設定檔 PreToolUse 的 matcher 要含 SendMessage
# 結束碼：無（零件）；reroute 回傳新 tool_input 或 None，decide 回傳擋下理由字串或 None；lead 名在 <id>_lead.md 缺或 owner 空時擋；sub-lead 卡或 owner 找不到時放行
import re
from pathlib import Path

import common

ROLES = ('worker', 'reviewer', 'sub-lead')
ROLE_NAME = 'lead'  # the role, not a session; always means the lead card's current owner
LEAD_NAME = re.compile(r'lead(?:-?\d+)?', re.I)  # launch.py pick_name numbers 'lead-2', --name gives 'lead<N>'
SUB_LEAD_PREFIX = 'sub-lead-'  # old form sub-lead-<scope>; launch.py now names sl-<card id>
SUB_LEAD_NAME = re.compile(r'(?:sub-lead|sl)-[a-z0-9][a-z0-9-]*', re.I)


def _cards(pp):
    if not pp.cards.is_dir():
        return []
    return [p for p in sorted(pp.cards.glob('*.md')) if not p.name.startswith('_') and p.name.lower() != 'readme.md']


def exact_lead_card(pp):
    """'<id>_lead.md' only (doing first, then not done). No fallback to other kind-lead cards: sub-lead cards
    are kind lead too."""
    group = [p for p in _cards(pp) if common.card_short(p) == 'lead']
    live = [p for p in group if common.card_field(common.read_card(p), 'status') != 'done']
    doing = [p for p in live if common.card_field(common.read_card(p), 'status') == 'doing']
    pick = doing or live or group
    return pick[0] if pick else None


def current_lead(pp):
    """Owner in the exact lead card's front matter, or ''."""
    path = exact_lead_card(pp)
    return common.card_field(common.read_card(path), 'owner') if path else ''


def sub_lead_card(pp, name):
    """Card of sub-lead session `name`: its launch record's card, else the kind-lead card whose id (sl-<id>[-n])
    or short name (old sub-lead-<scope>[-n]) the name carries."""
    rec = common.read_json(common.launch_file(pp, name)) or {}
    found = []
    if isinstance(rec.get('card'), str) and rec['card'].strip():
        found.append(pp.cards / Path(rec['card'].strip()).name)
    if name.lower().startswith(SUB_LEAD_PREFIX):
        scope = name[len(SUB_LEAD_PREFIX):].lower()
        shorts = {scope, 'lead-' + scope, re.sub(r'-\d+$', '', scope), 'lead-' + re.sub(r'-\d+$', '', scope)}
        found += [p for p in _cards(pp) if common.card_short(p) in shorts]
    else:
        cid = re.sub(r'-\d+$', '', name.split('-', 1)[1]).lower()
        found += [p for p in _cards(pp) if p.stem.split('_', 1)[0].lower() == cid]
    for p in found:
        card = common.read_card(p)
        if card and common.card_field(card, 'kind') == 'lead':
            return card
    return None


def _target(payload, pp, role):
    """(name, owner, kind) when the message goes to a lead or sub-lead name that is not the current owner, else None.
    owner '' means the lead card or its owner is missing (lead names only)."""
    if role not in ROLES or payload.get('tool_name') != 'SendMessage':
        return None
    to = str((payload.get('tool_input') or {}).get('to') or '').strip()
    name = to.split(' [', 1)[0].strip()  # ListAgents rows may carry ' [ref]'
    if LEAD_NAME.fullmatch(name):
        owner = current_lead(pp)
        if owner and name.lower() == owner.lower():
            return None
        return name, owner, 'lead'
    if SUB_LEAD_NAME.fullmatch(name):
        owner = common.card_field(sub_lead_card(pp, name), 'owner')
        if not owner or name.lower() == owner.lower():
            return None
        return name, owner, 'sub-lead'
    return None


def reroute(payload, pp, role):
    """tool_input with 'to' set to the current lead or sub-lead, or None when nothing to change."""
    hit = _target(payload, pp, role)
    if not hit or not hit[1]:
        return None
    return dict(payload.get('tool_input') or {}, to=hit[1])


def decide(payload, pp, role):
    hit = _target(payload, pp, role)
    if not hit:
        return None
    name, owner, kind = hit
    if not owner:
        return ('找不到現任 lead：lead 卡 20_shared/20_work/cards/<id>_lead.md 不在，或檔頭 owner 是空的（交棒中）。'
                '收件者 %s 可能是舊任，先不送；查 lead 卡 owner 有值後改送現任。' % name)
    if kind == 'sub-lead':
        return ('收件者 %s 不是現任 sub-lead。現任是 %s（sub-lead 卡檔頭 owner）；改送 %s。回報一律送現任，不送舊任。'
                % (name, owner, owner))
    if name.lower() == ROLE_NAME:
        return ('收件者 lead 是角色名，不是 session 名。現任 lead 是 %s（lead 卡 20_shared/20_work/cards/<id>_lead.md 檔頭 owner）；'
                '改送 %s。' % (owner, owner))
    return ('收件者 %s 不是現任 lead。現任 lead 是 %s（lead 卡 20_shared/20_work/cards/<id>_lead.md 檔頭 owner）；'
            '改送 %s。回報對象以 lead 卡 owner 為準，不取卡 Log 裡的 lead 名。' % (name, owner, owner))
