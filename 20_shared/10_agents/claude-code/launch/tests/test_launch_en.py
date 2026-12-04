"""卡 L####：launch 中英雙收（sub-lead frontier、API 計費同意、首句取自 first_prompts.py）。"""
import importlib.util

from test_launch import LAUNCH, card, lead_with_decisions, root, run, stamp  # noqa: F401  (root is a fixture)


def load_launch():
    spec = importlib.util.spec_from_file_location('launch_en', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_sub_lead_frontier_zh_en():
    rx = load_launch().SUB_LEAD_TIER_RE   # L####: generalised from frontier to any tier/effort
    assert rx.match('- 2026-11-30 11:49 使用者指明：sub-lead 用 frontier').groups() == ('frontier', None)
    assert rx.match('- 2026-11-30 11:49 User specified: sub-lead uses frontier').groups() == ('frontier', None)
    assert rx.match('- 2026-12-03 01:30 使用者指明：sub-lead 用 strong/high').groups() == ('strong', 'high')
    assert rx.match('- 2026-12-03 01:30 User specified: sub-lead uses strong/xhigh').groups() == ('strong', 'xhigh')
    assert not rx.match('- 2026-12-03 01:30 使用者指明：sub-lead 用 strongest')
    assert not rx.match('- 2026-12-03 01:30 使用者指明：sub-lead 用 strong/huge')


def test_billing_consent_zh_en(root):
    c = card(root)
    for line in ('%s 使用者同意：API 計費 L0002' % stamp(1), '%s User approved: API billing L0002' % stamp(1)):
        lead_with_decisions(root, line)
        code, out = run(root, 'worker', '--card', str(c), '--billing', 'api', '--dry-run')
        assert code == 0, (line, out)
