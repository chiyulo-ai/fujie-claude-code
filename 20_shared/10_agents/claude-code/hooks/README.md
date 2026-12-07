---
type: README
title: hooks
status: draft
---
# hooks

Claude Code 的 hook 與狀態列程式。掛載在 `../launch/settings/<角色>.settings.json`，只跟啟動器走。

- 各檔用途、輸出、執行期檔欄位：上一層 `README.md` 第 4、5 節。
- 全部只用標準庫。出錯時的行為見上一層 `README.md` 第 4 節（紅線類 fail-closed，其餘放行）。
- 只有檔與測試、尚未掛進角色設定檔：`post_edit_check.py`（PostToolUse，Write、Edit 後對該檔跑 `check.py` 的 md-frontmatter、path-sep、banned-words 與 py 語法，有問題 exit 2 回饋）、`subagent_report_check.py`（SubagentStop，子代理末則回覆首行不合 ex-18 或超過行數上限就擋 1 次；子代理用 SubagentHandback 交件時略過，因報告不在末則回覆）。
- 平台：`battery_watch.py` 只支援 Windows（Mac、Linux 不讀電量、不提示）；`common.py` 的 pid_created 在 Mac 回 None（沒有 pid 重用防護）；`turn_line.py` 的負載讀數在 Mac 不顯示。Mac、Linux 未實測（unverified）。
- 擋下理由都附 `改法：<1 行>`：`pay_guard.py` 用該 guard 的 `hint`，沒有時用 `ID_HINTS`（依 denylist id），再沒有用 `DEFAULT_HINT`；`root_guard.py` 附 `HINT`；`stop_gate.py`、`report_route.py` 的理由本身就寫了要改成什麼。
- session 名、角色、卡由啟動器設的環境變數 `AI_SESSION`、`AI_ROLE`、`AI_CARD` 取得（hook 的輸入沒有 session 名）。
- 測試：`python -m pytest 20_shared/10_agents/claude-code/hooks -q`（fixture 自建，環境變數 `AI_ROOT` 指到暫存根，不碰真資料）。要先照上一層 `README.md` 安裝第 3 步疊進 fujie 再跑；在本包單跑會缺主包檔而大量失敗，屬預期。
