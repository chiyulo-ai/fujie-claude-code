# launch.py --dry-run checks (card L0707 D2): claude CLI on PATH, hook scripts named by the role settings, .claude/settings.json.
import importlib.util
import re
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_launch import LAUNCH, root, run  # noqa: E402,F401  (root is a fixture)

HOOK = '20_shared/10_agents/claude-code/hooks/pay_guard.py'


def load():
    spec = importlib.util.spec_from_file_location('launch_l0707', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def settings_for(*paths):
    return {'hooks': {'PreToolUse': [{'matcher': '*', 'hooks': [{'type': 'command', 'command': 'python', 'args': [p]}
                                                               for p in paths]}]},
            'statusLine': {'type': 'command', 'command': 'python "%s"' % paths[0]}}


def levels(out):
    return [lvl for lvl, _ in out]


def test_hook_scripts_reads_args_and_command_strings(tmp_path):
    a, b = (tmp_path / 'a.py').as_posix(), (tmp_path / 'b c.py').as_posix()
    s = settings_for(a, b)
    s['statusLine']['command'] = 'python "%s" --x' % b
    s['permissions'] = {'allow': ['PowerShell(python 20_shared/x.py*)']}   # not a command entry: ignored
    assert load().hook_scripts(s) == [a, b]


def test_preflight_all_present_is_ok(tmp_path, monkeypatch):
    mod = load()
    monkeypatch.delenv('AI_CLAUDE_BIN', raising=False)
    monkeypatch.setattr(mod.shutil, 'which', lambda name: 'C:/bin/claude.exe' if name == 'claude' else None)
    h = tmp_path / 'h.py'
    h.write_text('', encoding='utf-8')
    (tmp_path / '.claude').mkdir()
    (tmp_path / '.claude/settings.json').write_text('{}', encoding='utf-8')
    out = mod.preflight(types.SimpleNamespace(root=tmp_path), settings_for(h.as_posix()))
    assert levels(out) == ['OK', 'OK', 'OK']
    assert out[0][1] == '找到 claude CLI：C:/bin/claude.exe' and out[1][1] == 'hook 檔 1 個都在'


def test_preflight_reports_each_missing_item_with_fix(tmp_path, monkeypatch):
    mod = load()
    monkeypatch.delenv('AI_CLAUDE_BIN', raising=False)
    monkeypatch.setattr(mod.shutil, 'which', lambda name: None)
    gone = tmp_path.resolve() / 'hooks' / 'gone.py'
    out = mod.preflight(types.SimpleNamespace(root=tmp_path.resolve()),settings_for(gone.as_posix()))
    assert levels(out) == ['FAIL', 'FAIL', 'FAIL']
    assert '找不到 claude CLI' in out[0][1] and '修法：' in out[0][1]
    assert out[1][1].startswith('缺 hook 檔：hooks/gone.py｜修法：')
    assert out[2][1].startswith('缺 .claude/settings.json｜修法：')


def test_preflight_bad_project_settings_json_fails(tmp_path, monkeypatch):
    mod = load()
    monkeypatch.setenv('AI_CLAUDE_BIN', 'C:/bin/claude.exe')
    (tmp_path / '.claude').mkdir()
    (tmp_path / '.claude/settings.json').write_text('{bad', encoding='utf-8')
    out = mod.preflight(types.SimpleNamespace(root=tmp_path), {})
    assert levels(out) == ['OK', 'FAIL']   # no hook entries: no hook line
    assert out[1][1].startswith('.claude/settings.json 讀不了：') and '修法：' in out[1][1]


def test_dry_run_prints_three_ok_and_exits_0(root):
    code, out = run(root, 'lead', '--no-remote', '--dry-run')
    assert code == 0, out
    assert '[launch] OK 找到 claude CLI：' in out and '[launch] OK .claude/settings.json 在且是合法 JSON' in out
    assert any(ln.startswith('[launch] OK hook 檔 ') and ln.endswith(' 個都在') for ln in out.splitlines())
    assert out.rstrip().endswith('[launch] OK 乾跑，未開視窗、未寫檔')


def test_dry_run_missing_hook_and_settings_fails_exit_1_writes_nothing(root):
    (root / HOOK).unlink()
    (root / '.claude/settings.json').unlink()
    code, out = run(root, 'lead', '--no-remote', '--dry-run')
    assert code == 1, out
    assert '[launch] FAIL 缺 hook 檔：%s｜修法：' % HOOK in out
    assert '[launch] FAIL 缺 .claude/settings.json｜修法：' in out
    assert '[launch] FAIL 乾跑檢查 2 項沒過' in out and '[launch] OK 乾跑' not in out
    assert not (root / '20_shared/20_work/usage/bundles').exists() and not (root / '20_shared/20_work/usage/launch').exists()


def test_settings_files_name_only_existing_hooks():
    # every hook script the 5 role settings name is shipped in hooks/ (a renamed hook would fail every dry run)
    hooks = LAUNCH.parent / 'hooks'
    for f in (LAUNCH / 'settings').glob('*.settings.json'):
        text = f.read_text(encoding='utf-8')
        for name in set(re.findall(r'claude-code/hooks/(\w+\.py)', text)):
            assert (hooks / name).is_file(), (f.name, name)
