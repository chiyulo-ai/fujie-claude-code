# 用途：活動紀錄 hook（PostToolUse、PostToolUseFailure、PostToolBatch、PermissionDenied、Stop、StopFailure）：蓋最後工具呼叫時刻、記遭擋的動作、Stop 時存最後一則回覆、連續多批沒寫卡時附 1 行提醒（PostToolBatch 計批）、距上次注入滿 5 分時重附「現在」行（PostToolBatch）、單次輸出過大時附 1 行提醒
# 用法：由角色設定檔的 hooks 呼叫；stdin 收 JSON；只有要提醒時才在 stdout 印 additionalContext
# 結束碼：恆 0；任何錯誤靜默放行
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

WRITE_TOOLS = ('Edit', 'Write', 'NotebookEdit')
SHELL_TOOLS = ('Bash', 'PowerShell')
DEFAULT_REMINDER_CALLS = 10
# Conservative guess, not measured (round3 Q8 option 2); tune after real outputs are measured.
OUTPUT_WARN_CHARS = 25000
# Re-inject 現在 after this many seconds without UserPromptSubmit; move to settings if it needs tuning.
NOW_REFRESH_S = 300
# card.py subcommands that write the card whose id follows them.
CARD_CMD = r'card\.py[\'"]?\s+(?:--root\s+\S+\s+)?(?:do|state|log|accept|dispatch|reject|set)\s+%s(?![\w-])'


def is_card_cmd(pp, p):
    """A shell command running card.py on the own card counts as a card write."""
    cmd = (p.get('tool_input') or {}).get('command')
    own = common.resolve_card(pp, os.environ.get('AI_CARD'))
    if not isinstance(cmd, str) or not own:
        return False
    cid = common.card_id(own)
    return bool(cid) and re.search(CARD_CMD % re.escape(cid), cmd, re.IGNORECASE) is not None


def is_card_write(pp, p):
    if p.get('tool_name') in SHELL_TOOLS:
        return is_card_cmd(pp, p)
    if p.get('tool_name') not in WRITE_TOOLS:
        return False
    ti = p.get('tool_input') or {}
    f = ti.get('file_path') or ti.get('notebook_path')
    if not f:
        return False
    path = Path(f)
    if not path.is_absolute():
        path = Path(p.get('cwd') or pp.root) / path
    norm = os.path.normcase(os.path.abspath(path))
    own = common.resolve_card(pp, os.environ.get('AI_CARD'))
    if own and os.path.normcase(os.path.abspath(own)) == norm:
        return True
    if path.name.lower() == 'card.md':
        return True
    cards = os.path.normcase(os.path.abspath(pp.cards))
    return norm.startswith(cards + os.sep) and path.suffix.lower() == '.md'


def on_tool(pp, p, session, ref):
    sub = common.is_subagent(p)
    wrote = (not sub) and p.get('hook_event_name') == 'PostToolUse' and is_card_write(pp, p)
    box = {}

    def fn(d):
        d['session'] = session
        d['session_id'] = p.get('session_id') or d.get('session_id')
        d['role'] = common.role() or d.get('role')
        if os.environ.get('AI_CARD'):
            d['card'] = os.environ['AI_CARD']
        d['last_tool_at'], d['last_tool_epoch'] = common.iso(ref), round(common.epoch(ref), 2)
        d['last_tool'] = p.get('tool_name')
        d['tool_calls'] = int(d.get('tool_calls') or 0) + 1
        d['stop_blocks'] = 0
        if sub:
            return
        if p.get('tool_name') == 'SendMessage' and p.get('hook_event_name') == 'PostToolUse':
            d['last_send_at'] = common.iso(ref)
        if wrote:
            d['calls_since_card_write'] = 0
            d['last_card_write_at'] = common.iso(ref)
        else:
            d['calls_since_card_write'] = int(d.get('calls_since_card_write') or 0) + 1
        box['reminded_handoff'] = bool(d.get('reminded_handoff'))
        box['reminded_deadline'] = bool(d.get('reminded_deadline'))
    common.update_json(common.session_file(pp, session), fn)
    if sub:
        return
    notes = []
    if not (box.get('reminded_handoff') and box.get('reminded_deadline')):
        st = common.read_json(common.status_file(pp, session), {}) or {}
        ctx, r = st.get('context_tokens'), common.role()
        limit, deadline = common.handoff_tokens(pp, r), common.handoff_deadline(pp, r)
        if isinstance(ctx, (int, float)):
            if limit and not box.get('reminded_handoff') and ctx >= limit:
                notes.append('提醒：對話已 %d token，到交棒門檻（%d）。做完手上這一步就交棒。' % (ctx, limit))
                common.update_json(common.session_file(pp, session), lambda d: d.update(reminded_handoff=True))
            if deadline and not box.get('reminded_deadline') and ctx >= deadline:
                notes.append('提醒：對話已 %d token，到交棒期限（%d）。現在就交棒，不再開新的步驟。' % (ctx, deadline))
                common.update_json(common.session_file(pp, session), lambda d: d.update(reminded_deadline=True))
    size = output_size(p) if p.get('hook_event_name') == 'PostToolUse' else 0
    if size > OUTPUT_WARN_CHARS:
        notes.append('提醒：這次工具輸出約 %d 字，超過 %d。下次縮小範圍：Read 帶 offset、limit；Grep 用 head_limit 或 count；git 先看 --stat。'
                     % (size, OUTPUT_WARN_CHARS))
    if notes:
        common.emit_context(p.get('hook_event_name') or 'PostToolUse', '\n'.join(notes))


def output_size(p):
    r = p.get('tool_response')
    if r is None:
        return 0
    try:
        return len(r) if isinstance(r, str) else len(json.dumps(r, ensure_ascii=False))
    except (TypeError, ValueError):
        return 0


def on_batch(pp, p, session, ref=None):
    """PostToolBatch: 1 count per batch of parallel calls, so a wide batch is not counted as many (synthesis 3.6)."""
    if common.is_subagent(p):
        return
    try:
        every = int(common.setting_first(pp, ('common.autonomy.state_reminder_calls', 'common.session.state_reminder_calls'),
                                         DEFAULT_REMINDER_CALLS))
    except (TypeError, ValueError):
        every = DEFAULT_REMINDER_CALLS
    calls = [c for c in (p.get('tool_calls') or []) if isinstance(c, dict)]
    wrote = any(is_card_write(pp, {'tool_name': c.get('tool_name'), 'tool_input': c.get('tool_input'), 'cwd': p.get('cwd')})
                for c in calls)
    box = {}
    ref = ref or common.now()

    def fn(d):
        d['batches_since_card_write'] = 0 if wrote else int(d.get('batches_since_card_write') or 0) + 1
        box['n'] = d['batches_since_card_write']
        if now_due(d, ref):
            d['last_now_at'] = common.iso(ref)
            box['now'] = True
    common.update_json(common.session_file(pp, session), fn)
    n = box.get('n', 0)
    notes = []
    if box.get('now'):
        notes.append('現在 %s（%s）%s（工具呼叫中更新；回覆首行時刻照這行）' % (
            ref.strftime('%Y-%m-%d'), common.WEEKDAY[ref.weekday()], ref.strftime('%H:%M')))
    if every > 0 and n and n % every == 0 and os.environ.get('AI_CARD'):
        notes.append('提醒：已連續 %d 批工具呼叫沒寫卡。到事件點（完成一項、派出或收回 worker、有事要使用者決定、開始超過 10 分鐘的步驟、交棒前）時，把 State 跟著當步的工具呼叫一起寫。' % n)
    if notes:
        common.emit_context('PostToolBatch', '\n'.join(notes))


def now_due(d, ref):
    """The 現在 line is injected only on UserPromptSubmit; refresh it after NOW_REFRESH_S of tool batches."""
    seen = [t for t in (common.parse_iso(d.get(k)) for k in ('last_prompt_at', 'last_now_at') if d.get(k)) if t]
    return bool(seen) and (ref - max(seen)).total_seconds() >= NOW_REFRESH_S


def on_denied(pp, p, session):
    ti = p.get('tool_input') or {}
    detail = ti.get('command') or ti.get('url') or ti.get('file_path') or ''
    common.log_blocked(pp, session, 'permission_denied', p.get('tool_name'), p.get('reason') or '', detail)
    common.update_json(common.session_file(pp, session),
                       lambda d: d.update(session=session, blocked_count=int(d.get('blocked_count') or 0) + 1))


def on_stop(pp, p, session, ref):
    text = p.get('last_assistant_message')
    if isinstance(text, str) and text.strip():
        head = '---\ntype: Session Last Reply\ntitle: %s 最後回覆\nstatus: raw\ntime: %s\nsession: %s\nsession_id: %s\n---\n' % (
            session, common.iso(ref), session, p.get('session_id') or '')
        common.write_text(pp.raw / (common.safe_name(session) + '.last.md'), head + text.rstrip('\n') + '\n')
    common.update_json(common.session_file(pp, session), lambda d: d.update(
        session=session, session_id=p.get('session_id') or d.get('session_id'), last_reply_at=common.iso(ref)))


def on_stop_failure(pp, p, session, ref):
    common.update_json(common.session_file(pp, session), lambda d: d.update(
        session=session, last_error=str(p.get('error') or 'unknown'), last_error_at=common.iso(ref),
        last_error_epoch=round(common.epoch(ref), 2)))


def main():
    p = common.read_input()
    if not p:
        return
    pp = common.paths()
    session, ref = common.session_name(p), common.now()
    event = p.get('hook_event_name')
    if event in ('PostToolUse', 'PostToolUseFailure'):
        on_tool(pp, p, session, ref)
    elif event == 'PostToolBatch':
        on_batch(pp, p, session, ref)
    elif event == 'PermissionDenied':
        on_denied(pp, p, session)
    elif event == 'Stop' and not common.is_subagent(p):
        on_stop(pp, p, session, ref)
    elif event == 'StopFailure':
        on_stop_failure(pp, p, session, ref)


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
