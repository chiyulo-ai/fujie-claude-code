# W0950：擋下理由都附「改法：」1 行；pay_guard 在 guard 沒有 hint 時用 ID_HINTS，root_guard 附 HINT。
import json
from pathlib import Path

import pytest

import common
from conftest import HOOKS, load, run_script

m = load('pay_guard')
rg = load('root_guard')
PACK_ROOT = Path(HOOKS).resolve().parents[3]
SHIPPED = PACK_ROOT / '10_rulebook' / 'denylist.json'           # read only, never copied into a fixture
CHECK_CFG = PACK_ROOT / '20_shared' / '30_tools' / 'cli' / 'check' / 'config.json'

OWN_HINT = '自帶的改法。'
FIXTURE = {'reason': '已擋下。記進卡的 Open，改做下一項。', 'items': [
    {'id': 'no-direct-delete', 'name': '直接刪除', 'scope': ['all'],
     'guard': [{'tools': ['PowerShell'], 'regex': r'^\s*Remove-Item\b'}]},
    {'id': 'push', 'name': '推送', 'scope': ['all'],
     'guard': [{'tools': ['PowerShell'], 'regex': r'\bgit\s+push\b', 'hint': OWN_HINT}]},
    {'id': 'zz-new', 'name': '新項', 'scope': ['all'],
     'guard': [{'tools': ['PowerShell'], 'regex': r'^\s*zz-cmd\b'}]},
]}


@pytest.fixture
def data(root):
    (root / '10_rulebook' / 'denylist.json').write_text(json.dumps(FIXTURE, ensure_ascii=False), encoding='utf-8')
    return FIXTURE


def deny_reason(root, cmd):
    env = {'AI_ROOT': str(root), 'AI_SESSION': 'worker-L0001', 'AI_ROLE': 'worker'}
    code, out = run_script('pay_guard', {'hook_event_name': 'PreToolUse', 'tool_name': 'PowerShell',
                                         'tool_input': {'command': cmd}, 'cwd': str(root)}, env)
    o = json.loads(out)['hookSpecificOutput']
    assert code == 0 and o['permissionDecision'] == 'deny'
    return o['permissionDecisionReason']


def all_hints():
    return dict(m.ID_HINTS, DEFAULT_HINT=m.DEFAULT_HINT, ROOT_HINT=rg.HINT)


def test_every_hintless_shipped_id_has_fallback():
    shipped = json.loads(SHIPPED.read_text(encoding='utf-8'))
    for item in shipped['items']:
        if any(not g.get('hint') for g in item.get('guard', [])):
            assert item['id'] in m.ID_HINTS, item['id']
    for k, hint in all_hints().items():
        assert hint.strip() and '\n' not in hint, k


def test_hints_have_no_banned_words():
    words = set(json.loads(CHECK_CFG.read_text(encoding='utf-8'))['banned_words'])
    words |= set(common.setting_first(common.paths(PACK_ROOT), ['common.reply.banned_words'], []) or [])
    assert words
    hits = {k: [w for w in words if w in h] for k, h in all_hints().items()}
    assert not {k: v for k, v in hits.items() if v}


def test_hintless_guard_gets_id_hint(root, data):
    reason = deny_reason(root, 'Remove-Item x.txt')
    assert reason.count('改法：') == 1 and reason.endswith('改法：' + m.ID_HINTS['no-direct-delete'])


def test_guard_with_own_hint_not_doubled(root, data):
    reason = deny_reason(root, 'git push origin main')
    assert OWN_HINT in reason and '改法：' not in reason


def test_unknown_id_uses_default(root, data):
    assert deny_reason(root, 'zz-cmd now').endswith('改法：' + m.DEFAULT_HINT)


def test_root_guard_reason_has_fix_line(root):
    env = {'CC_ROOT': str(root), 'AI_ROOT': str(root)}
    code, out = run_script('root_guard', {'hook_event_name': 'PreToolUse', 'tool_name': 'Write',
                                          'tool_input': {'file_path': str(root / 'stray.txt')}, 'cwd': str(root)}, env)
    reason = json.loads(out)['hookSpecificOutput']['permissionDecisionReason']
    assert code == 0 and reason.endswith('。' + rg.HINT) and 'stray.txt' in reason
