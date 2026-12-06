# 用途：SessionStart hook（matcher compact）：自動整理後提醒先重讀自己的卡（ct-06），附卡的 rules、rules_ref 與 worker、reviewer 的靜默施工 1 句；PreCompact hook：印摘要要保留什麼；卡路徑取啟動器設的環境變數 AI_CARD
# 用法：由角色設定檔的 hooks.SessionStart、hooks.PreCompact 呼叫；stdin 收 JSON；SessionStart 的 source 不是 compact 時不印；SessionStart 印 additionalContext，PreCompact 印純文字（官方：exit 0 的 stdout 當摘要指示）
# 結束碼：恆 0；任何錯誤靜默放行
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TAIL = '（Goal、Done when、Scope、State），照 State 的 Next 接著做；卡沒寫的事不憑摘要假設。'


def message(card, root):
    if not card:
        return '剛自動整理過，摘要可能漏掉細節。先重讀自己的卡' + TAIL
    p = Path(card)
    try:
        shown = str(p.resolve().relative_to(Path(root).resolve()))
    except (ValueError, OSError):
        shown = str(p)
    return '剛自動整理過，摘要可能漏掉細節。先重讀卡 %s%s' % (shown, TAIL)


# PreCompact stdout steers the summary (code.claude.com/docs/en/hooks, PreCompact); the bundle stays in the system prompt
PRECOMPACT = ('摘要須保留：角色與 session 名、卡的路徑與 ID、卡 State 的 Next、還沒完成的 Done when 項、遭擋與 Open 項。'
              '不保留中途給使用者的進度旁白，不寫「我會回報」「接下來我會」這類承諾。')


def card_rules(card):
    """'rules：…；rules_ref：…' from the card front matter; '' when both are empty."""
    out = []
    for k in ('rules', 'rules_ref'):
        v = common.card_field(card, k)
        if isinstance(v, list):
            v = '、'.join(str(x) for x in v)
        v = (v or '').strip().strip('[]').strip() if isinstance(v, str) else ''
        if v:
            out.append('%s：%s' % (k, v))
    return '；'.join(out)


def main():
    p = common.read_input()
    if not p:
        return
    if p.get('hook_event_name') == 'PreCompact':
        sys.stdout.write(PRECOMPACT + '\n')
        return
    if p.get('source') != 'compact':
        return
    pp = common.paths()
    card = os.environ.get('AI_CARD', '')
    parts = [message(card, pp.root)]
    rules = card_rules(common.read_card(card)) if card else ''
    if rules:
        parts.append('卡的 %s：自動整理前讀過的這些規章段要重讀，摘要不算數。' % rules)
    rule = common.silent_rule(pp, common.role())
    if rule:
        parts.append(rule)
    common.emit_context('SessionStart', '\n'.join(parts))


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
