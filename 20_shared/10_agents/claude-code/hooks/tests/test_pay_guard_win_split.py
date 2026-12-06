# pay_guard.py on long Bash commands that Claude Code may split on Windows (setting disableWindowsBashCommandSplit).
# Docs checked 2026-12-06 (hooks, settings-reference): they do not say whether PreToolUse gets the command before or
# after the split, so this covers both: the whole long command, and each piece the split could hand over.
import json
import shutil
from pathlib import Path

import pytest

import common
from conftest import HOOKS, load
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

m = load('pay_guard')
REAL = Path(HOOKS).resolve().parents[3] / '10_rulebook' / 'denylist.json'
LONG = 'echo ' + 'a' * 9000   # past cmd.exe's 8191-character line limit, the kind of command the split is for


@pytest.fixture
def data(root):
    shutil.copy(REAL, root / '10_rulebook' / 'denylist.json')
    return json.loads(REAL.read_text(encoding='utf-8'))


def hit(root, data, cmd):
    r = m.check(common.paths(root), data, {'tool_name': 'Bash', 'tool_input': {'command': cmd}, 'cwd': str(root)}, 'worker')
    return r[0]['id'] if r else None


CASES = [
    ('git push', 'push'),
    ('curl https://api.openai.com/v1/chat/completions -d "{}"', 'paid-guard'),
    (f'cat 20_shared/{IDN}/a.key', 'identity-read'),
    ('rm -rf build', 'no-direct-delete'),
]


@pytest.mark.parametrize('action,rule', CASES)
def test_whole_long_command_is_judged(root, data, action, rule):
    assert hit(root, data, LONG + ' && ' + action) == rule
    assert hit(root, data, action + ' && ' + LONG) == rule


@pytest.mark.parametrize('action,rule', CASES)
def test_long_multiline_command_is_judged(root, data, action, rule):
    assert hit(root, data, LONG + '\n' + action) == rule


@pytest.mark.parametrize('action,rule', CASES)
def test_each_split_piece_is_judged(root, data, action, rule):
    # if the hook gets one piece at a time, the piece that carries the action must still be caught
    pieces = [LONG[:4000], LONG[4000:], action]
    assert [hit(root, data, p) for p in pieces] == [None, None, rule]


def test_long_harmless_command_passes(root, data):
    assert hit(root, data, LONG + ' && git status') is None
