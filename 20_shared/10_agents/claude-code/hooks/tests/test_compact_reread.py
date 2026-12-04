# compact_reread.py: after an auto compact, tell the session to re-read its card (ct-06).
import json

from conftest import run_script


def test_compact_points_to_card(root):
    card = root / '20_shared' / '20_work' / 'cards' / 'L0002_demo.md'
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text('---\nid: L0002\n---\n', encoding='utf-8')
    code, out = run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': 'compact'},
                           {'AI_ROOT': str(root), 'AI_CARD': str(card)})
    o = json.loads(out)['hookSpecificOutput']
    assert code == 0 and o['hookEventName'] == 'SessionStart'
    assert 'L0002_demo.md' in o['additionalContext'] and str(root) not in o['additionalContext']
    assert '先重讀卡' in o['additionalContext']


def test_compact_without_card_still_reminds(root):
    code, out = run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': 'compact'}, {'AI_ROOT': str(root), 'AI_CARD': ''})
    assert code == 0 and '先重讀自己的卡' in json.loads(out)['hookSpecificOutput']['additionalContext']


def test_other_sources_are_silent(root):
    for src in ('startup', 'resume', 'clear'):
        assert run_script('compact_reread', {'hook_event_name': 'SessionStart', 'source': src}, {'AI_ROOT': str(root)}) == (0, '')


def test_bad_input_is_silent(root):
    assert run_script('compact_reread', b'not json', {'AI_ROOT': str(root)}) == (0, '')
