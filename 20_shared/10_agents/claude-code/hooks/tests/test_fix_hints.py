# W0950：擋下理由都附「改法：」1 行；pay_guard 在 guard 沒有 hint 時用 ID_HINTS，root_guard 附 HINT。
import json
import shutil
from pathlib import Path

import pytest

from conftest import HOOKS, load, run_script

m = load('pay_guard')
rg = load('root_guard')
REAL = Path(HOOKS).resolve().parents[3] / '10_rulebook' / 'denylist.json'


@pytest.fixture
def data(root):
    shutil.copy(REAL, root / '10_rulebook' / 'denylist.json')
    return json.loads(REAL.read_text(encoding='utf-8'))


def deny_reason(root, tool, ti, role='worker'):
    env = {'AI_ROOT': str(root), 'AI_SESSION': 'worker-L0001', 'AI_ROLE': role}
    code, out = run_script('pay_guard', {'hook_event_name': 'PreToolUse', 'tool_name': tool,
                                         'tool_input': ti, 'cwd': str(root)}, env)
    o = json.loads(out)['hookSpecificOutput']
    assert code == 0 and o['permissionDecision'] == 'deny'
    return o['permissionDecisionReason']


def test_every_hintless_denylist_id_has_fallback(data):
    for item in data['items']:
        guards = item.get('guard', [])
        if any(not g.get('hint') for g in guards):
            assert item['id'] in m.ID_HINTS, item['id']
    for hint in list(m.ID_HINTS.values()) + [m.DEFAULT_HINT, rg.HINT]:
        assert hint.strip() and '\n' not in hint


def test_hintless_guard_gets_fix_line(root, data):
    reason = deny_reason(root, 'PowerShell', {'command': 'Remove-Item x.txt'})
    assert reason.count('改法：') == 1 and m.ID_HINTS['no-direct-delete'] in reason


def test_guard_with_own_hint_not_doubled(root, data):
    item = next(i for i in data['items'] if any(g.get('hint') for g in i.get('guard', [])))
    g = next(g for g in item['guard'] if g.get('hint'))
    assert '改法：' + m.ID_HINTS.get(item['id'], m.DEFAULT_HINT) not in g['hint']


def test_unknown_id_uses_default(root, monkeypatch):
    monkeypatch.setattr(m, 'check', lambda pp, data, p, role: ({'id': 'zz-new', 'name': 'n'}, {}))
    (root / '10_rulebook' / 'denylist.json').write_text(json.dumps({'items': [{'id': 'zz-new'}]}), encoding='utf-8')
    out = []
    monkeypatch.setattr(m.common, 'emit', out.append)
    monkeypatch.setenv('AI_ROOT', str(root))
    m.main({'tool_name': 'Bash', 'tool_input': {'command': 'x'}, 'cwd': str(root)})
    assert out and out[0]['hookSpecificOutput']['permissionDecisionReason'].endswith('改法：' + m.DEFAULT_HINT)


def test_root_guard_reason_has_fix_line(root):
    env = {'CC_ROOT': str(root), 'AI_ROOT': str(root)}
    code, out = run_script('root_guard', {'hook_event_name': 'PreToolUse', 'tool_name': 'Write',
                                          'tool_input': {'file_path': str(root / 'stray.txt')}, 'cwd': str(root)}, env)
    reason = json.loads(out)['hookSpecificOutput']['permissionDecisionReason']
    assert code == 0 and reason.endswith('。' + rg.HINT) and 'stray.txt' in reason
