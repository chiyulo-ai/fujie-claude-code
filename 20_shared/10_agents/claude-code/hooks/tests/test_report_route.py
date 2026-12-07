# report_route.py and its wiring in pay_guard.py: worker, reviewer and sub-lead reports go to the lead card's current owner.
import json

import pytest

import common
from conftest import load, make_card, run_script

rr = load('report_route')

# Repro of 2026-11-28: the task card's Log names only the previous lead (lead<N>);
# the lead card owner is lead<N>; reviewer-L#### sent its report to lead<N>.
TASK_LOG_DECISIONS = '2026-11-28 00:00 lead26：解除 blocked，改成 worker 寫、lead 實跑。'

# Card L#### D3: rows from 20_shared/20_work/usage/blocked.log (time, session, to). The owner at that time is
# taken as the next lead in line; the log keeps only the recipient.
BLOCKED_LOG = [
    ('2026-11-29T00:00', 'writer-L0243', 'lead38 [8c091b]', 'lead39'),
    ('2026-11-30T00:00', 'reviewer-L0278', 'lead44', 'lead45'),
    ('2026-11-30T00:00', 'reviewer-L0272', 'lead', 'lead45'),
    ('2026-12-02T00:00', 'builder-L0413', 'lead58', 'lead59'),
    ('2026-12-02T00:00', 'builder-L0444', 'lead59', 'lead60'),
    ('2026-12-02T00:00', 'builder-L0464', 'lead60', 'lead61'),
]


@pytest.fixture
def leads(root):
    make_card(root, 'L0001_lead.md', kind='lead', owner='lead27', previous='')
    make_card(root, 'L0157_task.md', owner='builder-L0157', decisions=TASK_LOG_DECISIONS)
    return root


def send(to):
    return {'tool_name': 'SendMessage', 'tool_input': {'to': to, 'message': 'L0157 審完，見卡'}}


@pytest.mark.parametrize('role', ['reviewer', 'worker', 'sub-lead'])
def test_previous_lead_is_blocked_with_current_owner(leads, role):
    r = rr.decide(send('lead26'), common.paths(leads), role)
    assert r and 'lead27' in r and 'lead26' in r


@pytest.mark.parametrize('to', ['lead27', 'LEAD27', 'lead27 [abc123]'])
def test_current_lead_passes(leads, to):
    p = common.paths(leads)
    assert rr.decide(send(to), p, 'reviewer') is None
    assert rr.reroute(send(to), p, 'reviewer') is None


@pytest.mark.parametrize('to', ['sub-lead-ops', 'builder-L0157', 'reviewer-L0157', 'lead-notes'])
def test_non_lead_names_pass(leads, to):
    p = common.paths(leads)
    assert rr.decide(send(to), p, 'worker') is None
    assert rr.reroute(send(to), p, 'worker') is None


@pytest.mark.parametrize('role', ['lead', 'baseline', ''])
def test_other_roles_not_checked(leads, role):
    assert rr.decide(send('lead26'), common.paths(leads), role) is None
    assert rr.reroute(send('lead26'), common.paths(leads), role) is None


def test_other_tools_not_checked(leads):
    p = {'tool_name': 'Read', 'tool_input': {'to': 'lead26'}}
    assert rr.decide(p, common.paths(leads), 'reviewer') is None
    assert rr.reroute(p, common.paths(leads), 'reviewer') is None


@pytest.mark.parametrize('to', ['lead26', 'lead', 'lead-26'])
def test_no_lead_card_or_empty_owner_blocks(root, to):
    # Card L#### hole 2 (council C5): no exact lead card, or its owner empty mid-handoff, must not let a report
    # through to an old lead; reroute has no target, decide blocks with the cause.
    p = common.paths(root)
    r = rr.decide(send(to), p, 'reviewer')
    assert r and '找不到' in r
    assert rr.reroute(send(to), p, 'reviewer') is None
    make_card(root, 'L0001_lead.md', kind='lead', owner='')
    r = rr.decide(send(to), p, 'reviewer')
    assert r and 'owner' in r
    assert rr.reroute(send(to), p, 'reviewer') is None


@pytest.mark.parametrize('to', ['builder-L0157', 'sub-lead-ops', 'lead-notes'])
def test_no_lead_card_non_lead_names_pass(root, to):
    assert rr.decide(send(to), common.paths(root), 'worker') is None


def test_loose_lead_card_is_not_the_current_lead(root):
    # Card L#### (G3 review): a sub-lead card is kind lead too; without '<id>_lead.md' do not reroute to its owner.
    make_card(root, 'L0335_lead-site.md', kind='lead', owner='sub-lead-site')
    p = common.paths(root)
    assert rr.reroute(send('lead'), p, 'worker') is None
    r = rr.decide(send('lead'), p, 'worker')
    assert r and 'sub-lead-site' not in r


@pytest.mark.parametrize('to', ['lead-26', 'Lead-26', 'lead-26 [ab12]'])
def test_dash_number_lead_name_goes_to_current_owner(leads, to):
    # Card L#### hole 1: pick_name numbers leads 'lead-2', 'lead-3' (launch.py pick_name).
    p = common.paths(leads)
    r = rr.decide(send(to), p, 'worker')
    assert r and 'lead27' in r
    assert rr.reroute(send(to), p, 'worker')['to'] == 'lead27'


def test_dash_number_current_owner_passes(root):
    make_card(root, 'L0001_lead.md', kind='lead', owner='lead-3')
    p = common.paths(root)
    assert rr.decide(send('lead-3'), p, 'worker') is None
    assert rr.reroute(send('lead-2'), p, 'worker')['to'] == 'lead-3'


@pytest.fixture
def subleads(leads):
    # Sub-lead handoff: launch.py pick_name gives the successor 'sub-lead-games-2'; the old name keeps its
    # launch record pointing at the sub-lead card.
    card = make_card(leads, 'L0400_lead-games.md', kind='lead', owner='sub-lead-games-2', previous='sub-lead-games')
    launch = common.paths(leads).launch
    launch.mkdir(parents=True, exist_ok=True)
    for name in ('sub-lead-games', 'sub-lead-games-2'):
        (launch / (name + '.json')).write_text(json.dumps({'session': name, 'card': str(card)}), encoding='utf-8')
    return leads


@pytest.mark.parametrize('role', ['worker', 'reviewer'])
def test_report_after_sub_lead_handoff_goes_to_current_sub_lead(subleads, role):
    # Card L#### D2: reports go to the current sub-lead, not the previous one.
    p = common.paths(subleads)
    r = rr.decide(send('sub-lead-games'), p, role)
    assert r and 'sub-lead-games-2' in r
    assert rr.reroute(send('sub-lead-games [x9]'), p, role) == {'to': 'sub-lead-games-2', 'message': 'L0157 審完，見卡'}


def test_current_sub_lead_passes(subleads):
    p = common.paths(subleads)
    assert rr.decide(send('sub-lead-games-2'), p, 'worker') is None
    assert rr.reroute(send('SUB-LEAD-GAMES-2'), p, 'worker') is None


def test_sub_lead_resolved_by_card_name_without_launch_record(leads):
    make_card(leads, 'L0400_lead-games.md', kind='lead', owner='sub-lead-games-2')
    assert rr.reroute(send('sub-lead-games'), common.paths(leads), 'worker')['to'] == 'sub-lead-games-2'


def test_new_sub_lead_name_resolved_by_line(leads):
    # launch.py names sub-leads sub-<line>-<term>; old sub-lead-<scope> names keep working (above)
    make_card(leads, 'L0400_lead-games.md', kind='lead', owner='sub-games-2', previous='sub-games-1')
    make_card(leads, 'L0401_steward.md', kind='lead', owner='sub-steward-3')
    p = common.paths(leads)
    assert rr.reroute(send('sub-games-1'), p, 'worker')['to'] == 'sub-games-2'
    assert rr.reroute(send('SUB-Games-1 [x9]'), p, 'worker')['to'] == 'sub-games-2'
    assert rr.decide(send('sub-games-2'), p, 'worker') is None
    assert rr.reroute(send('sub-steward-1'), p, 'worker')['to'] == 'sub-steward-3'  # short without lead-
    assert rr.decide(send('sub-nothing-1'), p, 'worker') is None  # no such card: goes as addressed


def test_unknown_sub_lead_or_empty_owner_passes(leads):
    # No sub-lead card to read: nothing to compare, so the message goes as addressed (council made only the
    # lead fail closed).
    p = common.paths(leads)
    assert rr.decide(send('sub-lead-ops'), p, 'worker') is None
    make_card(leads, 'L0401_lead-ops.md', kind='lead', owner='')
    assert rr.decide(send('sub-lead-ops'), p, 'worker') is None
    assert rr.reroute(send('sub-lead-ops'), p, 'worker') is None


def test_sub_lead_card_needs_kind_lead(leads):
    make_card(leads, 'L0402_lead-docs.md', kind='task', owner='sub-lead-docs-2')
    assert rr.reroute(send('sub-lead-docs'), common.paths(leads), 'worker') is None


def test_owner_read_after_handoff(leads):
    p = common.paths(leads)
    assert rr.decide(send('lead27'), p, 'reviewer') is None
    make_card(leads, 'L0001_lead.md', kind='lead', owner='lead28', previous='lead27')
    assert 'lead28' in rr.decide(send('lead27'), p, 'reviewer')
    assert rr.reroute(send('lead27'), p, 'reviewer')['to'] == 'lead28'


def test_role_name_lead_resolves_to_owner(leads):
    p = common.paths(leads)
    r = rr.decide(send('lead'), p, 'worker')
    assert r and '角色名' in r and 'lead27' in r
    new = rr.reroute(send('Lead'), p, 'worker')
    assert new == {'to': 'lead27', 'message': 'L0157 審完，見卡'}


def test_reroute_keeps_other_fields_and_does_not_mutate(leads):
    payload = {'tool_name': 'SendMessage', 'tool_input': {'to': 'lead26 [x1]', 'message': 'm', 'summary': 's'}}
    new = rr.reroute(payload, common.paths(leads), 'reviewer')
    assert new == {'to': 'lead27', 'message': 'm', 'summary': 's'}
    assert payload['tool_input']['to'] == 'lead26 [x1]'


@pytest.mark.parametrize('when,session,to,owner', BLOCKED_LOG)
def test_blocked_log_samples_go_to_current_lead(root, when, session, to, owner):
    make_card(root, 'L0001_lead.md', kind='lead', owner=owner)
    role = 'reviewer' if session.startswith('reviewer') else 'worker'
    p = common.paths(root)
    assert owner in rr.decide(send(to), p, role)
    assert rr.reroute(send(to), p, role)['to'] == owner


def test_sub_lead_card_without_kind_is_not_the_lead_card(root):
    # Card L#### (a3-F04): only kind lead counts; a 'lead-' short name alone does not make a lead card.
    make_card(root, 'L0022_lead-notes.md', kind='', owner='builder-L0022')
    assert common.lead_card(common.paths(root)) is None
    # no lead card now blocks instead of passing; the owner of this card is never offered
    r = rr.decide(send('lead26'), common.paths(root), 'worker')
    assert r and 'builder-L0022' not in r


@pytest.mark.parametrize('to', ['lead26', 'lead'])
def test_pay_guard_reroutes_via_subprocess(leads, monkeypatch, to):
    monkeypatch.setenv('AI_ROLE', 'reviewer')
    monkeypatch.setenv('AI_SESSION', 'reviewer-L0157')
    rc, out = run_script('pay_guard', dict(send(to), cwd=str(leads), session_id='x'))
    assert rc == 0
    d = json.loads(out)['hookSpecificOutput']
    assert d['permissionDecision'] == 'allow' and 'lead27' in d['permissionDecisionReason']
    assert d['updatedInput'] == {'to': 'lead27', 'message': 'L0157 審完，見卡'}
    assert not (leads / '20_shared' / '20_work' / 'usage' / 'blocked.log').exists()


def test_pay_guard_allows_current_lead_via_subprocess(leads, monkeypatch):
    monkeypatch.setenv('AI_ROLE', 'reviewer')
    rc, out = run_script('pay_guard', dict(send('lead27'), cwd=str(leads), session_id='x'))
    assert rc == 0 and out.strip() == ''


def test_pay_guard_reroutes_after_sub_lead_handoff_via_subprocess(subleads, monkeypatch):
    monkeypatch.setenv('AI_ROLE', 'worker')
    monkeypatch.setenv('AI_SESSION', 'builder-L0157')
    rc, out = run_script('pay_guard', dict(send('sub-lead-games'), cwd=str(subleads), session_id='x'))
    assert rc == 0
    d = json.loads(out)['hookSpecificOutput']
    assert d['permissionDecision'] == 'allow'
    assert d['updatedInput'] == {'to': 'sub-lead-games-2', 'message': 'L0157 審完，見卡'}


def test_pay_guard_denies_without_lead_card_via_subprocess(root, monkeypatch):
    monkeypatch.setenv('AI_ROLE', 'reviewer')
    monkeypatch.setenv('AI_SESSION', 'reviewer-L0157')
    rc, out = run_script('pay_guard', dict(send('lead26'), cwd=str(root), session_id='x'))
    assert rc == 0
    d = json.loads(out)['hookSpecificOutput']
    assert d['permissionDecision'] == 'deny' and '找不到' in d['permissionDecisionReason']
    assert (root / '20_shared' / '20_work' / 'usage' / 'blocked.log').exists()
