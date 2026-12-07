# Tests for subagent_report_check.py (SubagentStop): first-line format from check config, line cap, loop guard.
# Usage: python -m pytest 20_shared/10_agents/claude-code/hooks/tests/test_subagent_report_check.py -q -p no:cacheprovider
# Exit codes: pytest's (0 all passed, 1 some failed).
import importlib.util
import json
import os
import subprocess
import sys

HOOK = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'subagent_report_check.py'))
FIRST = r'^\d{2}:\d{2} (?:[LXWSM]\d{4} )?(?:done|partial|blocked|failed|unknown)(?:：|: ?)\S'


def make_root(tmp_path, max_lines=None, config=True):
    root = tmp_path / 'root'
    (root / '10_rulebook' / '50_settings' / 'common').mkdir(parents=True)
    (root / '20_shared').mkdir()
    if config:
        d = root / '20_shared' / '30_tools' / 'cli' / 'check'
        d.mkdir(parents=True)
        (d / 'config.json').write_text(json.dumps({'report_first_line': FIRST}), encoding='utf-8')
    if max_lines is not None:
        (root / '10_rulebook' / '50_settings' / 'common' / 'reply.json').write_text(json.dumps(
            {'entries': [{'id': 'common.reply.report_max_lines', 'value': max_lines}]}), encoding='utf-8')
    return root


def run(root, msg, **extra):
    p = {'hook_event_name': 'SubagentStop', 'agent_type': 'Explore', 'last_assistant_message': msg}
    p.update(extra)
    env = dict(os.environ, AI_ROOT=str(root))
    env.pop('CC_ROOT', None)
    r = subprocess.run([sys.executable, '-B', HOOK], input=json.dumps(p, ensure_ascii=False).encode('utf-8'),
                       capture_output=True, env=env, timeout=60)
    assert r.returncode == 0
    out = r.stdout.decode('utf-8')
    return json.loads(out) if out else None


GOOD = '16:20 done: 找到 3 處\nEvidence: a.py:12'


def test_good_report_passes(tmp_path):
    assert run(make_root(tmp_path), GOOD) is None


def test_card_id_and_fullwidth_colon_pass(tmp_path):
    assert run(make_root(tmp_path), '16:20 L0001 partial：3 項中完成 2') is None


def test_bad_first_line_blocks(tmp_path):
    out = run(make_root(tmp_path), '我查完了，結果如下\n- a')
    assert out['decision'] == 'block'
    assert '首行' in out['reason'] and 'Explore' in out['reason']


def test_too_many_lines_blocks_default_6(tmp_path):
    msg = GOOD + '\n' + '\n'.join('x%d' % i for i in range(5))
    out = run(make_root(tmp_path), msg)
    assert out['decision'] == 'block' and '共 7 行，上限 6 行' in out['reason']
    assert run(make_root(tmp_path / 'b'), GOOD + '\n' + '\n'.join('x%d' % i for i in range(4))) is None


def test_max_lines_from_setting(tmp_path):
    msg = GOOD + '\nx1\nx2'
    out = run(make_root(tmp_path, max_lines=3), msg)
    assert out['decision'] == 'block' and '上限 3 行' in out['reason']


def test_blank_lines_not_counted(tmp_path):
    assert run(make_root(tmp_path, max_lines=2), '\n16:20 done: a\n\n\nEvidence: b\n') is None


def test_stop_hook_active_never_blocks(tmp_path):
    assert run(make_root(tmp_path), 'bad', stop_hook_active=True) is None


def test_no_config_checks_only_length(tmp_path):
    root = make_root(tmp_path, config=False)
    assert run(root, 'free text') is None
    out = run(root, '\n'.join('x%d' % i for i in range(7)))
    assert out['decision'] == 'block' and '首行' not in out['reason']


def test_empty_message_and_other_event_skip(tmp_path):
    root = make_root(tmp_path)
    assert run(root, '') is None
    assert run(root, 'bad', hook_event_name='Stop') is None


def write_transcript(tmp_path, records):
    t = tmp_path / 'agent.jsonl'
    t.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in records) + '\n', encoding='utf-8')
    return str(t)


def handback_record(msg):
    return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [
        {'type': 'tool_use', 'id': 'toolu_1', 'name': 'SubagentHandback', 'input': {'message': msg}}]}}


def test_handback_closing_line_not_blocked(tmp_path):
    # Report went through SubagentHandback; last_assistant_message is only a closing sentence.
    t = write_transcript(tmp_path, [{'type': 'user', 'message': {'role': 'user', 'content': 'go'}},
                                    handback_record(GOOD),
                                    {'type': 'assistant', 'message': {'role': 'assistant',
                                                                      'content': [{'type': 'text', 'text': '已交件。'}]}}])
    assert run(make_root(tmp_path), '已交件。', agent_transcript_path=t) is None


def test_transcript_without_handback_still_checked(tmp_path):
    t = write_transcript(tmp_path, [{'type': 'assistant', 'message': {'content': [
        {'type': 'text', 'text': 'SubagentHandback 這個字出現在文字裡不算'},
        {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': 'a'}}]}}])
    out = run(make_root(tmp_path), '我查完了', agent_transcript_path=t)
    assert out['decision'] == 'block'


def test_missing_or_broken_transcript_still_checked(tmp_path):
    root = make_root(tmp_path)
    assert run(root, '我查完了', agent_transcript_path=str(tmp_path / 'nope.jsonl'))['decision'] == 'block'
    bad = tmp_path / 'bad.jsonl'
    bad.write_text('{not json SubagentHandback\n', encoding='utf-8')
    assert run(root, '我查完了', agent_transcript_path=str(bad))['decision'] == 'block'


def test_fixed_parameters():
    spec = importlib.util.spec_from_file_location('subagent_report_check_p', HOOK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.CHECK_CONFIG == '20_shared/30_tools/cli/check/config.json'
    assert m.MAX_LINES_SETTING == 'common.reply.report_max_lines'
    assert m.DEFAULT_MAX_LINES == 6
    assert m.HANDBACK_TOOL == 'SubagentHandback'
