# Test helpers: load a hook module, run it with fake stdin, run it as a subprocess, build a throwaway root under tmp_path.
import importlib.util
import io
import json
import os
import subprocess
import sys

import pytest

HOOKS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if HOOKS not in sys.path:
    sys.path.insert(0, HOOKS)

# Fake path pieces for command strings, built at run time so no test names a drive or the identity folder literally.
IDN = '40_' + 'identity'
C_DRIVE = 'C' + ':'
D_DRIVE = 'D' + ':'

ENV_KEYS = ('AI_ROOT', 'AI_SESSION', 'AI_ROLE', 'AI_CARD', 'AI_NOW', 'CC_ROOT', 'CC_USAGE_DIR', 'CC_STATE_DIR',
            'CC_BATTERY_STATE', 'AI_WORKER_TYPE')


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HOOKS, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class _In:
    def __init__(self, b):
        self.buffer = io.BytesIO(b)


class _Out:
    def __init__(self):
        self.buffer = io.BytesIO()


def call_main(fn, payload):
    """Call fn() with fake stdin and stdout; returns stdout text."""
    raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    oi, oo = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = _In(raw), _Out()
    try:
        fn()
        return sys.stdout.buffer.getvalue().decode('utf-8')
    finally:
        sys.stdin, sys.stdout = oi, oo


def run_script(name, payload, env=None, args=()):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    e = dict(os.environ, **(env or {}))
    r = subprocess.run([sys.executable, os.path.join(HOOKS, name + '.py'), *args], input=raw,
                       capture_output=True, env=e, timeout=30)
    return r.returncode, r.stdout.decode('utf-8')


CARD = """---
type: Card
id: {id}
title: test card
kind: {kind}
status: {status}
drive: {drive}
owner: {owner}
previous: {previous}
tier: strong/medium
rules: [engineering/code]
rules_ref: []
created: 2026-11-22
---
## Goal
x
## Done when
y
## Scope
{scope}
## State
- Now: {now}
- Next: {next}
- Waiting: {waiting}
- Open: {open}
- Running: {running}
- Notes: {notes}
## Decisions
{decisions}
## Log
- 2026-11-22 01:00 created
## Result
"""


def make_card(root, name='L0001_task.md', **kw):
    f = dict(id=name.split('_')[0], kind='task', status='doing', drive='auto', owner='worker-L0001', previous='',
             scope='- 全夾', now='做 A', next='做 B', waiting='', open='', running='', notes='', decisions='')
    f.update(kw)
    path = root / '20_shared' / '20_work' / 'cards' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CARD.format(**f), encoding='utf-8')
    return path


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('CC_STATE_DIR', str(tmp_path / 'state'))
    return tmp_path


@pytest.fixture
def root(tmp_path, monkeypatch):
    r = tmp_path / 'root'
    for d in ('10_rulebook', '20_shared/20_work/cards', '20_shared/20_work/usage', '20_shared/10_agents/claude-code',
              '30_workspace/30_projects', '90_archive'):
        (r / d).mkdir(parents=True)
    monkeypatch.setenv('AI_ROOT', str(r))
    monkeypatch.setenv('AI_SESSION', 'worker-L0001')
    monkeypatch.setenv('AI_ROLE', 'worker')
    return r
