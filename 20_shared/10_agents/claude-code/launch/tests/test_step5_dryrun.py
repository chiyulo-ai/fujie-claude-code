# Purpose: README「選配安裝」第 1–5 步端到端：本機 HEAD 乾淨 clone fujie 與本包 → 疊 3 夾 → settings index/check → launch.py lead --dry-run，比對 command 行的必要旗標。第 6 步（開真 session）不測。
# Usage: 疊進 fujie 後由 run_tests.py 帶到；單跑 python -m pytest -p no:cacheprovider tests/test_step5_dryrun.py。來源：環境變數 FUJIE_SRC、FUJIE_CC_SRC（本機 git 夾），沒給就找根本身與根旁同層的 fujie、fujie-claude-code；找不到就 skip。不連網：只 clone 本機路徑；claude 換成假檔（AI_CLAUDE_BIN），不開 session、不花額度。
# Exit codes: pytest 慣例：0 全過（含 skip）、1 有不過。
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[5]   # <root>/20_shared/10_agents/claude-code/launch/tests/<this>
LAUNCH_REL = '20_shared/10_agents/claude-code/launch/launch.py'
SETTINGS_REL = '20_shared/30_tools/cli/settings/settings.py'
OVERLAY_DIRS = ('10_rulebook', '20_shared', '.claude')   # README 第 3 步：只疊這 3 夾
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
FAKE_CLAUDE = 'import sys\nsys.exit(0)\n'   # never reached by --dry-run; guards against a real session if it were


def title(path):
    try:
        return Path(path, 'README.md').read_text(encoding='utf-8').splitlines()[0].strip()
    except (OSError, IndexError):
        return ''


def pick_source(env_key, heading, candidates):
    """First candidate whose README heading matches and that has a git HEAD; None when none qualifies."""
    given = os.environ.get(env_key)
    for cand in ([Path(given)] if given else candidates):
        if title(cand) != heading:
            continue
        r = subprocess.run(['git', '-C', str(cand), 'rev-parse', 'HEAD'], capture_output=True)
        if r.returncode == 0:
            return cand.resolve()
    return None


def git_sources():
    if not shutil.which('git'):
        pytest.skip('沒有 git')
    fujie = pick_source('FUJIE_SRC', '# fujie', [ROOT, ROOT.parent / 'fujie'])
    cc = pick_source('FUJIE_CC_SRC', '# fujie-claude-code', [ROOT, ROOT.parent / 'fujie-claude-code'])
    if not (fujie and cc):
        pytest.skip('找不到 fujie 或 fujie-claude-code 的本機 git 夾（設 FUJIE_SRC、FUJIE_CC_SRC，或照 README 放同一層）')
    return fujie, cc


def overlay(src, dst):
    """README step 3. robocopy on Windows (exit 0-7 = success), copytree elsewhere."""
    if os.name == 'nt' and shutil.which('robocopy'):
        r = subprocess.run(['robocopy', str(src), str(dst), '/E', '/NJH', '/NJS', '/NFL', '/NDL', '/NP'], capture_output=True)
        assert r.returncode < 8, 'robocopy %s → %s 結束碼 %d' % (src, dst, r.returncode)
    else:
        shutil.copytree(src, dst, dirs_exist_ok=True)


def py(cwd, env, *args):
    r = subprocess.run([sys.executable, *args], cwd=str(cwd), env=env, capture_output=True, timeout=300)
    return r.returncode, r.stdout.decode('utf-8', 'replace') + r.stderr.decode('utf-8', 'replace')


def clean_env(root, fake=None):
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith('AI_') or k.startswith('CLAUDE') or k in ('CC_ROOT', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'))}
    env.update(AI_ROOT=str(root), PYTHONIOENCODING='utf-8', GIT_TERMINAL_PROMPT='0', PYTHONDONTWRITEBYTECODE='1')
    if fake:
        env['AI_CLAUDE_BIN'] = str(fake)
    return env


SNAPSHOT_SKIP = {'.git', '__pycache__'}   # git internals and Python bytecode are not launcher writes


def snapshot(root):
    """Work-tree files with size and mtime: dry run must not write."""
    return {p.relative_to(root).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob('*')
            if p.is_file() and not SNAPSHOT_SKIP.intersection(p.relative_to(root).parts)}


TOKEN_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|(\S+)')


def tokens(cmdline):
    """Undo launch.quote(): args with spaces or quotes are wrapped in "..." with \\" inside."""
    return [m.group(1).replace('\\"', '"') if m.group(1) is not None else m.group(2) for m in TOKEN_RE.finditer(cmdline)]


def test_tokens_undo_quote():
    assert tokens('--a x "b c" "" "say \\"hi\\"" dir\\sub\\f.md') == ['--a', 'x', 'b c', '', 'say "hi"', 'dir\\sub\\f.md']


def test_snapshot_skips_git_and_bytecode(tmp_path):
    (tmp_path / 'a.txt').write_text('x', encoding='utf-8')
    before = snapshot(tmp_path)
    for d in ('.git', 'x/__pycache__'):
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / 'f').write_text('y', encoding='utf-8')
    assert snapshot(tmp_path) == before == {'a.txt': before['a.txt']}
    (tmp_path / 'b.txt').write_text('z', encoding='utf-8')
    assert 'b.txt' in snapshot(tmp_path)


def value(args, flag):
    assert flag in args, 'command 缺 %s' % flag
    i = args.index(flag)
    assert i + 1 < len(args) and not args[i + 1].startswith('--'), '%s 沒帶值' % flag
    return args[i + 1]


def inside(path, root):
    try:
        Path(path).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


@pytest.fixture(scope='module')
def stack(tmp_path_factory):
    """README steps 1-4 on fresh clones; returns (fujie root, env for launch.py)."""
    fujie_src, cc_src = git_sources()
    base = tmp_path_factory.mktemp('step5')
    fujie, cc = base / 'fujie', base / 'fujie-claude-code'
    for src, dst in ((fujie_src, fujie), (cc_src, cc)):   # steps 1-2, local path: no network
        r = subprocess.run(['git', 'clone', '-q', str(src), str(dst)], capture_output=True, env=clean_env(base))
        assert r.returncode == 0, r.stderr.decode('utf-8', 'replace')
    for d in OVERLAY_DIRS:   # step 3
        assert (cc / d).is_dir(), '本包 HEAD 缺 %s/' % d
        overlay(cc / d, fujie / d)
    env = clean_env(fujie)
    code, out = py(fujie, env, SETTINGS_REL, 'index', '--apply')   # step 4
    assert code == 0, out
    code, out = py(fujie, env, SETTINGS_REL, 'check')
    assert code == 0 and '[settings] OK' in out, out
    fake = base / 'fake_claude.py'
    fake.write_text(FAKE_CLAUDE, encoding='utf-8')
    return fujie, clean_env(fujie, fake)


def test_steps_1_to_4_overlay(stack):
    fujie, _ = stack
    assert title(fujie) == '# fujie'   # top README stays fujie's (step 3 does not copy the package README)
    for rel in (LAUNCH_REL, '20_shared/10_agents/claude-code/hooks/pay_guard.py', '.claude/settings.json',
                '10_rulebook/50_settings/agents/claude-code', '10_rulebook/50_settings/index.md'):
        assert (fujie / rel).exists(), '疊包後缺 %s' % rel


def test_step5_dry_run_lead(stack):
    fujie, env = stack
    before = snapshot(fujie)
    code, out = py(fujie, env, LAUNCH_REL, 'lead', '--dry-run')
    assert code == 0, out
    assert snapshot(fujie) == before, '乾跑寫了檔'
    lines = out.splitlines()
    root_line = next((l for l in lines if l.startswith('root=')), '')
    assert Path(root_line[5:]).resolve() == fujie.resolve(), out   # ran against the fresh clone, not this repo
    assert '[launch] OK 乾跑，未開視窗、未寫檔' in lines, out
    for ok in ('[launch] OK 找到 claude CLI：', '[launch] OK hook 檔 ', '[launch] OK .claude/settings.json 在且是合法 JSON'):
        assert any(l.startswith(ok) for l in lines), '缺預檢 %s\n%s' % (ok, out)
    assert '[launch] FAIL' not in out, out
    assert 'billing=subscription' in lines, out
    clear = next((l for l in lines if l.startswith('env 清除=')), '')
    assert 'ANTHROPIC_API_KEY' in clear and 'ANTHROPIC_AUTH_TOKEN' in clear, out

    cmd = next((l for l in lines if l.startswith('command=claude ')), None)
    assert cmd, out
    args = tokens(cmd[len('command=claude '):])
    bundle = value(args, '--append-system-prompt-file')
    assert inside(bundle, fujie) and bundle.endswith('.md'), bundle
    settings = value(args, '--settings')
    assert inside(settings, fujie) and settings.endswith('.settings.json'), settings
    assert value(args, '--permission-mode') == 'auto'
    assert value(args, '--model')
    assert value(args, '--effort') in EFFORTS
    name = value(args, '--name')
    assert re.fullmatch(r'lead\d*', name), name
    assert value(args, '--remote-control')
    for bad in ('-p', '--print', '--dangerously-skip-permissions', '--resume'):
        assert bad not in args, 'command 不該有 %s' % bad
