# 用途：收工閘門（Stop hook，guard 名 stop-gate）。不用模型，讀卡、額度檔、暫停旗標、session 檔、lead 卡 Must 段，照規則 0–10（含 0s 結尾文字記 log、0c 完成詞、4b 檢查卡、5p 路徑探測、9b blocked 重判、9t 未開工、8w 等交件）決定放行或擋下；同卡同規則連擋超過上限改放行並寫卡的 Open（規則 R）
# 用法：由角色設定檔的 hooks.Stop 呼叫；stdin 收 Stop 的 JSON。擋下時 stdout 印 {"decision":"block","reason":…}，放行不輸出
# 結束碼：恆 0；任何錯誤都放行（閘門壞了不能把 session 困住），並記 1 行進 blocked.log（source hook-error）
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

BG_WAIT_TYPES = {'subagent', 'workflow', 'teammate', 'cloud session'}
FRESH_CALLS = 3          # tool calls allowed after the last card write while State still counts as current
FRESH_MINUTES = 5
DEFAULT_BLOCK_CAP = 5    # consecutive blocks without a tool call; Claude Code's own cap is 8
# a4-F04: the same card blocked by the same rule on this many Stops in a row (tool calls between do not reset it)
# lets the next Stop go, with 1 line in blocked.log and the card's Open for the lead to take over
REPEAT_CAP_KEY = 'claude-code.hooks.stop_repeat_cap'
DEFAULT_REPEAT_CAP = 5
# rule 0c: done words in a lead / sub-lead reply while the Must list is not all done
DONE_WORDS_KEY = 'common.must.done_words'
DONE_WORDS = ('都做完', '全部完成', '都完成', '全做完', '做完了', '搞定', '完成了',
              'all done', 'all complete', 'everything is done', 'fully done')   # en
NEGATIONS = ('沒', '未', '不', '非', '尚')
EN_NEGATION_RE = re.compile(r"\b(?:not|never|no)\b|n't")   # en; searched in EN_NEG_SPAN chars ("not all done")
EN_NEG_SPAN = 12
NEG_SPAN = 3             # chars before a done word searched for a negation (「還沒全部完成」「不是都做完」)
MUST_ROLES = ('lead', 'sub-lead')
MUST_TIMEOUT_S = 20
CARD_TOOL_FALLBACK = Path(__file__).resolve().parents[3] / '30_tools' / 'cli' / 'card' / 'card.py'
# rule 0s: never blocks (a block costs 1 more turn to rewrite). A non-empty
# reply ending the turn from SILENT_ROLES writes 1 line to SILENT_LOG for the usage review.
SILENT_ROLES = ('lead', 'sub-lead', 'worker', 'reviewer')
SILENT_LOG = ('logs', 'silent-text')   # under usage\, file <yyyyMMdd>.log, tab separated (co-13)
# the worker / reviewer final reply is judged against 2 settings; logged, not blocked
FINAL_ROLES = ('worker', 'reviewer')
FINAL_LINES_KEY = 'common.reply.worker_final_max_lines'
FINAL_REGEX_KEY = 'common.reply.worker_final_regex'
# rule 5p (report A4): only a path probe, never a command; paths come from `card.py must --json` "probes"
# rule 4b: problem reports without a check card; the judgment is `card.py checks --json`
# rules 8w, 9b, 9t: a Next item naming a card on Running that is still doing /
# todo is a wait, not blocked (8w asks for Waiting instead of status blocked); a blocked lead / sub-lead card is judged
# again once a Running card reported or Waiting ran out (9b); a worker may not stop while its own card is todo (9t)
# W1044 R2/M2: stop_gate.log column 5 is the rule id of the sub-rule; the map lives only in the
# enforcement.json entry of this guard ("subrules"), "-" when unmapped or the file is unreadable
REGISTRY_FILE = 'enforcement.json'
REGISTRY_NAME = 'stop-gate'
CARD_ID_RE = re.compile(r'(?<![A-Za-z0-9])([A-Z]\d{4})(?!\d)')
ACTIVE_STATUS = ('doing', 'todo')
# cancel: closed like done (card.py CLOSED, S-1); a cancelled Running card also wakes a blocked lead (9b)
REPORTED_STATUS = ('review', 'done', 'blocked', 'failed', 'cancel')


def find_card(pp, session):
    """The card this session answers for: AI_CARD when it names this session as owner, else a card that does."""
    ref = os.environ.get('AI_CARD')
    first = common.read_card(common.resolve_card(pp, ref)) if ref and common.resolve_card(pp, ref) else None
    if first and common.safe_name(common.card_field(first, 'owner')) == session:
        return first
    owned = []
    if pp.cards.is_dir():
        for path in sorted(pp.cards.glob('*.md')):
            if path.name.startswith('_') or path.name.lower() == 'readme.md':
                continue
            c = common.read_card(path)
            if c and common.safe_name(common.card_field(c, 'owner')) == session:
                owned.append(c)
    doing = [c for c in owned if common.card_field(c, 'status') == 'doing']
    return (doing or owned or [first])[0]


def state_fresh(card, sess, ref):
    n = sess.get('calls_since_card_write')
    if isinstance(n, int) and n <= FRESH_CALLS and sess.get('last_card_write_at'):
        return True
    return common.epoch(ref) - card['mtime'] <= FRESH_MINUTES * 60


REPORT_ROLES = ('worker', 'reviewer')


def unsent_report(sess, role):
    """Last card-write time when a worker or reviewer has not sent a message since and was not yet blocked for it."""
    if role not in REPORT_ROLES:
        return None
    wrote = sess.get('last_card_write_at')
    wt = common.parse_iso(wrote)
    if not wt or sess.get('report_block_key') == wrote:
        return None
    st = common.parse_iso(sess.get('last_send_at'))
    if st and st >= wt:
        return None
    return wrote


def review_file(pp):
    """cards\\reviews\\<card id>.md for the card in AI_CARD; None when AI_CARD names no readable card."""
    ref = os.environ.get('AI_CARD')
    path = common.resolve_card(pp, ref) if ref else None
    c = common.read_card(path) if path else None
    cid = common.safe_name(common.card_field(c, 'id')) if c else ''
    return pp.cards / 'reviews' / (cid + '.md') if cid else None


def ensure_review_header(pp, rpath, session):
    """Review file without front matter: let card.py review-header add it (format lives there only), so the
    reviewer need not remember it (L####). Any failure is ignored; the commit-time check still catches it."""
    try:
        if not rpath or not rpath.is_file() or rpath.read_bytes().lstrip(b'\xef\xbb\xbf').startswith(b'---'):
            return
        tool = pp.cli / 'card' / 'card.py'
        if tool.is_file():
            subprocess.run([sys.executable, str(tool), '--root', str(pp.root), 'review-header', rpath.stem,
                            '--by', session, '--apply'], cwd=str(pp.root), capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def rel_root(pp, path):
    try:
        return path.resolve().relative_to(pp.root.resolve()).as_posix()
    except ValueError:
        return str(path)


def background_running(payload):
    """Reason text when a background task or a session wake-up is pending, else ''."""
    for t in payload.get('background_tasks') or []:
        if isinstance(t, dict) and str(t.get('type', '')).lower() in BG_WAIT_TYPES:
            return '背景工作在跑（%s）' % t.get('type')
    if payload.get('session_crons'):
        return 'session 內有排定的喚醒'
    return ''


WAIT_EXPIRED = 'Waiting 已過期'


def expired_hint(pp, card):
    """S-25: an expired `until:` gets the command to turn blocked; the hook never edits the card itself."""
    cid = common.safe_name(common.card_field(card, 'id')) or card['path'].stem
    tool = rel_root(pp, pp.cli / 'card' / 'card.py')
    return ('；WARN 等不到就轉 blocked（不自動改檔）：`python %s set %s --status blocked --apply`，'
            '等什麼與原因寫進 Open') % (tool, cid)


def waiting_ok(pp, card, payload, ref, session):
    """Rule 5: Waiting names what and until when, not expired, and the thing waited for still exists."""
    bg = background_running(payload)
    if bg:
        return True, bg
    text = card['state'].get('waiting') or ''
    if not text:
        return False, ''
    until = common.waiting_until(text, ref)
    if not until:
        return False, 'Waiting 沒寫 until: 時刻'
    if until <= ref:
        return False, WAIT_EXPIRED + '（until: %s）' % common.iso(until)
    named = []
    if pp.sessions.is_dir():
        hay = text + '\n' + (card['state'].get('running') or '')
        for f in pp.sessions.glob('*.json'):
            name = f.name[:-len('.json')]
            if name.endswith('.status') or name == session:
                continue
            if name and name in hay:
                named.append(name)
    if named:
        stale = common.stale_minutes(pp)
        alive = []
        for name in named:
            proc = common.session_process_alive(pp, name)
            rec = common.read_json(common.session_file(pp, name), {}) or {}
            mins = common.minutes_since(rec.get('last_tool_epoch'), ref)
            if proc or (proc is None and mins is not None and mins <= stale):
                alive.append(name)
        if not alive:
            return False, 'Waiting 等的 session 都不在了（%s）' % '、'.join(named)
    return True, '等到 %s' % common.iso(until)


def running_status(pp, card):
    """{card id: status} for each readable card whose id appears in the card's Running."""
    out = {}
    for cid in CARD_ID_RE.findall(card['state'].get('running') or ''):
        if cid in out:
            continue
        path = common.resolve_card(pp, cid)
        c = common.read_card(path) if path else None
        if c:
            out[cid] = (common.card_field(c, 'status') or '').lower()
    return out


def item_kind(item, running):
    """'wait' when the item names only Running cards still doing / todo; else 'blocked' by words, or 'do'."""
    ids = [x for x in CARD_ID_RE.findall(item) if x in running]
    if ids and all(running[x] in ACTIVE_STATUS for x in ids):
        return 'wait'
    return 'blocked' if common.is_blocked_item(item) else 'do'


def items_key(items, extra=()):
    return hashlib.sha1('\n'.join(list(items) + list(extra)).encode('utf-8')).hexdigest()[:12]


def done_words(pp):
    v = common.get_setting(pp, DONE_WORDS_KEY, None)
    if isinstance(v, list) and v and all(isinstance(x, str) and x for x in v):
        return tuple(v)
    return DONE_WORDS


def done_claim(text, words):
    """First done word in text without a negation in the NEG_SPAN chars before it; '' when none."""
    low = text.lower()
    for w in words:
        wl = w.lower()
        i = low.find(wl)
        while i >= 0:
            if not any(n in low[max(0, i - NEG_SPAN):i] for n in NEGATIONS) \
                    and not EN_NEGATION_RE.search(low[max(0, i - EN_NEG_SPAN):i]):
                return w
            i = low.find(wl, i + 1)
    return ''


def must_status(pp, card, session):
    """`card.py must <card> --json` for a card with a ## Must section or a probe; None when it has neither or the
    tool fails (a failure leaves 1 line in blocked.log; the gate itself fails open, K16)."""
    text = (card or {}).get('text', '')
    if '\n## Must' not in text and 'probe:' not in text:
        return None
    tool = pp.cli / 'card' / 'card.py'
    if not tool.is_file():
        tool = CARD_TOOL_FALLBACK
    try:
        r = subprocess.run([sys.executable, str(tool), '--root', str(pp.root), 'must', str(card['path']), '--json'],
                           cwd=str(pp.root), capture_output=True, timeout=MUST_TIMEOUT_S)
        res = json.loads(r.stdout.decode('utf-8', 'replace').strip().splitlines()[-1]) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        res = None
    if not isinstance(res, dict) or not isinstance(res.get('n'), int):
        common.log_blocked(pp, session, 'hook-error', 'Stop', 'stop_gate 讀不到 Must 判定，規則 0c、5p 略過',
                           rel_root(pp, card['path']))
        return None
    return res


def unchecked_problems(pp, card, session):
    """`card.py checks <lead card> --json` "need" list; [] when the tool fails (1 line in blocked.log, fail open)."""
    tool = pp.cli / 'card' / 'card.py'
    if not tool.is_file():
        tool = CARD_TOOL_FALLBACK
    try:
        r = subprocess.run([sys.executable, str(tool), '--root', str(pp.root), 'checks', str(card['path']), '--json'],
                           cwd=str(pp.root), capture_output=True, timeout=MUST_TIMEOUT_S)
        res = json.loads(r.stdout.decode('utf-8', 'replace').strip().splitlines()[-1]) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        res = None
    if not isinstance(res, dict) or not isinstance(res.get('need'), list):
        common.log_blocked(pp, session, 'hook-error', 'Stop', 'stop_gate 讀不到檢查卡判定，規則 4b 略過',
                           rel_root(pp, card['path']))
        return []
    return [x for x in res['need'] if isinstance(x, dict) and x.get('id') and x.get('key')]


def probe_hits(pp, card, must):
    """Paths in `card.py must --json` "probes" (Waiting and blocked Must items) that exist now."""
    found = [p for p in (must or {}).get('probes', []) if isinstance(p, str) and p]
    hits = []
    for p in found:
        path = Path(p) if Path(p).is_absolute() else pp.root / p
        if path.exists() and p not in hits:
            hits.append(p)
    return hits


def final_shape(pp, role, rows):
    """'ok' / 'bad' for a worker / reviewer reply against the final-reply settings; '-' for other roles or no setting."""
    if role not in FINAL_ROLES:
        return '-'
    cap = common.setting_int(pp, FINAL_LINES_KEY, 0)
    pat = common.get_setting(pp, FINAL_REGEX_KEY)
    try:
        rx = re.compile(pat) if isinstance(pat, str) and pat else None
    except re.error:
        rx = None
    if not cap and rx is None:
        return '-'
    bad = (cap and len(rows) > cap) or (rx is not None and not all(rx.search(x.strip()) for x in rows))
    return 'bad' if bad else 'ok'


def silent_note(pp, payload, session, role, card, ref):
    """Rule 0s: 1 log line (time, session, role, chars, lines, own card status, final shape) per non-empty reply."""
    msg = payload.get('last_assistant_message') or ''
    text = msg.strip() if isinstance(msg, str) else ''
    if role not in SILENT_ROLES or not text:
        return None
    own = card and common.safe_name(common.card_field(card, 'owner')) == session
    status = (common.card_field(card, 'status') or '-') if own else '-'
    rows = [x for x in text.splitlines() if x.strip()]
    path = pp.usage.joinpath(*SILENT_LOG) / ('%s.log' % ref.strftime('%Y%m%d'))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'a', encoding='utf-8', newline='\n') as f:
            f.write('%s\t%s\t%s\t%d\t%d\t%s\t%s\n' % (common.iso(ref), session, role, len(text), len(rows), status,
                                                      final_shape(pp, role, rows)))
    except OSError:
        return None
    return path


def decide(pp, payload, session, role, ref=None):
    """Returns (block?, rule number as text, reason, session-file updates)."""
    ref = ref or common.now()
    sess = common.read_json(common.session_file(pp, session), {}) or {}
    upd = {}
    card = find_card(pp, session)
    # 0 reviewer: the review file replaces the card's Result (wf-10); missing file blocks once per card
    rpath = review_file(pp) if role == 'reviewer' else None
    ensure_review_header(pp, rpath, session)
    if rpath and not rpath.is_file() and sess.get('review_block_key') != rpath.stem:
        upd['review_block_key'] = rpath.stem
        return True, '0', ('還沒有審查結果檔 %s。審查結果寫進這個檔，不改卡；'
                           '再用 SendMessage 照回報格式通知派工的 lead 或 sub-lead，然後停。' % rel_root(pp, rpath)), upd
    # 0 worker / reviewer wrote a card or review file and sent no report after it: block once per write time.
    # Not while background work runs (K15): the report would claim done before it is; the key stays unset,
    # so the first stop after the work ends still asks for it.
    wrote_at = None if background_running(payload) else unsent_report(sess, role)
    if wrote_at:
        upd['report_block_key'] = wrote_at
        if rpath:
            return True, '0', ('寫過審查結果檔（%s）之後沒有用 SendMessage 回報。照回報格式用 SendMessage '
                               '通知派工的 lead 或 sub-lead，然後停。' % wrote_at), upd
        return True, '0', ('寫過卡（%s）之後沒有用 SendMessage 回報。先照回報格式寫進卡的 Result，'
                           '再用 SendMessage 通知派工的 lead 或 sub-lead，然後停。' % wrote_at), upd
    # 0s log a turn-ending reply, never block; before rule 1 so a reviewer's reply counts too
    silent_note(pp, payload, session, role, card, ref)
    # 1 owner is not this session
    if not card or common.safe_name(common.card_field(card, 'owner')) != session:
        return False, '1', '卡的負責人不是本 session', upd
    # 2 pause flag
    if pp.pause.exists():
        return False, '2', '有暫停旗標', upd
    # 3 drive: wait
    drive = (common.card_field(card, 'drive') or 'auto').lower()
    if drive == 'wait':
        return False, '3', 'drive 是 wait', upd
    # 0c lead / sub-lead reply claims done while the Must list is not all done (A2). One block per reply text;
    # a rewritten reply that still claims done is blocked again, up to the consecutive-block cap.
    msg = payload.get('last_assistant_message') or ''
    word = done_claim(msg, done_words(pp)) if role in MUST_ROLES and isinstance(msg, str) else ''
    must = None
    if word:
        key = hashlib.sha1(msg.encode('utf-8')).hexdigest()[:12]
        cap = common.setting_int(pp, 'claude-code.hooks.stop_block_cap', DEFAULT_BLOCK_CAP)
        must = must_status(pp, card, session)
        if must and must['n'] and must['done'] < must['n'] and sess.get('done_claim_key') != key:
            if int(sess.get('stop_blocks') or 0) >= cap:
                common.log_blocked(pp, session, 'stop_gate', 'Stop', '完成詞連續擋 %d 次沒有工具呼叫，放行' % cap,
                                   rel_root(pp, card['path']))
            else:
                upd['done_claim_key'] = key
                return True, '0c', ('回覆寫了「%s」，但%s；未完成：%s。改寫回覆：首行照抄「%s」，再逐項列未完成的原因與下一步；'
                                    '不寫「都做完」一類的字。數字由 `python 20_shared/30_tools/cli/card/card.py must --summary` 算，'
                                    '不自己算。') % (word, must['summary'], must.get('unfinished') or '（見 must --summary）',
                                                    must['summary']), upd
    status = (common.card_field(card, 'status') or '').lower()
    try:
        shown = card['path'].resolve().relative_to(pp.root).as_posix()
    except ValueError:
        shown = str(card['path'])
    q = common.read_quota(pp)
    pct5, reset5 = common.quota_window(q, 'five_hour', ref)
    pct7, _ = common.quota_window(q, 'seven_day', ref)
    stop_pct = common.setting_int(pp, 'common.quota.five_hour_stop', 99)
    wrap_pct = common.setting_int(pp, 'common.quota.five_hour_checkpoint', 90)
    # run_to_stop: use the period up and stop at the limit; any other mode winds down from the checkpoint
    wind_down = str(common.get_setting(pp, 'common.quota.five_hour_mode', 'run_to_stop')).lower() != 'run_to_stop'
    fresh = state_fresh(card, sess, ref)
    period = '%s' % (int(common.epoch(reset5)) if reset5 else 'none')
    at_limit = any(p is not None and p >= stop_pct for p in (pct5, pct7)) or \
        (wind_down and pct5 is not None and pct5 >= wrap_pct)
    # 4 quota at this period's limit: let go when State is current; 4s blocks once to write State first (rs-07),
    # numbered apart from 7 (checkpoint, rs-06) so stop_gate.log maps each to its own rule
    if at_limit:
        if fresh:
            return False, '4', '額度到上限，State 是最新的', upd
        if sess.get('quota_block_key') == period:
            return False, '4', '額度到上限，已要求過寫 State', upd
        upd['quota_block_key'] = period
        return True, '4s', '額度已用到 %d%%。先把卡 %s 的 State 寫到最新並 commit，然後停；額度重設後照 Next 接著做。' % (
            round(max(p for p in (pct5, pct7) if p is not None)), shown), upd
    # 4b lead / sub-lead: a Running card (or one marked checked_by: pending) reports partial / blocked / failed and
    # has no check card (B2). Block once per set of problems; rule 5 (Waiting) cannot let this one sleep.
    if role in MUST_ROLES:
        need = unchecked_problems(pp, card, session)
        if need:
            ckey = hashlib.sha1('\n'.join(sorted('%s#%s' % (x['id'], x['key']) for x in need)).encode('utf-8')).hexdigest()[:12]
            if sess.get('check_block_key') != ckey:
                upd['check_block_key'] = ckey
                tool = (pp.cli / 'card' / 'card.py')
                try:
                    tool = tool.relative_to(pp.root).as_posix()
                except ValueError:
                    pass
                return True, '4b', ('開檢查卡：%s 回報有問題，還沒有檢查卡。跑 `python %s checks %s --apply` 產草稿，'
                                    '照印出的 dispatch --checks 指令派出唯讀檢查卡；不等使用者。') % (
                    '、'.join('%s（%s）' % (x['id'], str(x.get('problem', ''))[:40]) for x in need), tool, shown), upd
    # 5p a condition waited on came true (A4): `probe: path <p>` in Waiting or a blocked Must item exists now.
    # Block once per set of paths, so rule 5 does not let the session sleep on a condition already met.
    if must is None and 'probe:' in (card.get('text') or ''):
        must = must_status(pp, card, session)
    hits = probe_hits(pp, card, must)
    if hits:
        pkey = hashlib.sha1('\n'.join(hits).encode('utf-8')).hexdigest()[:12]
        if sess.get('probe_block_key') != pkey:
            upd['probe_block_key'] = pkey
            return True, '5p', ('條件已成立：%s 已存在。接著做卡 %s 等這個條件的項，'
                                '做完改 Waiting 或 Must 的狀態。') % ('、'.join(hits), shown), upd
    ok, why = waiting_ok(pp, card, payload, ref, session)
    if why.startswith(WAIT_EXPIRED):
        why += expired_hint(pp, card)
    items = common.next_items(card)
    running = running_status(pp, card) if items and status in ('doing', 'blocked') else {}
    kinds = [item_kind(x, running) for x in items]
    # 9b blocked lead / sub-lead card: a Running card reported, or Waiting is not valid, and Next still has a doable
    # item -> judge again (F2). Before rule 5 so a report wakes it even while Waiting runs; once per Next and reports.
    if role in MUST_ROLES and status == 'blocked':
        doable = [x for x, k in zip(items, kinds) if k == 'do']
        reported = sorted(k for k, v in running.items() if v in REPORTED_STATUS)
        if doable and (reported or not ok):
            rkey = items_key(items, reported)
            if sess.get('rejudge_key') != rkey:
                upd['rejudge_key'] = rkey
                trigger = ('%s 已交件或取消' %'、'.join(reported)) if reported else (why or 'Waiting 沒寫')
                return True, '9b', ('卡 %s 是 blocked，但%s，Next 還有可做的項：%s。重新判定：能做就把 status 改回 doing '
                                    '接著做；真的做不了，把該項寫明遭擋原因或移進 Open。') % (shown, trigger, doable[0][:120]), upd
    # 5 waiting, with a deadline, target still there
    if ok:
        return False, '5', why, upd
    # 6 handoff threshold: block once
    status_rec = common.read_json(common.status_file(pp, session), {}) or {}
    ctx, limit = status_rec.get('context_tokens'), common.handoff_tokens(pp, role)
    if limit and isinstance(ctx, (int, float)) and ctx >= limit and not sess.get('handoff_block_done'):
        upd['handoff_block_done'] = True
        tool = (pp.cli / 'handoff' / 'handoff.py').relative_to(pp.root).as_posix()
        if role in ('lead', 'sub-lead'):
            step = '跑交棒工具改卡的 owner：`python %s start %s --to <接手者名> --apply`，再執行它印出的啟動指令，確認接手者起來後待命。' % (tool, shown)
        else:
            step = '傳訊息請 lead 開接手者（本角色不能自己開 session），然後待命。'
        return True, '6', '對話已到交棒門檻（%d token，門檻 %d）。現在交棒：寫最後回覆（交棒格式，10 行內），同一則回應補齊卡 %s 的 State 並 commit；%s' % (
            ctx, limit, shown, step), upd
    # 7 quota at 90% and State not current: block once per period
    if pct5 is not None and pct5 >= wrap_pct and not fresh and sess.get('quota_block_key') != period:
        upd['quota_block_key'] = period
        return True, '7', '5 小時額度已用 %d%%，卡 %s 的 State 不是最新。先寫 State 並 commit，再接著做。' % (round(pct5), shown), upd
    # 9t worker's own card still todo: it never started (F6); rule R caps the repeats
    if role == 'worker' and status == 'todo':
        return True, '9t', ('卡 %s 還是 todo，沒開工就收工。先把 status 改成 doing（`card.py do <卡號> --status doing --apply`），'
                            '照 Goal 與 Done when 開工；做不了把原因寫進 Open、status 改 blocked，再回報。') % shown, upd
    # 8w Next holds only waits for Running cards still doing / todo, plus blocked items: not blocked (F1);
    # ask once for Waiting with until, the worker's report wakes the session
    if status == 'doing' and items and 'do' not in kinds and 'wait' in kinds:
        key = items_key(items)
        if sess.get('rule8w_key') == key:
            return False, '8w', 'Next 只剩等交件與遭擋的事，已要求過寫 Waiting', upd
        upd['rule8w_key'] = key
        cids = sorted({c for x, k in zip(items, kinds) if k == 'wait' for c in CARD_ID_RE.findall(x) if c in running})
        return True, '8w', ('卡 %s 的 Next 只剩等 %s 交件（Running 上還在 doing／todo）與遭擋的事，這不算遭擋，不改 status。'
                            '在 Waiting 寫等什麼與 `until: <時刻>`，然後停；交件訊息會喚醒。') % (shown, '、'.join(cids)), upd
    # 8 Next holds only blocked or user-decision items: ask for status blocked, then let go
    if status == 'doing' and items and all(k == 'blocked' for k in kinds):
        key = items_key(items)
        if sess.get('rule8_key') == key:
            return False, '8', 'Next 只剩遭擋或待使用者決定的事，已要求過改 blocked', upd
        upd['rule8_key'] = key
        return True, '8', '卡 %s 的 Next 只剩遭擋或要使用者決定的事。把 status 改成 blocked、題目寫進 Open，然後停。不空轉。' % shown, upd
    # 9 doing + auto + Next not empty: keep going
    if status == 'doing' and drive == 'auto' and items:
        cap = common.setting_int(pp, 'claude-code.hooks.stop_block_cap', DEFAULT_BLOCK_CAP)
        if int(sess.get('stop_blocks') or 0) >= cap:
            upd['stop_blocks'] = 0
            common.log_blocked(pp, session, 'stop_gate', 'Stop', '連續擋 %d 次沒有工具呼叫，放行' % cap, shown)
            return False, '9', '連續擋 %d 次沒有工具呼叫，放行避免空轉' % cap, upd
        extra = '（%s）' % why if why else ''
        first = next((x for x, k in zip(items, kinds) if k == 'do'), items[0])
        return True, '9', ('卡 %s 還在做（status: doing、drive: auto）%s。接著做 Next 的這項：%s。'
                           '做不了就把原因寫進 Open，改做下一項；全部做不了把 status 改成 blocked；'
                           '要等就在 Waiting 寫明等什麼與 `until: <時刻>`。') % (shown, extra, first[:120]), upd
    return False, '10', '其餘放行', upd


def note_open(pp, card, line, session):
    """Append 1 line to the card's Open through `card.py state` (the card format lives there only)."""
    old = (card['state'].get('open') or '').strip()
    text = (old + '；' + line) if old else line
    tool = pp.cli / 'card' / 'card.py'
    if not tool.is_file():
        tool = CARD_TOOL_FALLBACK
    try:
        r = subprocess.run([sys.executable, str(tool), '--root', str(pp.root), 'state', str(card['path']),
                            '--field', 'Open', '--text', text, '--apply'],
                           cwd=str(pp.root), capture_output=True, timeout=MUST_TIMEOUT_S)
        ok = r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if not ok:
        common.log_blocked(pp, session, 'hook-error', 'Stop', 'stop_gate 寫不進卡的 Open', rel_root(pp, card['path']))
    return ok


def cap_repeats(pp, session, block, rule, reason, upd, ref):
    """Rule R (a4-F04): count blocks of the same card and rule in a row; past the cap let go and note it."""
    if not block:
        upd['repeat_key'], upd['repeat_count'] = '', 0
        return block, rule, reason, upd
    sess = common.read_json(common.session_file(pp, session), {}) or {}
    card = find_card(pp, session)
    cid = (common.safe_name(common.card_field(card, 'id')) or card['path'].stem) if card else '-'
    key = '%s#%s' % (cid, rule)
    n = int(sess.get('repeat_count') or 0) + 1 if sess.get('repeat_key') == key else 1
    cap = common.setting_int(pp, REPEAT_CAP_KEY, DEFAULT_REPEAT_CAP)
    if n <= cap:
        upd['repeat_key'], upd['repeat_count'] = key, n
        return block, rule, reason, upd
    upd['repeat_key'], upd['repeat_count'] = '', 0
    shown = rel_root(pp, card['path']) if card else '-'
    common.log_blocked(pp, session, 'stop_gate', 'Stop', '同卡同規則 %s 連擋 %d 次，放行' % (rule, cap), shown)
    if card:
        note_open(pp, card, '%s 收工閘門規則 %s 連擋 %d 次已放行，待 lead 接手：%s' % (
            ref.strftime('%H:%M'), rule, cap, ' '.join(reason.split())[:80]), session)
    return False, rule + 'R', '同卡同規則連擋 %d 次，放行並記卡的 Open' % cap, upd


def rule_id(pp, rule):
    """Rule id of a sub-rule from the registry ("9R" counts as "9"); "-" when unmapped."""
    try:
        data = json.loads((pp.rulebook / REGISTRY_FILE).read_text(encoding='utf-8'))
        entry = next(e for e in data['entries'] if isinstance(e, dict) and e.get('name') == REGISTRY_NAME)
        sub = entry.get('subrules') or {}
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AttributeError):
        return '-'
    base = rule[:-1] if len(rule) > 1 and rule.endswith('R') else rule
    v = sub.get(base) if isinstance(sub, dict) else None
    return v if isinstance(v, str) and v else '-'


def record(pp, session, block, rule, reason, upd, ref):
    def fn(d):
        d.update(upd)
        d['session'] = session
        if block:
            d['stop_blocks'] = int(d.get('stop_blocks') or 0) + 1
            d['last_block_at'], d['last_block_rule'] = common.iso(ref), rule
        else:
            d['last_stop_at'], d['last_stop_rule'] = common.iso(ref), rule
    common.update_json(common.session_file(pp, session), fn)
    try:
        with open(pp.usage / 'stop_gate.log', 'a', encoding='utf-8', newline='\n') as f:
            f.write('%s\t%s\t%s\t規則 %s\t%s\t%s\n' % (common.iso(ref), session, '擋' if block else '放行', rule,
                                                     rule_id(pp, rule), reason[:160]))
    except OSError:
        pass


def main():
    p = common.read_input()
    if not p or p.get('hook_event_name') not in (None, 'Stop') or common.is_subagent(p):
        return
    pp = common.paths()
    session, ref = common.session_name(p), common.now()
    block, rule, reason, upd = decide(pp, p, session, common.role(), ref)
    block, rule, reason, upd = cap_repeats(pp, session, block, rule, reason, upd, ref)
    record(pp, session, block, rule, reason, upd, ref)
    if block:
        common.emit({'decision': 'block', 'reason': '收工閘門（規則 %s）：%s' % (rule, reason)})


def run():
    # Fail open: a broken gate must not trap the session. The error still leaves 1 line in blocked.log (K16).
    try:
        main()
    except Exception as e:
        try:
            common.log_blocked(common.paths(), common.session_name(), 'hook-error', 'Stop',
                               'stop_gate 例外，已放行', '%s: %s' % (type(e).__name__, e))
        except Exception:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
_ = Path
