---
type: README
title: launch
status: draft
---
# launch

Claude Code 的啟動器。邏輯在 `launch.py`；`lead.bat`、`worker.bat`、`launch.ps1`、`launch.sh` 只轉呼叫。

- 用法、做的事、角色設定檔：上一層 `README.md` 第 2、3 節。
- `settings\<角色>.settings.json`：`permissions` 與 `autoMode` 由 `20_shared\30_tools\cli\denylist\denylist.py build --apply` 產生，其餘鍵手寫；5 份的 `hooks`、`statusLine` 要相同（測試會查）。
- 測試：`python -m pytest 20_shared\10_agents\claude-code\launch -q`（用假的 claude，不開真 session）。要先照上一層 `README.md` 安裝第 3 步疊進 fujie 再跑；在本包單跑會缺主包檔而大量失敗，屬預期。
