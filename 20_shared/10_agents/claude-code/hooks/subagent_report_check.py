# 用途：子代理回報格式 hook（SubagentStop）。末則回覆首行不合 ex-18 回報首行、或行數超過上限時，擋 1 次叫子代理改寫
# 用法：由角色設定檔的 hooks.SubagentStop 呼叫（本包尚未掛載）；stdin 收 JSON；不合時 stdout 印 {"decision":"block","reason":…}
# 結束碼：恆 0；任何錯誤靜默放行
# 規格：https://code.claude.com/docs/en/hooks.md（2026-12-06 查；SubagentStop 輸入含 last_assistant_message、stop_hook_active、agent_type；decision block 的 reason 交給子代理）
# 首行格式讀 check.py 設定 report_first_line（同 check report-format，定義只在那裡）；行數上限讀設定 common.reply.report_max_lines
# 子代理用 SubagentHandback 工具交件時，報告在該工具的 tool_input.message，last_assistant_message 只是收尾句：
# 讀 agent_transcript_path，見到 SubagentHandback 的 tool_use 就略過不查；stop_hook_active 為真即放行，不會迴圈
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CHECK_CONFIG = '20_shared/30_tools/cli/check/config.json'
MAX_LINES_SETTING = 'common.reply.report_max_lines'
DEFAULT_MAX_LINES = 6
HANDBACK_TOOL = 'SubagentHandback'


def _has_handback(node):
    if isinstance(node, dict):
        if node.get('type') == 'tool_use' and node.get('name') == HANDBACK_TOOL:
            return True
        return any(_has_handback(v) for v in node.values())
    if isinstance(node, list):
        return any(_has_handback(v) for v in node)
    return False


def used_handback(transcript_path):
    # Transcript schema is undocumented; scan every JSONL record for a tool_use block named SubagentHandback.
    if not isinstance(transcript_path, str) or not transcript_path:
        return False
    try:
        with open(transcript_path, encoding='utf-8', errors='replace') as f:
            for line in f:
                if HANDBACK_TOOL not in line:
                    continue
                try:
                    if _has_handback(json.loads(line)):
                        return True
                except ValueError:
                    continue
    except OSError:
        return False
    return False


def first_line_pattern(root):
    cfg = common.read_json(Path(root) / CHECK_CONFIG, {}) if root else {}
    pat = cfg.get('report_first_line') if isinstance(cfg, dict) else None
    return re.compile(pat) if isinstance(pat, str) and pat else None


def problems(text, pat, max_lines):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    out = []
    if pat is not None and not pat.match(lines[0]):
        out.append('首行「%s」不合 ex-18：HH:mm [卡號] done｜partial｜blocked｜failed｜unknown: 結果' % lines[0][:40])
    if len(lines) > max_lines:
        out.append('共 %d 行，上限 %d 行；長內容寫檔，回報只給路徑' % (len(lines), max_lines))
    return out


def main():
    p = common.read_input()
    if not p or p.get('hook_event_name') != 'SubagentStop' or p.get('stop_hook_active'):
        return
    text = p.get('last_assistant_message')
    if not isinstance(text, str) or not text.strip():
        return
    if used_handback(p.get('agent_transcript_path')):
        return
    root = common.find_root(p.get('cwd') or None)
    pat = first_line_pattern(root)
    try:
        max_lines = common.setting_int(common.paths(root), MAX_LINES_SETTING, DEFAULT_MAX_LINES) if root \
            else DEFAULT_MAX_LINES
    except Exception:
        max_lines = DEFAULT_MAX_LINES
    found = problems(text, pat, max_lines)
    if not found:
        return
    reason = '子代理回報不合 ex-18（%s），照格式重寫 1 次再結束：%s' % (p.get('agent_type') or '子代理', '；'.join(found))
    common.emit({'decision': 'block', 'reason': reason})


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
