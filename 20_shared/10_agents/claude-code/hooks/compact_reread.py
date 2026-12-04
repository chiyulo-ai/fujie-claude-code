# 用途：SessionStart hook（matcher compact）：自動整理後提醒先重讀自己的卡（ct-06）；卡路徑取啟動器設的環境變數 AI_CARD
# 用法：由角色設定檔的 hooks.SessionStart 呼叫；stdin 收 JSON；source 不是 compact 時不印；stdout 印 additionalContext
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


def main():
    p = common.read_input()
    if not p or p.get('source') != 'compact':
        return
    common.emit_context('SessionStart', message(os.environ.get('AI_CARD', ''), common.paths().root))


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
