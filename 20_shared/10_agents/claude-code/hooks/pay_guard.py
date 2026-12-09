# 用途：付費與紅線守門（PreToolUse hook，guard 名 paid-guard；同時執行 denylist.json 其餘 guard、專案例外 exceptions.json、根目錄白名單、回報收件者檢查 report_route）。命中就擋下那一件並記進 blocked.log
# 用法：由角色設定檔的 hooks.PreToolUse 呼叫；stdin 收 JSON。擋下時 stdout 印 permissionDecision: deny 與理由；回報送錯 lead 名時印 allow 與 updatedInput（改送現任 lead）；其餘放行不輸出
# 結束碼：恆 0；內部錯誤時 push、paid-guard、identity-read 3 類擋下（a4-F10），其餘放行（第 1 層 permissions.deny 仍在）；都記 1 行進 blocked.log（source hook-error）
import importlib.util
import os
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

DEFAULT_REASON = '已擋下。記進卡的 Open，改做下一項。'
GRANT_WORDS = ('規章', '設定', 'hook', 'L4', 'rulebook', 'setting')
GRANT_LABELS = ('授權', 'user grant')   # zh/en
GRANT_HOURS = 24
# these path guards let lead through only on a Decisions line naming the file, never on
# the batch grant. Line: 'YYYY-MM-DD HH:mm 使用者同意：改 <repo path>', valid GRANT_HOURS unless it gives 至 <end>.
NAMED_GRANT_IDS = ('project-exceptions-edit',)
NAMED_GRANT_LABELS = ('使用者同意', '使用者授權', 'user approved', 'user grant')
HINT_MARK = '改法：'
# Fallback fix line per denylist id, used only when the matched guard has no `hint` of its own.
# The denylist lives in the core pack; move these into its guards' `hint` when that file is next edited.
ID_HINTS = {
    'identity-read': '不讀機密本體；要用金鑰只寫路徑，看同名 *.label.md 取用途。',
    'unc-path': '改用本機磁碟路徑；要用的檔先由使用者複製進 repo。',
    'no-direct-delete': '改用 `python 20_shared/30_tools/cli/safe-delete/safe_delete.py <路徑> --reason <一句> --apply` 搬進垃圾夾。',
    'push': '只做本地 commit；要推送記進 Open，由 lead 問使用者當次同意。',
    'push-git': '只做本地 commit；要推送記進 Open，由 lead 問使用者當次同意。',
    'push-git-c': '只做本地 commit；要推送記進 Open，由 lead 問使用者當次同意。',
    'upload-send': '不送外部；要送記進 Open，由 lead 問使用者當次同意。',
    'schedule-deny': '不建排程；要建記進 Open，由 lead 問使用者當次同意。',
    'paid-guard': '改用免費做法；要付費記進 Open，由 lead 問使用者當次同意。',
    'no-print-mode': '不用 claude -p；要開 session 由 lead 用 launch.py。',
    'fast-mode': '不開 fast mode，用一般模式。',
    'no-skip-hooks': '拿掉 --no-verify 等跳過參數，修好提交前檢查的 FAIL 再提交。',
    'autoload-files': '內容併進規章或角色檔，夾內不放自動載入檔。',
    'raw-readonly': '原始資料不改；複製到 20_shared/20_work/scratch/ 再處理。',
    'outside-root-write': '改寫進 repo 內；暫存放 20_shared/20_work/scratch/。',
    'protected-shell-write': '改用 Edit、Write 工具，或該工具自己的 --apply。',
    'subagent': '本角色不開子代理；自己做，或記進 Open 請 lead 派工。',
    'commit': '本角色不 commit；改動留在工作區，回報 lead。',
    'reviewer-write': '只寫審查結果檔 20_shared/20_work/cards/reviews/<卡號>.md。',
    'no-prompt-tools': '不用選項框、plan mode；問題寫進卡的 Open。',
    'notify-schedule-tools': '不用通知與排程工具；回覆裡留 1 行即可。',
    'unused-tools': '改用本角色可用的工具，或派 worker 做。',
}
DEFAULT_HINT = '換合規做法（au-07），不改名、不換參數重試同一動作。'
NAMED_GRANT_HINT = 'lead 卡 Decisions 記 1 行「YYYY-MM-DD HH:mm 使用者同意：改 <檔的完整相對路徑>」，%d 小時內有效。' % GRANT_HOURS
# Project exceptions (au-05): in-force check lives in the denylist tool; the hook only matches command and folder.
HOOK_ROOT = Path(__file__).resolve().parents[4]
DENYLIST_PY = '20_shared/30_tools/cli/denylist/denylist.py'
EXCEPTION_GATE = {'id': 'project-exception', 'name': '專案例外指令不在例外條件內（hold、hash、角色、指令、工作夾）'}
# protected-shell-write: the write roots come from these Edit guards, so the list lives in denylist.json only.
SHELL_WRITE_ID = 'protected-shell-write'
SHELL_WRITE_SOURCES = ('rulebook-edit', 'project-exceptions-edit')
# a4-F10 (maintainer 2026-12-02): on an internal error these red-line guards still block. Their denylist regexes run
# on the raw field (no ShellView masking); when that fails too, FALLBACK_RES run on FALLBACK_FIELDS.
FAIL_CLOSED_IDS = ('push', 'push-git', 'push-git-c', 'paid-guard', 'identity-read')
FALLBACK_FIELDS = ('command', 'file_path', 'notebook_path', 'path', 'url')
FALLBACK_RES = (
    ('push', r'(?i)\bgit\b(?![^\n;|&]*\bstash\b)[^\n;|&]*\spush\b|\bgh\s+(?:pr|release|repo|gist)\s+create\b'),
    ('paid-guard', r'(?i)api\.(?:openai|deepseek|anthropic)\.com|api\.x\.ai\b|(?:checkout|buy)\.stripe\.com|api-credit'),
    ('identity-read', r'(?i)40_identity|\.credentials\.json|\.claude\.json'),
)


def in_scope(scope, target):
    scope = scope or []
    if 'all' in scope or 'roles' in scope:
        return True
    return target in scope


def guards(data, role_name):
    out = []
    for item in data.get('items', []):
        if not in_scope(item.get('scope'), role_name):
            continue
        for g in item.get('guard', []):
            if 'roles' in g and role_name not in g['roles']:
                continue
            out.append((item, g))
    return out


def norm(path):
    return os.path.normcase(os.path.abspath(str(path)))


def rel_posix(path, root):
    """Root-relative posix path in lower case, or None when the path is outside the root."""
    try:
        r = os.path.relpath(norm(path), norm(root))
    except ValueError:
        return None
    if r == os.pardir or r.startswith(os.pardir + os.sep) or os.path.isabs(r):
        return None
    return '' if r == os.curdir else r.replace(os.sep, '/').lower()


def target_path(payload, root):
    ti = payload.get('tool_input') or {}
    f = ti.get('file_path') or ti.get('notebook_path') or ''
    if not f:
        return None
    p = Path(f)
    return p if p.is_absolute() else Path(payload.get('cwd') or root) / p


def temp_roots(payload):
    out = [tempfile.gettempdir()]
    if payload.get('scratchpad_dir'):
        out.append(payload['scratchpad_dir'])
    return [norm(x) for x in out]


def under(path, roots):
    n = norm(path)
    return any(n == r or n.startswith(r.rstrip('\\/') + os.sep) for r in roots)


def has_grant(pp, ref=None):
    """Batch authorization from the user, recorded in the lead card's Decisions:
    'YYYY-MM-DD HH:mm 使用者授權：改規章、改設定（至 YYYY-MM-DD HH:mm）'. Without an end time it lasts 24 hours."""
    ref = ref or common.now()
    cand = common.resolve_card(pp, os.environ.get('AI_CARD')) or common.lead_card(pp)
    card = common.read_card(cand) if cand else None
    if not card:
        return False
    for ln in (card['sections'].get('decisions') or '').splitlines():
        if not any(g in ln.lower() for g in GRANT_LABELS) or not any(w.lower() in ln.lower() for w in GRANT_WORDS):
            continue
        m = re.match(r'^\s*(?:[-*]\s*)?(\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})', ln)
        start = common.parse_iso(m.group(1)) if m else None
        if not start or start > ref:
            continue
        e = re.search(r'(?:至|到|until[:：]?)\s*`?(\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})', ln)
        end = common.parse_iso(e.group(1)) if e else start + timedelta(hours=GRANT_HOURS)
        if end and ref <= end:
            return True
    return False


def named_grant(pp, rel, ref=None):
    """The user named this one file: a lead-card Decisions line with a consent label and the file's repo path."""
    ref = ref or common.now()
    cand = common.lead_card(pp)
    card = common.read_card(cand) if cand else None
    if not card or not rel:
        return False
    for ln in (card['sections'].get('decisions') or '').splitlines():
        low = ln.lower().replace('\\', '/')
        if not any(g in low for g in NAMED_GRANT_LABELS) or rel.lower() not in low:
            continue
        m = re.match(r'^\s*(?:[-*]\s*)?(\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})', ln)
        start = common.parse_iso(m.group(1)) if m else None
        if not start or start > ref:
            continue
        e = re.search(r'(?:至|到|until[:：]?)\s*`?(\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})', ln)
        end = common.parse_iso(e.group(1)) if e else start + timedelta(hours=GRANT_HOURS)
        if end and ref <= end:
            return True
    return False


def outside_except(g):
    """Absolute folders the outside-root guard lets through; '~' and %VARS% expand so no user name sits in the list."""
    return [norm(os.path.expanduser(os.path.expandvars(x))) for x in g.get('except', []) if x]


def script_task(cmd, scripts):
    """Scheduled-task name when the command runs one of the listed register scripts, else None."""
    if not isinstance(cmd, str) or not cmd:
        return None
    for name, task in (scripts or {}).items():
        pat = r'(?i)(?:^|[;&|]\s*|-File\s+|\bcmd(?:\.exe)?\s+/c\s+|\bstart(?:-process)?\s+)["\']?[^\s"\';|&]*' + re.escape(name) + r'\b'
        if re.search(pat, cmd):
            return task
    return None


def registered_tasks(pp, sid):
    v = common.get_setting(pp, sid, [])
    vals = v.values() if isinstance(v, dict) else [v]
    out = set()
    for x in vals:
        out.update([x] if isinstance(x, str) else [y for y in (x or []) if isinstance(y, str)])
    return out


def schedule_consent(pp, task, g, role_name, ref=None):
    """Consent for one registration: the task is registered and the lead card's Decisions hold an unused line
    'YYYY-MM-DD HH:mm 使用者同意：註冊排程 <name>' naming only that task, within GRANT_HOURS. Using it spends it."""
    if role_name not in g.get('consent_roles', ['lead']):
        return False
    if task not in registered_tasks(pp, g.get('registry', 'common.schedule.registered')):
        return False
    ref = ref or common.now()
    cand = common.lead_card(pp)
    card = common.read_card(cand) if cand else None
    if not card:
        return False
    ledger = os.path.join(common.state_dir(), 'schedule_consent.json')
    used = (common.read_json(ledger, {}) or {}).get('used', [])
    for ln in (card['sections'].get('decisions') or '').splitlines():
        m = re.match(r'^\s*(?:[-*]\s*)?(\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})\s.*?(?:使用者同意[:：]\s*註冊排程|User approved:\s*register schedule)\s*([^。；;（(\n]+)', ln)
        if not m or m.group(2).strip().strip('`').strip() != task:
            continue
        start = common.parse_iso(m.group(1))
        if not start or start > ref or ref > start + timedelta(hours=GRANT_HOURS):
            continue
        key = '%s|%s' % (m.group(1), task)
        if key in used:
            continue

        def fn(d):
            d.setdefault('used', []).append(key)
        common.update_json(ledger, fn)
        return True
    return False


def scope_paths(pp):
    """Write roots from the card's Scope lines that start with 可寫 / 可動 / write: (backticked paths). Empty = not enforced."""
    cand = common.resolve_card(pp, os.environ.get('AI_CARD'))
    card = common.read_card(cand) if cand else None
    out = []
    root = str(pp.root).replace('\\', '/').rstrip('/').lower()
    for ln in ((card or {}).get('sections', {}).get('scope') or '').splitlines():
        if not re.match(r'^\s*(?:[-*]\s*)?(?:可寫|可動|writable|write)\s*[:：]', ln, re.I):
            continue
        for tok in re.findall(r'`([^`]+)`', ln):
            tok = tok.strip().replace('\\', '/').lower()
            if not tok or re.search(r'[<>*?]', tok):
                continue
            if tok == root or tok.startswith(root + '/'):    # absolute path inside the root (any OS)
                tok = tok[len(root):]
            elif re.match(r'^[a-z]:/', tok):                  # legacy: other drive path, assume root is 1 level down
                tok = re.sub(r'^[a-z]:/[^/]+/', '', tok)
            elif tok.startswith('/'):                         # POSIX absolute path outside the root: never matches
                continue
            tok = tok.strip('/')
            if tok:
                out.append(tok)
    return out


def starts(rel, prefixes):
    return any(rel == p.rstrip('/').lower() or rel.startswith(p.rstrip('/').lower() + '/') for p in prefixes)


def command_excepted(g, val, role_name):
    """True when a regex guard lists an exception for this role and the whole command matches it exactly."""
    for e in g.get('except_commands', []):
        if role_name in e.get('roles', []) and re.fullmatch(e['regex'], val.strip()):
            return True
    return False


# ---- Shell command tokens ----
# Regex guards on Bash/PowerShell commands run on a view of the command where words in text positions
# (free text of card.py/handoff.py, git -m, grep/Select-String patterns, PowerShell -match/-like right sides)
# become "". Commands that can run a string as code, or that lex() cannot split, keep the raw text.
SHELL_TOOLS = ('Bash', 'PowerShell')
TEXT_FLAGS = {
    'card.py': {'--now', '--next', '--waiting', '--open', '--running', '--notes', '--log', '--decision', '--result',
                '--body', '--commit', '--reason', '--reply', '--summary', '--text', '--title', '--verdict', '--goal',
                '--scope', '--brief', '--done'},
    'handoff.py': {'--now', '--next', '--waiting', '--open', '--running', '--notes', '--note', '--log', '--reason',
                   '--reply', '--summary', '--text', '--title', '--body'},
    'git': {'-m', '--message'},
}
GREP_CMDS = {'grep', 'egrep', 'fgrep', 'rg', 'findstr'}
# Short flags that take a value differ: grep -r/-E take none, rg -r/-E do. A value flag missing here only
# masks the wrong word and leaves the pattern visible (stricter); a wrong entry could hide a path.
GREP_VALUE_FLAGS = {'-A', '-B', '-C', '-m', '-d', '-D'}
RG_VALUE_FLAGS = {'-A', '-B', '-C', '-m', '-g', '-t', '-T', '-E', '-j', '-M', '-r'}
LONG_VALUE_FLAGS = {'--glob', '--iglob', '--type', '--type-not', '--type-add', '--encoding', '--max-count',
                    '--context', '--after-context', '--before-context', '--replace', '--max-depth', '--pre',
                    '--pre-glob', '--sort', '--sortr', '--threads', '--max-filesize', '--colors', '--path-separator',
                    '--include', '--exclude', '--exclude-dir', '--exclude-from', '--label'}
# Long flags known to take no value; any other long flag without = stops the positional pattern guess.
LONG_SWITCHES = {'--color', '--colour', '--line-number', '--ignore-case', '--files-with-matches', '--count',
                 '--recursive', '--fixed-strings', '--extended-regexp', '--word-regexp', '--invert-match',
                 '--only-matching', '--no-filename', '--with-filename', '--hidden', '--no-ignore', '--smart-case',
                 '--multiline', '--pcre2', '--no-heading', '--heading', '--null', '--quiet', '--files',
                 '--type-list', '--text', '--follow', '--vimgrep', '--json', '--stats', '--perl-regexp',
                 '--basic-regexp', '--no-messages', '--line-buffered', '--case-sensitive', '--no-line-number'}
GREP_PATTERN_FLAGS = {'-e', '--regexp', '-f', '--file'}
SLS_CMDS = {'select-string', 'sls'}
SLS_SWITCHES = {'-notmatch', '-simplematch', '-casesensitive', '-allmatches', '-list', '-quiet', '-raw',
                '-noemphasis'}
SLS_VALUE_PARAMS = {'-pattern', '-path', '-literalpath', '-inputobject', '-include', '-exclude', '-encoding',
                    '-context', '-culture'}
GIT_VALUE_OPTS = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--super-prefix', '--config-env'}
GIT_MESSAGE_SUBS = {'commit', 'tag', 'merge', 'stash', 'notes'}   # -m is the message only here (log/show: diff)
PS_WHERE = {'where-object', 'where', '?'}
# Only the negative operators: what they name is left out, so hiding it never lets a later command reach it.
# A positive -match/-like picks paths that a later Get-Content may read; it stays visible.
PS_MATCH_OPS = {'-notmatch', '-inotmatch', '-cnotmatch', '-notlike', '-inotlike', '-cnotlike'}
# card.py/handoff.py text flags count only for these scripts, called by bare name or by their repo path.
TEXT_SCRIPTS = re.compile(r'(?i)^(?:(?:\.[\\/])?|(?:.*[\\/])?20_shared[\\/]30_tools[\\/]cli[\\/](?:card|handoff)[\\/])'
                          r'(?:card|handoff)\.py$')
# Any of these as a word means a string may run as code: the whole command stays raw.
EXEC_WORDS = {'bash', 'sh', 'zsh', 'dash', 'ksh', 'fish', 'pwsh', 'powershell', 'cmd', 'iex', 'invoke-expression',
              'eval', 'exec', 'source', 'start', 'start-process', 'saps', 'invoke-command', 'icm', 'start-job',
              'sajb', 'start-threadjob', 'xargs', 'ssh', 'wsl', 'su', 'sudo', 'runas', 'watch', 'schtasks',
              'new-scheduledtaskaction', 'add-type', 'parallel'}
INTERPRETERS = re.compile(r'^(?:python[0-9.]*|pythonw|py|node|deno|bun|perl|ruby|php|lua|rscript)$')
LEAD_WORDS = ('!', '{', 'time', 'if', 'elif', 'while', 'until', 'then', 'do', 'else')
PS_DQ, PS_SQ = '"\u201c\u201d\u201e', "'\u2018\u2019\u201a\u201b"
IDENTITY_META = ('.gitignore',)   # readable in 40_identity besides what the Read guard allows (a4-F14)
SESSION_TARGETS = ('launch.py', 'session_stop.py', 'claude')


class Word:
    __slots__ = ('start', 'end', 'value', 'quoted', 'bare', 'redir')

    def __init__(self, start, bare):
        self.start, self.end, self.value = start, start, ''
        self.quoted, self.bare, self.redir = False, bare, False


def lex(cmd, tool):
    """Segments (lists of Word) split at ; & | ( ) newline (PowerShell also { }), or None when the command
    cannot be split safely: unclosed quote or heredoc, $( ), Bash backticks, <( ), PowerShell --% or @splat."""
    ps = tool == 'PowerShell'
    seps = ';&|(){}' if ps else ';&|()'
    sq = PS_SQ if ps else "'"
    dq = PS_DQ if ps else '"'
    segs, seg = [], []
    st = {'w': None, 'redir': False}
    heredocs = []
    i, n = 0, len(cmd)

    def close(end):
        w = st['w']
        if w is not None:
            w.end, w.redir = end, st['redir']
            st['redir'], st['w'] = False, None
            seg.append(w)

    def cut(end):
        close(end)
        if seg:
            segs.append(list(seg))
            del seg[:]

    while i < n:
        c = cmd[i]
        if cmd.startswith('$(', i) or (not ps and (c == '`' or cmd.startswith('<(', i) or cmd.startswith('>(', i))):
            return None
        if c in ' \t\r':
            close(i)
            i += 1
            continue
        if c == '\n':
            cut(i)
            i += 1
            for delim, strip in heredocs:
                while True:
                    if i >= n:
                        return None
                    j = cmd.find('\n', i)
                    line = cmd[i:] if j < 0 else cmd[i:j]
                    i = n if j < 0 else j + 1
                    if (line.lstrip('\t') if strip else line).rstrip('\r') == delim:
                        break
            heredocs = []
            continue
        if st['w'] is None and (c == '#' or (ps and cmd.startswith('<#', i))):
            if c == '#':
                j = cmd.find('\n', i)
                i = n if j < 0 else j
            else:
                j = cmd.find('#>', i + 2)
                if j < 0:
                    return None
                i = j + 2
            continue
        if c in seps:
            cut(i)
            i += 1
            continue
        if c in '<>':
            close(i)
            if not ps and cmd.startswith('<<', i) and not cmd.startswith('<<<', i):
                strip = cmd.startswith('<<-', i)
                i += 3 if strip else 2
                m = re.match(r'[ \t]*(?:\'([^\'\n]*)\'|"([^"\n]*)"|\\?([^\s;&|<>()]+))', cmd[i:])
                if not m:
                    return None
                heredocs.append((next(x for x in m.groups() if x is not None), strip))
                i += m.end()
                continue
            while i < n and cmd[i] in '<>&':
                i += 1
            st['redir'] = True
            continue
        if st['w'] is None:
            st['w'] = Word(i, c not in sq + dq and not (not ps and cmd[i:i + 2] in ("$'", '$"')))
        w = st['w']
        if ps and c == '@' and i == w.start and cmd[i + 1:i + 2] in ("'", '"') and cmd[i + 2:i + 3] in ('\n', '\r'):
            q = cmd[i + 1]
            j = cmd.find('\n' + q + '@', i + 2)
            if j < 0 or (q == '"' and '$(' in cmd[i:j]):
                return None
            w.value += cmd[i + 2:j].lstrip('\r\n')
            w.quoted, w.bare = True, False
            i = j + 3
            continue
        if ps and c == '@' and i == w.start and re.match(r'@\w', cmd[i:i + 2]):
            return None
        if c in sq or (not ps and cmd.startswith("$'", i)):
            ansi = c == '$'
            i += 2 if ansi else 1
            while True:
                if i >= n:
                    return None
                ch = cmd[i]
                if ansi and ch == '\\' and i + 1 < n:
                    w.value += cmd[i + 1]
                    i += 2
                    continue
                if ch in sq:
                    if ps and i + 1 < n and cmd[i + 1] in sq:
                        w.value += "'"
                        i += 2
                        continue
                    i += 1
                    break
                w.value += ch
                i += 1
            w.quoted = True
            continue
        if c in dq or (not ps and cmd.startswith('$"', i)):
            i += 2 if c == '$' else 1
            while True:
                if i >= n:
                    return None
                ch = cmd[i]
                if cmd.startswith('$(', i) or (not ps and ch == '`'):
                    return None
                if ps and ch == '`' and i + 1 < n:
                    w.value += cmd[i + 1]
                    i += 2
                    continue
                if not ps and ch == '\\' and i + 1 < n and cmd[i + 1] in '"\\$`\n':
                    w.value += cmd[i + 1]
                    i += 2
                    continue
                if ch in dq:
                    if ps and i + 1 < n and cmd[i + 1] in dq:
                        w.value += '"'
                        i += 2
                        continue
                    i += 1
                    break
                w.value += ch
                i += 1
            w.quoted = True
            continue
        if c == ('`' if ps else '\\'):
            if i + 1 < n and cmd[i + 1] != '\n':
                w.value += cmd[i + 1]
            i += 2
            continue
        w.value += c
        i += 1
    if heredocs:
        return None
    cut(n)
    if ps and any(x.bare and x.value == '--%' for s in segs for x in s):
        return None
    return segs


def base_name(value):
    return re.split(r'[\\/]', value)[-1].lower()


def strip_exe(name):
    return re.sub(r'\.(?:exe|cmd|bat)$', '', name)


def interp_runs_code(args):
    """True when an interpreter's args give code inline or on stdin (-c, -e, -, or no script)."""
    k = 0
    while k < len(args):
        x = args[k]
        v = x.value
        if x.redir:
            k += 1
            continue
        if v == '-' or v in ('--eval', '--command', '--print', '-p') or re.match(r'^-[A-Za-z]*[ce]$', v):
            return True
        if v == '-m':
            return False
        if v.startswith('-'):
            k += 2 if v in ('-X', '-W', '-Q', '-r', '--require', '--import') else 1
            continue
        return False
    return True


def runs_strings(segs):
    for seg in segs:
        for k, x in enumerate(seg):
            if x.redir:
                continue
            low = x.value.lower()
            name = strip_exe(base_name(x.value))
            if name in EXEC_WORDS or 'scriptblock' in low or ']::start' in low or '.invoke' in low:
                return True
            if INTERPRETERS.match(name) and interp_runs_code(seg[k + 1:]):
                return True
    return False


def command_of(seg):
    """(command name, args): skips VAR=x prefixes and shell keywords; for an interpreter the name is the script's."""
    k = 0
    while k < len(seg) and seg[k].bare and (re.match(r'^[A-Za-z_]\w*=', seg[k].value) or seg[k].value in LEAD_WORDS):
        k += 1
    if k >= len(seg):
        return '', []
    name, rest = strip_exe(base_name(seg[k].value)), seg[k + 1:]
    if INTERPRETERS.match(name):
        j = 0
        while j < len(rest) and rest[j].value.startswith('-'):
            j += 2 if rest[j].value in ('-X', '-W') else 1
        return (base_name(rest[j].value), rest[j + 1:]) if j < len(rest) else (name, [])
    return name, rest


def sls_param(flag):
    """Full Select-String parameter name for a flag or a unique prefix of one, else None."""
    if flag in SLS_SWITCHES or flag in SLS_VALUE_PARAMS:
        return flag
    hits = [p for p in SLS_SWITCHES | SLS_VALUE_PARAMS if p.startswith(flag)]
    return hits[0] if len(hits) == 1 else None


def grep_words(name, args):
    """Pattern words of grep, rg, findstr, Select-String: -e/-Pattern values, else the first positional when it
    is quoted. A flag it does not know stops the positional guess, so a path is never taken for the pattern."""
    out, given, first, k, end = [], False, None, 0, False
    while k < len(args):
        x = args[k]
        v = x.value
        nxt = args[k + 1] if k + 1 < len(args) and not args[k + 1].redir else None
        if x.redir:
            k += 1
            continue
        if not end and x.bare and v == '--':
            end = True   # end of options: every later word is positional, even one starting with -
            k += 1
            continue
        if not end and x.bare and v.startswith('-') and len(v) > 1:
            if name == 'findstr':
                given = True
                k += 1
                continue
            if name in SLS_CMDS:
                low = v.lower()
                param = sls_param(low.split(':')[0])
                if param is None:
                    given = True
                    k += 1
                    continue
                if param == '-pattern':
                    given = True
                    if ':' in low:
                        out.append(x)
                    elif nxt:
                        out.append(nxt)
                    k += 1 if ':' in low else 2
                    continue
                k += 1 if (param in SLS_SWITCHES or ':' in low) else 2
                continue
            if v.startswith('--'):
                flag, joined = v.split('=')[0], '=' in v
                if flag in GREP_PATTERN_FLAGS:
                    given = True
                    if flag == '--regexp' and (joined or nxt):
                        out.append(x if joined else nxt)
                    k += 1 if joined else 2
                    continue
                if (not joined and flag not in LONG_VALUE_FLAGS and flag not in LONG_SWITCHES) \
                        or flag in ('--files', '--type-list'):
                    given = True
                k += 2 if (flag in LONG_VALUE_FLAGS and not joined) else 1
                continue
            # Short flags may be clustered (-rnf FILE, -rne PAT, -A3): the first value flag takes the rest of
            # the word, else the next word. -e gives the pattern; -f a pattern file, which stays visible.
            short = RG_VALUE_FLAGS if name == 'rg' else GREP_VALUE_FLAGS
            k += 1
            for i, ch in enumerate(v[1:]):
                if ch in 'ef' or '-' + ch in short:
                    rest = v[i + 2:]
                    if ch in 'ef':
                        given = True
                    if ch == 'e':
                        if rest:
                            out.append(x)
                        elif nxt:
                            out.append(nxt)
                    if not rest and nxt:
                        k += 1
                    break
            continue
        if name == 'findstr' and not end and x.bare and v.startswith('/'):
            k += 1
            continue
        if first is None:
            first = x
        k += 1
    if not given and first is not None and first.quoted:
        out.append(first)
    return out


def git_sub(args):
    """(subcommand, its args) of git after global options."""
    k = 0
    while k < len(args) and args[k].value.startswith('-'):
        k += 2 if args[k].value in GIT_VALUE_OPTS else 1
    return (args[k].value.lower(), args[k + 1:]) if k < len(args) else ('', [])


def text_words(segs, ps):
    """Words in text positions: their content is never a command name, flag or path."""
    out = []
    # review L####: -not / ! turns a negative operator positive (it then picks paths), so any negation in the
    # command keeps every -notmatch / -notlike right side visible.
    negated = ps and any(x.bare and not x.redir and (x.value.lower() == '-not' or x.value.startswith('!'))
                         for s in segs for x in s)
    for seg in segs:
        name, args = command_of(seg)
        flags = TEXT_FLAGS.get(name, set())
        if name in ('card.py', 'handoff.py') and not any(TEXT_SCRIPTS.match(x.value) for x in seg):
            flags = set()
        if name == 'git':
            sub, args = git_sub(args)
            flags = flags if sub in GIT_MESSAGE_SUBS else set()
        for k, x in enumerate(args):
            if not x.bare or x.redir:
                continue
            v = x.value
            if v == '--':
                break
            if v in flags and k + 1 < len(args) and not args[k + 1].redir:
                out.append(args[k + 1])
            elif v.startswith('--') and '=' in v and v.split('=')[0] in flags:
                out.append(x)
        if name in GREP_CMDS or name in SLS_CMDS:
            out += grep_words(name, args)
        if not ps or negated:
            continue
        # PowerShell operator: left side a $ expression or Where-Object's property, right side a quoted literal.
        for k, x in enumerate(seg):
            if x.bare and x.value.lower() in PS_MATCH_OPS and 0 < k < len(seg) - 1 and seg[k + 1].quoted \
                    and (seg[k - 1].value.startswith('$') or (k == 2 and name in PS_WHERE)):
                out.append(seg[k + 1])
    return out


def identity_ok(value):
    """True for a path to one IDENTITY_META file in 40_identity; shell reads of labels stay blocked."""
    if re.search(r'[*?\[]', value) or re.search(r'(?:^|[\\/])\.\.(?:[\\/]|$)', value) \
            or not re.search(r'(?i)(?:^|[\\/])40_identity[\\/][^\\/]+$', value):
        return False
    return base_name(value) in IDENTITY_META


def session_safe(seg):
    """launch.py --dry-run (no --inner) or --help/-h of launch.py, session_stop.py, claude: prints only."""
    name, args = command_of(seg)
    if strip_exe(name) not in SESSION_TARGETS:
        return False
    bare = [x.value for x in args if x.bare and not x.redir]
    if any(v.startswith('--i') for v in (x.value for x in args)):
        return False
    return any(v in ('--help', '-h') for v in bare) or (name == 'launch.py' and '--dry-run' in bare)


QUOTED_TEXT_IDS = ('push', 'session-open')   # quoted argument text never starts a command segment
# Fail-closed allowlist: only these never run an argument as a command line. Any other command (git aliases,
# flock -c, runuser -c, npm exec -c, nodemon --exec, ...) keeps its quoted words visible.
QUOTED_SAFE = {'echo', 'printf', 'write-output', 'write-host', 'grep', 'egrep', 'fgrep', 'rg', 'findstr',
               'select-string', 'sls'}
# A script file run by an interpreter (python tool.py --log "...") reads its arguments as data to this guard,
# same as any command the script runs itself; inline code (-c, -e, stdin) is already kept raw by runs_strings.
SCRIPT_FILE = re.compile(r'(?i)\.(?:py|pyw|js|mjs|cjs|ts|pl|rb|php|lua|r)$')


def quoted_text(segs):
    """Spans of quoted words holding a space or a separator, in segments whose command is known not to run
    them: text such as --msg "... git push"."""
    out = []
    for seg in segs:
        k = 0
        while k < len(seg) and seg[k].bare and (re.match(r'^[A-Za-z_]\w*=', seg[k].value) or seg[k].value in LEAD_WORDS):
            k += 1
        if k >= len(seg):
            continue
        name, args = command_of(seg)
        first = strip_exe(base_name(seg[k].value)).lower()
        if not (first in QUOTED_SAFE or (INTERPRETERS.match(first) and SCRIPT_FILE.search(name))):
            continue
        out += [(x.start, x.end) for x in args if x.quoted and re.search(r'[\s;&|]', x.value)]
    return out


def mask(cmd, spans):
    out, pos = [], 0
    for a, b in sorted(set(spans)):
        a = max(a, pos)
        if a >= b:
            continue
        out.append(cmd[pos:a])
        out.append('""')
        pos = b
    out.append(cmd[pos:])
    return ''.join(out)


class ShellView:
    """Views of one Bash/PowerShell command for the regex guards, built once per check()."""

    def __init__(self, cmd, tool):
        self.cmd = cmd
        segs = lex(cmd, tool)
        self.segs = None if segs is None or runs_strings(segs) else segs
        self.base = text_words(self.segs, tool == 'PowerShell') if self.segs else []
        self.views = {}

    def view(self, gid):
        if self.segs is None:
            return self.cmd
        if gid not in self.views:
            spans = [(x.start, x.end) for x in self.base]
            words = [x for s in self.segs for x in s]
            if gid == 'unc-path':
                spans += [(x.start, x.end) for x in words if x.quoted and '|' in x.value]
            elif gid == 'identity-read':
                spans += [(x.start, x.end) for x in words if identity_ok(x.value)]
            elif gid == 'session-open':
                spans += [(s[0].start, s[-1].end) for s in self.segs if session_safe(s)]
            if gid in QUOTED_TEXT_IDS:
                spans += quoted_text(self.segs)
            self.views[gid] = mask(self.cmd, spans)
        return self.views[gid]


# ---- Project exceptions ----
EXCEPTION_LIFTS = ('push',)   # guards an in-force exception may lift; every other guard still applies
CD_RE = re.compile(r'^\s*(?:cd|set-location|sl|pushd)\s+("[^"\n]*"|\'[^\'\n]*\'|[^\s;&|"\']+)\s*&&\s*(.+)$', re.I | re.S)
_DENYLIST = []


def denylist_tool():
    """The denylist tool module (in-force check of project_exceptions), loaded once from this file's repo."""
    if not _DENYLIST:
        spec = importlib.util.spec_from_file_location('denylist_tool', str(HOOK_ROOT / DENYLIST_PY))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _DENYLIST.append(mod)
    return _DENYLIST[0]


def allow_globs(item, tool):
    """Command globs of the item's permissions_allow rules for this tool."""
    out = []
    for rule in item.get('permissions_allow') or []:
        m = re.fullmatch(r'(\w+)\((.*)\)', str(rule).strip(), re.S)
        if m and m.group(1) == tool:
            out.append(m.group(2))
    return out


def glob_re(pattern):
    return ''.join('.*' if ch == '*' else re.escape(ch) for ch in pattern)


def norm_dir(rel):
    rel = str(rel).replace('\\', '/').strip().strip('/').lower()
    return '' if rel in ('', '.') else rel


class Exceptions:
    """Project exception items for one call; git status (inside the in-force check) runs only when needed."""

    def __init__(self, pp, data, payload, role_name):
        self.pp, self.data, self.payload, self.role = pp, data, payload, role_name
        self.tool = payload.get('tool_name') or ''
        self._active = self._listed = None
        self.warns = []

    def active(self):
        if self._active is None:
            try:
                self._active, self.warns = denylist_tool().active_exceptions(str(self.pp.root), self.data, self.role)
            except Exception as e:   # any doubt = no exception
                self._active, self.warns = [], ['例外判定出錯 %s: %s' % (type(e).__name__, e)]
        return self._active

    def listed(self):
        """This role's items in the registered files, in force or not: they name the commands the gate covers."""
        if self._listed is None:
            out = []
            for e in self.data.get('project_exceptions') or []:
                doc = common.read_json(os.path.join(str(self.pp.root), str(e.get('path', ''))), {})
                items = doc.get('items') if isinstance(doc, dict) else None
                out += [it for it in items or [] if isinstance(it, dict) and self.role in (it.get('roles') or [])]
            self._listed = out
        return self._listed

    def split(self, cmd):
        """(working folder, command) for 'cmd' or 'cd <dir> && cmd'; None unless it is one plain command."""
        base = Path(self.payload.get('cwd') or self.pp.root)
        m = CD_RE.match(cmd)
        if m:
            d = m.group(1).strip('"\'')
            base = Path(d) if Path(d).is_absolute() else base / d
            cmd = m.group(2)
        segs = lex(cmd, self.tool)
        if segs is None or len(segs) != 1 or runs_strings(segs) or any(x.redir for x in segs[0]):
            return None
        rel = rel_posix(base, self.pp.root)
        return None if rel is None else (norm_dir(rel), cmd.strip())

    def allows(self, cmd):
        """True when an in-force item for this role covers the whole command, run from one of its folders."""
        parts = self.split(cmd)
        if not parts:
            return False
        where, body = parts
        for it in self.active():
            pats = [re.escape(c) for c in it.get('commands') or []] + [glob_re(x) for x in allow_globs(it, self.tool)]
            if it.get('command_regex'):
                pats.append(it['command_regex'])
            if any(re.fullmatch(p, body) for p in pats) and where in [norm_dir(c) for c in it.get('cwd') or []]:
                return True
        return False

    def gated(self, view):
        """True when the command (text positions masked) holds the literal head of an exception's allow glob."""
        flat = ' '.join(view.split()).lower()
        for it in self.listed():
            for gl in allow_globs(it, self.tool):
                head = ' '.join(gl.split('*')[0].split()).lower()
                if head and head in flat:
                    return True
        return False

    def hint(self):
        if self.warns:
            return '例外不生效：' + '；'.join(self.warns)
        return '指令要整句等於例外檔的 commands 或 permissions_allow，工作夾要是 cwd 列的夾；cd <夾> && 後只接 1 段。'


# ---- protected-shell-write, word level ----
# Still a partial block: a script run by an interpreter, or a tool that writes on its own, is not seen.
WRITE_CMDS = {'set-content', 'add-content', 'ac', 'out-file', 'new-item', 'ni', 'mkdir', 'md', 'remove-item', 'ri',
              'rm', 'rmdir', 'rd', 'del', 'erase', 'rename-item', 'rni', 'ren', 'clear-content', 'clc', 'tee-object',
              'tee', 'truncate', 'touch', 'ln', 'chmod', 'attrib', 'icacls', 'dd', 'export-csv', 'export-clixml',
              'expand-archive', 'install', 'set-itemproperty', 'sp', 'new-itemproperty', 'clear-item', 'cli'}
COPY_CMDS = {'copy-item', 'cpi', 'cp', 'copy', 'move-item', 'mi', 'mv', 'move', 'robocopy', 'xcopy'}
GIT_WRITE_SUBS = {'checkout', 'restore', 'mv', 'rm', 'apply', 'reset', 'clean', 'stash', 'switch', 'am'}
OUT_FLAGS = {'-o', '--output', '--output-file', '-outfile', '-outputfile', '-destinationpath', '-filepath'}
PATH_MAKERS = {'join-path', 'resolve-path', 'convert-path'}
DOTNET_WRITE = re.compile(r'(?i)::\s*(?:write|append|create|copy|move|delete|replace|open)|\]::combine')
RAW_WRITE = re.compile(r'(?i)write|append|open\([^)]*[\'"][wax+]|>|set-content|out-file|copy|move|remove|unlink|rename'
                       r'|replace|mkdir|rmtree|shutil|truncate|new-item|tee')


def shell_write_roots(data):
    """(paths, except) of the Edit guards named in SHELL_WRITE_SOURCES."""
    paths, exc = [], []
    for item in data.get('items', []):
        if item.get('id') in SHELL_WRITE_SOURCES:
            for g in item.get('guard', []):
                if g.get('kind') == 'paths':
                    paths += g.get('paths', [])
                    exc += g.get('except', [])
    return paths, exc


def write_targets(name, args):
    """Words a write command writes to; None when the command does not write."""
    vals = [x for x in args if not x.redir]
    pos = [x for x in vals if not (x.bare and x.value.startswith('-'))]
    if name in WRITE_CMDS:
        return vals
    if name == 'sed':
        return vals if any(x.value.startswith('-i') or x.value == '--in-place' for x in vals) else None
    if name in COPY_CMDS:
        for k, x in enumerate(vals):
            if x.bare and x.value.lower() in ('-destination', '-dest') and k + 1 < len(vals):
                return [vals[k + 1]]
        if name == 'robocopy':
            return pos[1:2]
        return pos[-1:] if len(pos) > 1 else pos
    if name == 'git':
        sub, rest = git_sub(args)
        return rest if sub in GIT_WRITE_SUBS else None
    return None


def shell_write_hit(pp, data, payload, shell):
    """True when a Bash/PowerShell command writes into a protected root (word level, see the note above)."""
    paths, exc = shell_write_roots(data)
    root = pp.root
    start = Path(payload.get('cwd') or root)

    def bad(value, dirs):
        v = value.strip()
        if not v or '\n' in v:
            return False
        for d in dirs:
            p = Path(os.path.expanduser(v)) if v.startswith('~') else Path(v)
            rel = rel_posix(p if p.is_absolute() else d / p, root)
            if rel is not None and starts(rel, paths) and not starts(rel, exc):
                return True
        return False

    if shell.segs is None:
        flat = shell.cmd.replace('\\', '/').lower()
        named = any(p.rstrip('/').lower() in flat for p in paths)
        return named and bool(RAW_WRITE.search(shell.cmd))
    cwd, tainted, writes = start, False, False
    for seg in shell.segs:
        name, args = command_of(seg)
        dirs = [cwd, start]   # a cd may not carry over (pipe, subshell): judge both folders
        if name in ('cd', 'set-location', 'sl', 'pushd', 'chdir') and args and not args[0].redir:
            p = Path(args[0].value)
            cwd = p if p.is_absolute() else cwd / p
            continue
        for k, x in enumerate(seg):
            if x.redir and x.value not in ('1', '2', '$null', '/dev/null', 'nul', 'NUL'):
                writes = True
                if bad(x.value, dirs):
                    return True
            m = re.match(r'^\$?[\w:]+=(.*)$', x.value) if x.bare else None
            assigned = m.group(1) if m else (x.value if k >= 2 and seg[k - 1].value == '=' else None)
            if assigned and bad(assigned, dirs):
                tainted = True
            if DOTNET_WRITE.search(x.value):
                writes = True
        targets = write_targets(name, args)
        if targets is not None:
            writes = True
            if any(bad(x.value, dirs) for x in targets):
                return True
        for k, x in enumerate(args[:-1]):
            if x.bare and x.value.lower() in OUT_FLAGS:
                writes = True
                if bad(args[k + 1].value, dirs):
                    return True
        if name in PATH_MAKERS and any(bad(x.value, dirs) for x in args if not x.redir):
            tainted = True
        if any(DOTNET_WRITE.search(x.value) for x in seg) and any(bad(x.value, dirs) for x in seg if x.quoted):
            return True
    return tainted and writes


# ---- Obscured red-line commands (fail-closed; misblocks accepted) ----
# The denylist regexes read the literal command. Here the command is rewritten once with simple variable
# assignments, '+' string joins, Get-Command wildcards and path wildcards on sensitive names resolved, and the
# red-line guards run again on that text. A dynamic call whose target stays unknown is denied as OBSCURED.
REDLINE_IDS = FAIL_CLOSED_IDS + ('no-direct-delete', 'schedule-deny')
OBSCURED = {'id': 'obscured-command', 'name': '指令目標藏在變數、萬用字元或動態呼叫後面，看不出是否碰紅線'}
OBSCURED_HINT = {'hint': '改寫成字面指令：指令名、git 子指令不用變數組；不用 & $變數、& (...)、Invoke-Expression、eval。'}
SENSITIVE_NAMES = ('40_identity', '.credentials.json', '.claude.json', 'api-credit')
SENSITIVE_CMDS = ('Remove-Item', 'Register-ScheduledTask', 'Set-ScheduledTask', 'New-Service', 'Invoke-Expression',
                  'Invoke-RestMethod', 'Invoke-WebRequest', 'Start-Process')
ASSIGN_RE = re.compile(r'(?:^|(?<=[;&|\n]))[ \t]*\$?([A-Za-z_]\w*)[ \t]*=(?!=)[ \t]*([^;&|\n]*)')
VALUE_RE = re.compile(r'\s*(?:"[^"]*"|\'[^\']*\'|[^\s"\'+]+)(?:\s*\+\s*(?:"[^"]*"|\'[^\']*\'|[^\s"\'+]+))*\s*\Z')
PIECE_RE = re.compile(r'"([^"]*)"|\'([^\']*)\'|([^\s"\'+]+)')
QUOTED_OR_VAR = re.compile(r'"([^"]*)"|\$\{(\w+)\}|\$(\w+)')
VAR_RE = re.compile(r'\$\{(\w+)\}|\$(\w+)')
GCM_RE = re.compile(r'(?i)\(\s*(?:Get-Command|gcm)\s+["\']?([^\s)"\']+)["\']?[^)]*\)')
GLOB_TOKEN = re.compile(r'[^\s"\'`;&|<>()]*[*?][^\s"\'`;&|<>()]*')
DYNAMIC_PS = re.compile(r'(?im)(?:^|[;|{(]|&&)\s*[&.]\s*[$(]|(?:^|[;|{(&\s])(?:Invoke-Expression|iex)(?=\s|$|\()')
DYNAMIC_BASH = re.compile(r'(?m)(?:^|[;|&(]|\$\(|`)\s*(?:eval\s|["\']?\$\{?\w)')
DYNAMIC_GIT = re.compile(r'(?i)\bgit(?:\s+-[cC]\s+\S+)*\s+["\']?\$\{?\w')


def _expand(text, names):
    return VAR_RE.sub(lambda mt: names.get((mt.group(1) or mt.group(2)).lower(), mt.group(0)), text)


def _value(expr, names):
    """Value of 'a' + "b" + c (quotes dropped, $vars in double quotes or bare expanded); None for other shapes."""
    if not VALUE_RE.match(expr):
        return None
    return ''.join(sq if sq else _expand(dq or bare, names) for dq, sq, bare in PIECE_RE.findall(expr))


def _glob_name(pattern, names):
    """The first of names the wildcard pattern matches whole; patterns with under 2 literal characters match none."""
    if len(re.sub(r'[*?]', '', pattern)) < 2:
        return None
    rx = re.compile('(?i)' + re.escape(pattern).replace(r'\*', '.*').replace(r'\?', '.') + r'\Z')
    return next((n for n in names if rx.match(n)), None)


# A wildcard resolves to a sensitive name only where that name lives. The folders sit at
# 20_shared/40_identity and usage/api-credit; the two credential files only in the home folder or ~/.claude.
SENSITIVE_DIRS = ('40_identity', 'api-credit')
SENSITIVE_AT = {
    '40_identity': r'(?i)(?:^|[\\/])20_shared[\\/]$',
    'api-credit': r'(?i)(?:^|[\\/])usage[\\/]$',
    '.credentials.json': r'(?i)\.claude[\\/]$',
    '.claude.json': r'(?i)(?:^~|\$\{?HOME\}?|\$env:(?:HOME|USERPROFILE)|USERPROFILE%?|[\\/]Users[\\/][^\\/]+)[\\/]$',
}
HOME_REF = re.compile(r'(?i)(?:^|[\s"\'=:;(])~(?=[\\/\s"\';)]|$)|\$\{?HOME\b|USERPROFILE|HOMEDRIVE|HOMEPATH'
                      r'|[\\/]Users[\\/]|[\\/]home[\\/]')
CHDIR_RE = re.compile(r'(?i)(?:^|[\n;&|({`]|\b(?:then|do|else)\b)\s*(?:cd|chdir|pushd|popd|sl|set-location|push-location'
                   r'|pop-location)(?=$|[\s;&|)}])([^\n;&|)}]*)')


def cd_leaves_root(cmd, cwd, root):
    """True unless every directory change in cmd provably stays inside root (fail-closed):
    cd with no target, cd -, popd, ~, variables, .. and absolute paths outside root all count as leaving."""
    for mt in CHDIR_RE.finditer(cmd):
        words = [w for w in re.findall(r'"[^"]*"|\'[^\']*\'|\S+', mt.group(1))
                 if not re.match(r'(?i)^-(?:path|literalpath|passthru|stackname)$', w)]
        if not words:
            return True
        arg = words[0].strip('"\'')
        if not arg or arg == '-' or re.search(r'[~$%`]|\.\.', arg):
            return True
        drive = re.match(r'^/([A-Za-z])(/|$)', arg)
        if drive:
            arg = drive.group(1) + ':/' + arg[3:]
        if re.match(r'^(?:[A-Za-z]:|[\\/])', arg) and rel_posix(arg, root) is None:
            return True
    return False


def _glob_at(prefix, part, home_risk):
    """Sensitive name the wildcard path part may reach under prefix (the path text before it), else None.
    An empty or wildcard prefix depends on the working folder: folder names always count, credential files
    only when home_risk (working folder outside the root, or the command names the home folder)."""
    name = _glob_name(part, SENSITIVE_NAMES)
    if not name:
        return None
    if re.search(r'[*?]', prefix) or not prefix.strip('./\\'):
        return name if (home_risk or name in SENSITIVE_DIRS) else None
    return name if re.search(SENSITIVE_AT[name], prefix) else None


def resolve(cmd, home_risk=True):
    """The command with assignments applied and wildcards on sensitive names resolved; None when nothing changed."""
    names = {}
    for mt in ASSIGN_RE.finditer(cmd):
        val = _value(mt.group(2), names)
        if val is not None:
            names[mt.group(1).lower()] = val
    text = cmd
    if names:
        text = ASSIGN_RE.sub(lambda mt: '' if mt.group(1).lower() in names else mt.group(0), text)

        def sub(mt):
            if mt.group(1) is not None:
                inner = _expand(mt.group(1), names)
                if inner == mt.group(1):
                    return mt.group(0)
                return inner if inner and not re.search(r'\s', inner) else '"%s"' % inner
            return names.get((mt.group(2) or mt.group(3)).lower(), mt.group(0))

        text = QUOTED_OR_VAR.sub(sub, text)
    text = GCM_RE.sub(lambda mt: _glob_name(mt.group(1), SENSITIVE_CMDS) or mt.group(0), text)

    def glob(mt):
        parts = re.split(r'([\\/])', mt.group(0))
        return ''.join((_glob_at(''.join(parts[:i]), x, home_risk) or x) if re.search(r'[*?]', x) else x
                       for i, x in enumerate(parts))

    text = GLOB_TOKEN.sub(glob, text)
    return None if text == cmd else text


def obscured_check(pp, data, payload, role_name):
    """Red-line hit hidden behind variables, joins or wildcards, or OBSCURED for a dynamic call; None otherwise."""
    tool = payload.get('tool_name') or ''
    cmd = (payload.get('tool_input') or {}).get('command')
    if tool not in SHELL_TOOLS or not isinstance(cmd, str) or not cmd:
        return None
    cwd = payload.get('cwd')
    home_risk = (not cwd or rel_posix(cwd, pp.root) is None or bool(HOME_REF.search(cmd))
                 or cd_leaves_root(cmd, cwd, pp.root))
    text = resolve(cmd, home_risk)
    if text is not None:
        alt = dict(payload, tool_input=dict(payload.get('tool_input') or {}, command=text))
        hit = literal_check(pp, data, alt, role_name)
        if hit and hit[0].get('id') in REDLINE_IDS:
            return hit
    if tool == 'PowerShell':
        found = DYNAMIC_PS.search(text or cmd)
    else:
        found = DYNAMIC_BASH.search(bash_sq_mask(text or cmd, tool))
    if found or DYNAMIC_GIT.search(bash_sq_mask(text or cmd, tool)):
        return obscured_item(data)
    return None


def obscured_item(data):
    """(item, guard) for obscured-command: the denylist entry when registered there, else the built-in."""
    it = next((x for x in data.get('items', []) if x.get('id') == OBSCURED['id']), None)
    if it is None:
        return dict(OBSCURED), dict(OBSCURED_HINT)
    return dict(it), {'hint': it.get('hint') or OBSCURED_HINT['hint']}


def bash_sq_mask(cmd, tool):
    """Bash command with single-quoted strings emptied: the shell expands nothing inside them, so awk '$1' or
    sed 's/$x//' hides no target. Unchanged when the command does not lex cleanly, runs inline code
    (bash -c '...', python -c '...'), or holds a heredoc or $'...' (quoting this scan does not follow)."""
    if tool != 'Bash' or '<<' in cmd or "$'" in cmd:
        return cmd
    segs = lex(cmd, tool)
    if segs is None or runs_strings(segs):
        return cmd
    out, i, n, dq = [], 0, len(cmd), False
    while i < n:
        c = cmd[i]
        if c == '\\' and i + 1 < n:
            out.append(cmd[i:i + 2])
            i += 2
            continue
        if c == '#' and not dq and (i == 0 or cmd[i - 1] in ' \t\n;&|('):
            j = cmd.find('\n', i)
            out.append(cmd[i:] if j < 0 else cmd[i:j])
            i = n if j < 0 else j
            continue
        if c == '"':
            dq = not dq
        elif c == "'" and not dq:
            j = cmd.find("'", i + 1)
            if j < 0:
                return cmd
            out.append("''")
            i = j + 1
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def check(pp, data, payload, role_name):
    """Returns (item, guard) of the first hit, or None."""
    return literal_check(pp, data, payload, role_name) or obscured_check(pp, data, payload, role_name)


def literal_check(pp, data, payload, role_name):
    """check() on the command as written."""
    tool = payload.get('tool_name') or ''
    ti = payload.get('tool_input') or {}
    shell = None
    exc = Exceptions(pp, data, payload, role_name)
    for item, g in guards(data, role_name):
        if tool not in g.get('tools', []):
            continue
        kind = g.get('kind', 'regex')
        if kind == 'regex':
            field = g.get('field', 'command')
            val = ti.get(field)
            if field == 'file_path' and not val:
                val = ti.get('notebook_path')
            if not isinstance(val, str) or not val:
                continue
            target = val
            if field == 'command' and tool in SHELL_TOOLS:
                shell = shell or ShellView(val, tool)
                target = shell.view(item.get('id'))
            on_shell = field == 'command' and tool in SHELL_TOOLS
            found = bool(re.search(g['regex'], target)) and not command_excepted(g, val, role_name)
            if not found and on_shell and item.get('id') == SHELL_WRITE_ID:
                found = shell_write_hit(pp, data, payload, shell)
            if found and on_shell and item.get('id') in EXCEPTION_LIFTS and exc.allows(val):
                found = False
            if found:
                return item, g
            continue
        if kind == 'agent-types':
            kind_name = str(ti.get('subagent_type') or 'general-purpose')
            if kind_name not in g.get('allow', []):
                return item, g
            continue
        if kind == 'agent-quota':
            import subagent_quota   # peer-tier cap, free tiers, model required
            why = subagent_quota.decide(pp, payload, role_name, common.session_name(payload))
            if why:
                return item, dict(g, hint=why + g.get('hint', ''))
            continue
        if kind == 'schedule-script':
            task = script_task(ti.get(g.get('field', 'command')), g.get('scripts'))
            if task and not schedule_consent(pp, task, g, role_name):
                return item, g
            continue
        path = target_path(payload, pp.root)
        if not path:
            continue
        rel = rel_posix(path, pp.root)
        if kind == 'outside-root':
            if rel is None and not (data.get('temp_ok', True) and under(path, temp_roots(payload))) \
                    and not under(path, outside_except(g)):
                return item, g
        elif rel is None:
            continue
        elif kind == 'paths':
            if starts(rel, g.get('paths', [])) and not starts(rel, g.get('except', [])):
                if role_name in g.get('unless_grant_for', []):
                    named = item.get('id') in NAMED_GRANT_IDS
                    if named_grant(pp, rel) if named else has_grant(pp):
                        continue
                return item, g
        elif kind == 'only-paths':
            if not starts(rel, g.get('paths', [])):
                return item, g
        elif kind == 'card-scope':
            allowed = scope_paths(pp)
            if allowed and not starts(rel, allowed) and not starts(rel, g.get('paths', [])):
                return item, g
    cmd = ti.get('command')
    if tool in SHELL_TOOLS and isinstance(cmd, str) and cmd:
        shell = shell or ShellView(cmd, tool)
        if exc.gated(shell.view(EXCEPTION_GATE['id'])) and not exc.allows(cmd):
            return dict(EXCEPTION_GATE), {'hint': exc.hint()}
    return None


def detail_of(payload):
    ti = payload.get('tool_input') or {}
    for k in ('command', 'url', 'file_path', 'notebook_path', 'subagent_type', 'description', 'to'):
        if ti.get(k):
            return str(ti[k])
    return ''


def prior_blocks(pp, session, source):
    """Lines already in blocked.log for this session and source (read before this block is logged)."""
    try:
        text = pp.blocked.read_text(encoding='utf-8')
    except OSError:
        return 0
    n = 0
    for ln in text.splitlines():
        cols = ln.split('\t')
        if len(cols) > 2 and cols[1] == str(session or '')[:80] and cols[2] == source[:40]:
            n += 1
    return n


def repeat_note(pp, session, source):
    """Extra sentence from the Nth block of the same rule in the same session on; N = common.autonomy.block_retry_limit (au-07)."""
    n = prior_blocks(pp, session, source)
    limit = max(1, common.setting_int(pp, 'common.autonomy.block_retry_limit', 2))
    return ('本 session 第 %d 次遭同一規則擋：不再試，換做法或記 Open 改做別的。' % (n + 1)) if n + 1 >= limit else ''


def deny(reason):
    common.emit({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                        'permissionDecisionReason': reason}})


def fail_closed_hit(payload, role_name):
    """Id of the fail-closed guard this call hits, read without the failed code path; None when none does."""
    tool = payload.get('tool_name') or ''
    ti = payload.get('tool_input') or {}
    try:
        data = common.read_json(common.paths().denylist, {}) or {}
        items = [i for i in data.get('items', []) if i.get('id') in FAIL_CLOSED_IDS]
        for item in items:
            for g in item.get('guard', []):
                if tool not in g.get('tools', []) or g.get('kind', 'regex') != 'regex':
                    continue
                val = ti.get(g.get('field', 'command'))
                if isinstance(val, str) and val and re.search(g['regex'], val) \
                        and not command_excepted(g, val, role_name):
                    return item.get('id')
        if items:
            return None
    except Exception:
        pass
    vals = [v for k, v in ti.items() if k in FALLBACK_FIELDS and isinstance(v, str)]
    for gid, rx in FALLBACK_RES:
        if any(re.search(rx, v) for v in vals):
            return gid
    return None


def main(p):
    if not p:
        return
    pp = common.paths()
    role_name, session = common.role(), common.session_name(p)
    data = common.read_json(pp.denylist, {}) or {}
    if not (isinstance(data, dict) and data.get('items')):
        # a missing, empty or broken denylist still denies red lines via FALLBACK_RES
        gid = fail_closed_hit(p, role_name)
        if gid:
            deny('已擋下（denylist.json 讀不到，紅線類 %s 改為擋下）。記進卡的 Open，改做下一項。%s%s'
                 % (gid, HINT_MARK, ID_HINTS.get(gid, DEFAULT_HINT)))
            return
        hit = None
    else:
        hit = check(pp, data, p, role_name)
    if hit:
        item, g = hit
        reason = '已擋下（%s：%s）。記進卡的 Open，改做下一項。' % (item.get('id'), item.get('name', ''))
        if g.get('hint'):
            reason += g['hint']
        else:
            reason += HINT_MARK + ID_HINTS.get(item.get('id'), DEFAULT_HINT)
        if item.get('id') in NAMED_GRANT_IDS:
            reason += NAMED_GRANT_HINT
        source = 'pay_guard:' + str(item.get('id'))
        reason += repeat_note(pp, session, source)
        common.log_blocked(pp, session, source, p.get('tool_name'), item.get('name', ''), detail_of(p))
        deny(reason)
        return
    try:
        import root_guard
        top = root_guard.decide(p, str(pp.root))
    except Exception:
        top = None
    if top:
        common.log_blocked(pp, session, 'root_guard', p.get('tool_name'), '根目錄白名單', detail_of(p))
        deny(root_guard.REASON + str(top) + '。' + (data.get('reason') or DEFAULT_REASON) + root_guard.HINT)
        return
    try:
        import report_route
        new_input = report_route.reroute(p, pp, role_name)
        route = None if new_input else report_route.decide(p, pp, role_name)
    except Exception:
        new_input = route = None
    if new_input:
        # send to the current lead instead of denying; Claude Code runs the tool with updatedInput
        common.emit({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'allow',
                                            'permissionDecisionReason': '回報改送現任 lead ' + str(new_input.get('to')),
                                            'updatedInput': new_input}})
        return
    if route:
        common.log_blocked(pp, session, 'report_route', p.get('tool_name'), '回報收件者', detail_of(p))
        deny(route)


def run():
    # Fail open except for FAIL_CLOSED_IDS: denying every tool call on a config or code error would lock the
    # session out, and layer 1 (permissions.deny) still holds. The error leaves 1 line in blocked.log (K16).
    p = {}
    try:
        p = common.read_input() or {}
        main(p)
    except Exception as e:
        err = '%s: %s' % (type(e).__name__, e)
        gid = None
        try:
            gid = fail_closed_hit(p, common.role()) if isinstance(p, dict) else None
        except Exception:
            gid = None
        if gid:
            deny('已擋下（pay_guard 出錯，紅線類 %s 改為擋下）。記進卡的 Open，改做下一項；請 lead 查 blocked.log 的 hook-error。'
                 % gid)
        try:
            what = ('pay_guard 例外，紅線類 %s 已擋下' % gid) if gid else 'pay_guard 例外，已放行（第 1 層 permissions.deny 仍在）'
            common.log_blocked(common.paths(), common.session_name(p if isinstance(p, dict) else None), 'hook-error',
                               'PreToolUse', what, err)
        except Exception:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
