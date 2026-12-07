# 用途：根目錄防護（check 名 root-allowlist；由 pay_guard.py 在同一個行程內呼叫 decide，也可單獨當 PreToolUse hook）
# 用法：python root_guard.py（stdin 收 PreToolUse 的 JSON）；matcher Write|Edit|NotebookEdit|PowerShell|Bash
# 根的第 1 層只收白名單（data/placement 的 pl-02）。擋：
#   1 Write／Edit／NotebookEdit 寫到白名單外的頂層名稱（等於新建頂層項）
#   2 PowerShell／Bash 刪除、搬走、改名根本身或頂層項；建、寫、複製、> 轉向出白名單外的頂層夾或檔（動詞不分大小寫）
#   3 刪、搬的來源含變數（$ % `）看不出目標；含萬用字元 * ? 而會配到根本身或頂層項；~ 展開成家目錄再判
# 不判（放行）：同一指令內 cd 後的相對路徑（以 hook 的 cwd 解析）；直譯器內的檔案操作；建、寫的目標含變數或萬用字元
# 擋法：exit 0＋JSON permissionDecision deny；env CC_ROOT 可覆寫根（測試用）
# 結束碼：恆 0；任何錯誤靜默放行
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

ALLOW = {'readme.md', '.claude', '10_rulebook', '20_shared', '30_workspace', '90_archive', '.git', '.gitignore',
         '.gitattributes', '.pre-commit-config.yaml', '.gitleaks.toml', '.gitleaksignore',
         'license', 'notice.md', 'porting.md', 'docs', 'repo-meta.md'}
DEL = {'remove-item', 'rm', 'rmdir', 'rd', 'del', 'erase', 'ri', 'remove-safeitem', 'unlink'}
RENAME = {'rename-item', 'ren', 'rni'}
MOVE = {'move-item', 'mv', 'move', 'mi'} | RENAME
MAKE = {'new-item', 'ni', 'mkdir', 'md', 'touch', 'tee', 'tee-object'}
WRITE1 = {'set-content', 'add-content', 'ac', 'out-file'}   # only the first positional is the path
COPY = {'copy-item', 'cpi', 'cp', 'copy'}                  # last positional (or -Destination) is the target
CREATE = MAKE | WRITE1 | COPY
DST_FLAGS = {'-destination', '-dest'}
SKIP_FLAGS = {'-newname', '-itemtype', '-type', '-value', '-filter', '-include', '-exclude', '-reason', '-listfile',
              '-encoding', '-inputobject', '-width', '-delimiter', '-stream', '-credential', '-t', '--target-directory'}
NULL_TARGETS = {'nul', 'con', '/dev/null', '$null'}
VAR_CHARS = re.compile(r'[$%`]')
GLOB_CHARS = re.compile(r'[*?]')
HERE_STR = re.compile(r'@\'\r?\n.*?\r?\n\'@|@"\r?\n.*?\r?\n"@', re.S)
REASON = '根目錄只收白名單（%s）；頂層項不得刪、搬、改名：' % '、'.join(sorted(ALLOW))
HINT = '改法：新檔放進白名單內的夾（暫存放 20_shared/20_work/scratch/），頂層項不刪、不搬、不改名。'


def segments(cmd):
    """切語句（引號外的 ; | & 換行 ( ) { }）→ 每句 [字]"""
    out, cur, tok, q, quoted = [], [], '', '', False
    for ch in HERE_STR.sub(' ', cmd) + '\n':
        if q:
            if ch == q:
                q = ''
            else:
                tok += ch
        elif ch in '\'"':
            q, quoted = ch, True
        elif ch in ' \t' or ch in ';|&\r\n(){}':
            if tok or quoted:
                cur.append(tok)
            tok, quoted = '', False
            if ch not in ' \t' and cur:
                out.append(cur)
                cur = []
        else:
            tok += ch
    return out


def redirects(cmd):
    """Targets of > and >> outside quotes (2>&1 and the like give none)."""
    out, q, i, s = [], '', 0, HERE_STR.sub(' ', cmd)
    while i < len(s):
        ch = s[i]
        if q:
            q = '' if ch == q else q
        elif ch in '\'"':
            q = ch
        elif ch == '>':
            i += 1
            while i < len(s) and s[i] in '> \t':
                i += 1
            if i < len(s) and s[i] == '&':
                continue
            tok, tq = '', ''
            while i < len(s):
                c = s[i]
                if tq:
                    if c == tq:
                        tq = ''
                    else:
                        tok += c
                elif c in '\'"':
                    tq = c
                elif c in ' \t;|&\r\n(){}<>':
                    break
                else:
                    tok += c
                i += 1
            if tok and tok.lower() not in NULL_TARGETS:
                out.append(tok)
            continue
        i += 1
    return out


def resolve(tok, cwd):
    if not tok or VAR_CHARS.search(tok) or GLOB_CHARS.search(tok):
        return None
    t = os.path.expanduser(tok) if tok.startswith('~') else tok
    t = re.sub(r'^(\\\\[?.]\\)', '', t)
    m = re.match(r'^/([a-zA-Z])(/.*)?$', t) if os.name == 'nt' else None   # Git Bash /c/AI/x (Windows only)
    if m:
        t = m.group(1) + ':' + (m.group(2) or '/')
    return os.path.normcase(os.path.abspath(os.path.join(cwd, t)))


def rel(path, root):
    """根內回各段；根本身回 []；根外回 None"""
    try:
        r = os.path.relpath(path, os.path.normcase(root))
    except ValueError:
        return None
    if r == os.curdir:
        return []
    if r == os.pardir or r.startswith(os.pardir + os.sep) or os.path.isabs(r):
        return None
    return r.split(os.sep)


def verb_of(tok):
    b = os.path.basename(tok.replace('/', '\\').split('\\')[-1]).lower()
    return re.sub(r'\.(ps1|exe)$', '', b)


def glob_hits_top(tok, cwd, root):
    """True when a wildcard token could match the root itself or a top-level item."""
    t = os.path.expanduser(tok) if tok.startswith('~') else tok
    head, tail = os.path.split(t.replace('/', os.sep).replace('\\', os.sep).rstrip(os.sep))
    if GLOB_CHARS.search(head) or VAR_CHARS.search(head):
        return True
    base = os.path.normcase(os.path.abspath(os.path.join(cwd, head)))
    rx = re.compile('(?i)' + re.escape(tail).replace(r'\*', '.*').replace(r'\?', '.') + r'\Z')
    up = rel(os.path.normcase(os.path.abspath(root)), base)    # root seen from base
    if up == []:
        return any(rx.match(x) for x in os.listdir(root))
    return bool(up) and bool(rx.match(up[0]))


def judge(t, kind, verb, cwd, root):
    """t when this operand breaks the root allowlist, else None."""
    removes = verb in DEL or (verb in MOVE and kind == 'src')
    if VAR_CHARS.search(t):
        return t if removes else None
    if GLOB_CHARS.search(t):
        return t if removes and glob_hits_top(t, cwd, root) else None
    creates = verb in CREATE or (verb in MOVE and kind == 'dst')
    p = resolve(t, cwd)
    parts = rel(p, root) if p else None
    if parts is None or len(parts) > 1:
        if creates and kind == 'dst' and parts and parts[0].lower() not in ALLOW \
                and not os.path.exists(os.path.join(root, parts[0])):
            return t
        return None
    if not parts:                                   # 根本身
        return t if removes else None
    if removes or (kind == 'dst' and parts[0].lower() not in ALLOW):
        return t
    return None


def check_shell(cmd, cwd, root):
    for t in redirects(cmd):
        hit = judge(t, 'dst', 'tee', cwd, root)
        if hit:
            return hit
    for seg in segments(cmd):
        idx = next((i for i, t in enumerate(seg) if verb_of(t) in DEL | MOVE | CREATE), None)
        if idx is None:
            continue
        verb, ops, skip, dst, n, flag_dst = verb_of(seg[idx]), [], False, False, 0, False
        for t in seg[idx + 1:]:
            low = t.lower()
            if skip:
                skip = False
                continue
            if low.startswith('-'):
                skip, dst = low in SKIP_FLAGS, low in DST_FLAGS
                flag_dst = flag_dst or dst
                continue
            if verb in RENAME and n > 0:                  # 改名的第 2 個位置參數是新名，不是路徑
                pass
            elif verb in WRITE1:
                if n == 0 or dst:
                    ops.append((t, 'dst'))
            elif verb in MAKE:
                ops.append((t, 'dst'))
            else:
                ops.append((t, 'dst' if dst or (verb in MOVE and n > 0) else 'src'))
            dst, n = False, n + 1
        if verb in COPY and not flag_dst and len(ops) > 1:
            ops[-1] = (ops[-1][0], 'dst')
        for t, kind in ops:
            hit = judge(t, kind, verb, cwd, root)
            if hit:
                return hit
    return None


def decide(p, root):
    tool = p.get('tool_name') or ''
    ti = p.get('tool_input') or {}
    if tool in ('Write', 'Edit', 'NotebookEdit'):
        f = ti.get('file_path') or ti.get('notebook_path')
        path = resolve(str(f or ''), p.get('cwd') or root)
        parts = rel(path, root) if path else None
        return f if parts and parts[0].lower() not in ALLOW else None
    if tool in ('PowerShell', 'Bash'):
        return check_shell(str(ti.get('command') or ''), p.get('cwd') or root, root)
    return None


def main():
    p = common.read_input()
    root = common.find_root()
    if not p or not root:
        return
    hit = decide(p, root)
    if hit:
        out = {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                      'permissionDecisionReason': REASON + str(hit) + '。' + HINT}}
        sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode('utf-8'))


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
