# mojibake_check.py：find() 判定與 main() 輸出；log() 換成記錄函式
import json

import pytest

from conftest import call_main, load
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

m = load('mojibake_check')
B64 = ('QWxhZGRpbjpvcGVuIHNlc2FtZQ0K' * 10)[:260]
LOGS = []
m.log = lambda sid, n, active: LOGS.append((sid, n, active))


@pytest.mark.parametrize('text,want', [
    ('02:40\n- 完成：寫 hook\n接下來：無', 0),
    ('結果：' + B64, 260),
    ('雜湊 ' + 'ab12' * 16 + ' 全同', 0),
    ('這是很長的中文段落，沒有空白。' * 60, 0),
    (f'{C_DRIVE}\\repo\\40_system\\10_ai\\claude-code\\hooks\\root_guard.py', 0),
    ('a' * 300, 0),
    ('a' * 400, 400),
    ('x.' * 250, 500),
    ('https://code.claude.com/docs/en/hooks.md#stop-decision-control', 0),
])
def test_find(text, want):
    assert m.find(text) == want


def run(**kw):
    raw = call_main(m.main, dict({'hook_event_name': 'Stop', 'session_id': 's1'}, **kw))
    return json.loads(raw) if raw else None


def setup_function():
    LOGS.clear()


def test_clean_no_output():
    assert run(last_assistant_message='完成') is None and LOGS == []


def test_hit_continues_once():
    o = run(stop_hook_active=False, last_assistant_message=B64)
    assert '260' in o['systemMessage'] and '停手' in o['hookSpecificOutput']['additionalContext']
    assert LOGS == [('s1', 260, False)]


def test_hit_when_active_no_loop():
    o = run(stop_hook_active=True, last_assistant_message=B64)
    assert 'systemMessage' in o and 'hookSpecificOutput' not in o


def test_subagent_and_other_event_skipped():
    assert run(agent_id='a1', last_assistant_message=B64) is None
    assert run(hook_event_name='UserPromptSubmit', last_assistant_message=B64) is None


def test_bad_json_silent():
    assert call_main(m.run, b'not json') == ''
