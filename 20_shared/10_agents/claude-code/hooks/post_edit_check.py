# 用途：寫完即查 hook（PostToolUse，matcher Write|Edit|MultiEdit）。.md 跑 check.py 的 md-frontmatter、path-sep、banned-words；.py 查語法
# 用法：由角色設定檔的 hooks.PostToolUse 呼叫（本包尚未掛載）；stdin 收 JSON；有問題時 stderr 印清單、exit 2 回饋給 AI
# 結束碼：0 沒問題、不適用或任何內部錯誤（靜默）｜2 有問題（PostToolUse 的 exit 2：工具已執行，stderr 給 AI 看）
# 規格：https://code.claude.com/docs/en/hooks.md（2026-12-06 查；PostToolUse 輸入含 tool_name、tool_input.file_path；exit 2 把 stderr 給 Claude）
# 只查根內的檔；check.py 不在（只裝本包未疊 fujie）就略過 .md；子行程逾時 CHECK_TIMEOUT 秒即略過
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TOOLS = ('Write', 'Edit', 'MultiEdit')
MD_CHECKS = 'md-frontmatter,path-sep,banned-words'
CHECK_PY = '20_shared/30_tools/cli/check/check.py'
CHECK_TIMEOUT = 20
MAX_LINES = 20


def rel_in_root(root, file_path):
    """Posix path relative to root, or None when outside root."""
    try:
        return Path(file_path).resolve().relative_to(Path(root).resolve()).as_posix()
    except (ValueError, OSError):
        return None


def py_issues(path):
    try:
        with open(path, 'rb') as f:
            src = f.read()
        compile(src, str(path), 'exec')
    except SyntaxError as e:
        return ['FAIL py 語法：第 %s 行 %s' % (e.lineno, e.msg)]
    except (OSError, ValueError):
        return []
    return []


def md_issues(root, rel):
    tool = Path(root) / CHECK_PY
    if not tool.is_file():
        return []
    try:
        r = subprocess.run([sys.executable, '-B', str(tool), '--only', MD_CHECKS, '--json', rel],
                           cwd=str(root), capture_output=True, timeout=CHECK_TIMEOUT)
        data = json.loads(r.stdout.decode('utf-8'))
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    out = []
    for res in data.get('results', []):
        if res.get('status') in ('WARN', 'FAIL'):
            out.append('%s %s：%s' % (res.get('status'), res.get('name'), res.get('summary')))
            out.extend('  ' + str(d) for d in res.get('details', []))
    return out


def main():
    p = common.read_input()
    if not p or p.get('hook_event_name') != 'PostToolUse' or p.get('tool_name') not in TOOLS:
        return 0
    fp = (p.get('tool_input') or {}).get('file_path')
    if not isinstance(fp, str) or not fp:
        return 0
    root = common.find_root(p.get('cwd') or None)
    rel = rel_in_root(root, fp) if root else None
    if not rel or not os.path.isfile(fp):
        return 0
    if rel.endswith('.py'):
        issues = py_issues(fp)
    elif rel.endswith('.md'):
        issues = md_issues(root, rel)
    else:
        return 0
    if not issues:
        return 0
    if len(issues) > MAX_LINES:
        issues = issues[:MAX_LINES] + ['… 另 %d 行' % (len(issues) - MAX_LINES)]
    msg = '[post_edit_check] %s 寫完即查有問題，一次改完（ex-15）：\n%s\n' % (rel, '\n'.join(issues))
    sys.stderr.buffer.write(msg.encode('utf-8'))
    sys.stderr.buffer.flush()
    return 2


def run():
    try:
        return main()
    except Exception:
        return 0


if __name__ == '__main__':
    sys.exit(run())
