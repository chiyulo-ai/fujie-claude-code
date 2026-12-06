# Tests for post_edit_check.py (PostToolUse): .py syntax, .md via a stub check.py, skips, fixed parameters.
# Usage: python -m pytest 20_shared/10_agents/claude-code/hooks/tests/test_post_edit_check.py -q -p no:cacheprovider
# Exit codes: pytest's (0 all passed, 1 some failed).
import importlib.util
import json
import os
import subprocess
import sys

HOOK = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'post_edit_check.py'))

# Stub check.py: records its argv, reports WARN path-sep when the file holds a backslash.
STUB = r'''
import json, sys
from pathlib import Path
rel = sys.argv[-1]
Path("argv.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
bad = "\\" in Path(rel).read_text(encoding="utf-8")
res = [{"name": "path-sep", "status": "WARN" if bad else "OK", "summary": "s", "details": [rel + ":1 x\\y"] if bad else []}]
print(json.dumps({"results": res, "status": "WARN" if bad else "OK"}))
'''


def make_root(tmp_path, stub=True):
    root = tmp_path / 'root'
    (root / '10_rulebook').mkdir(parents=True)
    (root / '20_shared').mkdir()
    if stub:
        d = root / '20_shared' / '30_tools' / 'cli' / 'check'
        d.mkdir(parents=True)
        (d / 'check.py').write_text(STUB, encoding='utf-8')
    return root


def run(root, payload):
    env = dict(os.environ, AI_ROOT=str(root))
    env.pop('CC_ROOT', None)
    r = subprocess.run([sys.executable, '-B', HOOK], input=json.dumps(payload).encode('utf-8'),
                       capture_output=True, env=env, timeout=60)
    return r.returncode, r.stderr.decode('utf-8')


def payload(path, tool='Write'):
    return {'hook_event_name': 'PostToolUse', 'tool_name': tool, 'tool_input': {'file_path': str(path)}}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))
    return path


def test_py_syntax_error_exit2(tmp_path):
    root = make_root(tmp_path)
    f = write(root / 'a.py', 'def f(:\n    pass\n')
    code, err = run(root, payload(f))
    assert code == 2
    assert 'a.py' in err and 'py 語法' in err and '第 1 行' in err


def test_py_ok_exit0(tmp_path):
    root = make_root(tmp_path)
    f = write(root / 'a.py', 'x = 1\n')
    assert run(root, payload(f, 'Edit')) == (0, '')


def test_md_warn_exit2_with_details(tmp_path):
    root = make_root(tmp_path)
    f = write(root / 'docs' / 'n.md', 'see 20_shared\\x\n')
    code, err = run(root, payload(f, 'Edit'))
    assert code == 2
    assert 'WARN path-sep' in err and 'docs/n.md:1' in err
    argv = json.loads((root / 'argv.json').read_text(encoding='utf-8'))
    assert argv == ['--only', 'md-frontmatter,path-sep,banned-words', '--json', 'docs/n.md']


def test_md_ok_exit0(tmp_path):
    root = make_root(tmp_path)
    f = write(root / 'n.md', 'fine\n')
    assert run(root, payload(f, 'MultiEdit')) == (0, '')


def test_md_without_check_tool_skips(tmp_path):
    root = make_root(tmp_path, stub=False)
    f = write(root / 'n.md', 'see 20_shared\\x\n')
    assert run(root, payload(f)) == (0, '')


def test_outside_root_skips(tmp_path):
    root = make_root(tmp_path)
    f = write(tmp_path / 'other' / 'a.py', 'def f(:\n')
    assert run(root, payload(f)) == (0, '')


def test_other_tool_event_and_type_skip(tmp_path):
    root = make_root(tmp_path)
    bad = write(root / 'a.py', 'def f(:\n')
    assert run(root, payload(bad, 'Read')) == (0, '')
    assert run(root, dict(payload(bad), hook_event_name='PreToolUse')) == (0, '')
    txt = write(root / 'a.txt', 'def f(:\n')
    assert run(root, payload(txt)) == (0, '')


def test_bad_input_silent(tmp_path):
    root = make_root(tmp_path)
    env = dict(os.environ, AI_ROOT=str(root))
    r = subprocess.run([sys.executable, '-B', HOOK], input=b'not json', capture_output=True, env=env, timeout=60)
    assert (r.returncode, r.stderr) == (0, b'')


def test_long_output_capped(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('post_edit_check_t', HOOK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    root = make_root(tmp_path)
    f = write(root / 'n.md', 'x\n')
    monkeypatch.setattr(m, 'md_issues', lambda r, rel: ['line %d' % i for i in range(30)])
    monkeypatch.setattr(m.common, 'read_input', lambda: payload(f))
    monkeypatch.setenv('AI_ROOT', str(root))
    errs = []
    monkeypatch.setattr(m.sys, 'stderr', type('E', (), {'buffer': type('B', (), {
        'write': lambda self, b: errs.append(b.decode('utf-8')), 'flush': lambda self: None})()})())
    assert m.main() == 2
    out = ''.join(errs)
    assert 'line 19' in out and 'line 20' not in out and '另 10 行' in out


def test_fixed_parameters():
    spec = importlib.util.spec_from_file_location('post_edit_check_p', HOOK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.TOOLS == ('Write', 'Edit', 'MultiEdit')
    assert m.MD_CHECKS == 'md-frontmatter,path-sep,banned-words'
    assert m.CHECK_PY == '20_shared/30_tools/cli/check/check.py'
    assert m.CHECK_TIMEOUT == 20
    assert m.MAX_LINES == 20
