---
type: Changelog
title: fujie-claude-code 變更紀錄
status: draft
---
# fujie-claude-code 變更紀錄 Changelog
每版 1 段，新的在上。每段固定 3 小段：變更、遷移步驟、已知問題。格式同 [fujie](https://github.com/chiyulo-ai/fujie) 的 `CHANGELOG.md`。
One section per release, newest first. Each has: changes, migration steps, known issues.

已在用舊版的人：先看「遷移步驟」，照做完再照 `README.md` 選配安裝第 4 步跑檢查與測試。

## 未發布 Unreleased
### 變更 Changes
- 新增 `CHANGELOG.md`（本檔）。原因：每個大改動要記原因與變更紀錄；本包原本沒有變更紀錄。
- 新增 `.gitignore`（`__pycache__/`、`*.pyc`、`.pytest_cache/`）。原因：跑過測試後工作區留下未追蹤的 `__pycache__/`，容易誤提交。
- `README.md` 加「方案一覽」3 包表。原因：3 包定案全列，讀者從任一包都看得到另外 2 包。
- `README.md`「測試」段記疊裝實測數字：乾淨 clone 疊進 fujie 後跑選配安裝第 4 步 4 條指令的結果。原因：只看本包單跑的數字判不出好壞，讀者照做的路徑原本沒在乾淨 clone 驗過。
- `CHANGELOG.md` 原因欄去掉日期時刻與引述，改寫成通用原因。原因：公開包不留維護者私人對話紀錄。
- `launch.py`、`launch/tests/` 註解與測試模組名去掉內部卡號。原因：公開包不帶維護者工作區的卡號。
- `README.md` 加「測試」段：測試要先疊進 fujie 再跑；`20_shared/30_tools/cli/watch/README.md` 的 pytest 指令同樣註明。原因：只在本包根跑 pytest 會因缺主包檔大量失敗，讀者會以為壞掉。
- `README.md` 選配安裝第 3 步列出要複製的 3 個夾，註明會覆蓋同名檔（含 `.claude\settings.json`）。原因：原文沒有覆蓋提醒。
- 啟動器 `launch.py --dry-run` 加預查：`claude` CLI 在 PATH（或 `AI_CLAUDE_BIN`）、角色設定檔指到的 hook 與狀態列 `.py` 都在、根的 `.claude/settings.json` 合法；缺項印 `FAIL` 與修法，結束碼 1（commit f5a5990）。原因：乾跑原本不查環境，缺件要等開 lead 才發現。
- `register-watch.bat` 改用 PowerShell 7（`pwsh`）；PATH 上沒有 `pwsh` 時印 `FAIL` 與安裝提示、結束碼 1、不註冊（commit eb57364，issue #5）。原因：本包其餘說明都寫 pwsh，bat 卻叫 Windows PowerShell 5.1。
- 新增 `NOTICE.md`：外部來源指到 fujie 的 `NOTICE.md`，商標與隸屬說明與 fujie 同文；`README.md` 授權段指向它。原因：3 包的商標說法不一，只有 fujie 有 NOTICE（backlog #19）。
- `README.md`「已知限制」：「用別家 AI」與 `PORTING.md` 改成連到 fujie 該節；加 1 行說明為何只支援 Windows 仍附 `launch.sh`（1 行轉呼叫殼，留給自行移植的人，未在 macOS、Linux 測過）。原因：讀者找不到「用別家 AI」在哪；Windows 限定卻附 `.sh` 看似矛盾（backlog #20、#21）。
- worker、reviewer 每回合的 1 行（`turn_line.py`）附「靜默施工」1 句，收尾格式取設定 `common.reply.worker_final_format`；自動整理後（`compact_reread.py`，SessionStart compact）除了提醒重讀卡，再附卡的 `rules`、`rules_ref` 與同一句；5 份角色設定檔加 PreCompact hook（matcher auto），印摘要須保留的項目。原因：開場包已寫「靜默提醒不回文字」，實測工作中途的文字多半是在回系統的靜默提醒；規則只在開頭、離決策點太遠，自動整理後規章段也可能被摘要掉，要在每回合與整理後補 1 句。
- `README.md`「測試」段實測數字更新為 fujie `8ca1c75` 疊本包 `8140d97`：`run_tests.py` 過 30、不過 0、略過 1；`check.py` WARN 8→5。原因：fujie 的 page-shot 測試改成沒裝 Playwright 時 SKIP，原寫「不過 1」已過時，讀者會以為有壞。
- hooks：用 `card.py do`、`state`、`log` 改自己的卡也算寫卡，唯讀用法不算（commit 3812935）。原因：提醒原本只認 Edit、Write 改卡檔，用 card.py 改卡時計數不歸零，會誤報。
- hooks：狀態列改以 session 的 total_input_tokens 有無變動判讀數新鮮，新鮮讀數即使較低也取代（commit 4a8735b）。原因：用量重設後 resets_at 不變，狀態列一直顯示舊的高讀數（例如 7d 100%）。
- `launch.py`：sub-lead 等級高於基準時，印出可直接用的 card.py 指令與要改的設定鍵，並註明 launch.py 沒有等級參數（commit ead532b）。原因：原訊息只說在卡的 Decisions 記 1 行，讀者不知道怎麼寫。
- `notes.md`：加 2 條 Claude Code 專屬失誤：輸出存檔後整檔讀回、PowerShell 下 `gh --jq` 引號會壞，各附避免做法（commit 19f7713）。原因：這 2 種會多耗額度或重送。
- `watch`：暫停時仍關閒置過久與已結案的 session（commit 4451b2e）。原因：暫停原本連收尾都不做，暫停幾天就留下一堆開著的 session；改成暫停只擋重開。
- `README.md`「測試」段實測數字更新為 fujie `806677a` 疊本包 `294619c`：`check.py` WARN 2、FAIL 0；`run_tests.py` 過 30、不過 0、略過 1。原因：兩包都已前進，舊數字對不上現況。
- guard-bypass 測試的 xfail 理由改通用說法（commit 0982390）。原因：原理由帶維護者工作區的內部編號。
- hooks：新增 `post_edit_check.py`（編輯後即驗）與 `subagent_report_check.py`（子代理結束時查回報格式），附測試；未登記進角色設定檔，要用時自行登記（commit bd93b78）。原因：及早擋下格式錯誤；是否啟用留給使用者決定。
- `subagent_report_check.py`：子代理用 SubagentHandback 交件時，改讀 `agent_transcript_path` 判斷後略過；加 3 個誤擋測試（commit 5969300）。原因：收尾句原被誤判成報告而擋 1 次。
- hooks：狀態列 ctx 改印「ctx 壓縮窗 N%」，README 註明全窗比例看 `context_tokens / context_size`；加 Windows 長指令分割下的守門測試（commit 0e9cdcd）。原因：Claude Code 2.1.336 起 `used_percentage` 對自動壓縮窗算，舊標示易誤讀成全窗；長指令分割下的守門判定原本沒驗。
- `notes.md`：加 auto mode 在 Claude Code 2.1.336、2.1.337 的行為變化（commit f133689）。原因：更新後新出現的拒絕先對這兩項查。
- `README.md` 選配安裝第 4 步後加疊裝後的提交範例與不提交的後果（commit 97c01b8）。原因：疊完多出未追蹤夾與設定總表改動，原本沒說要不要提交。
- `README.md` 方案一覽：骨架包改寫成「只附無依賴自檢」，跟 fujie、骨架包同一句（commit e8acaaf）。原因：骨架包實際附 1 支 `check.py`，原寫沒有工具跟實況不符。
- 5 份 README 的行內倉內路徑與指令改用 `/`，圍欄內的 Windows 指令示範保留（commit 6bd25fe、294619c）。原因：疊進 fujie 後 `check.py` path-sep 報 WARN。
- `README.md`「測試」段：刪掉沒有實測依據的第 1 次不過原因，改寫成原因未查（commit d9a98b0）。原因：原寫的 CPU 忙沒有依據。

### 遷移步驟 Migration steps
1. 在本包 `git pull`。
2. 照 `README.md` 選配安裝第 3 步重新疊進 fujie（改過的同名檔先備份）。
3. 照第 4 步跑 `settings.py index --apply`、`check.py`、`run_tests.py`。
4. 已用 `register-watch.bat` 註冊過看門的：先確認 PATH 上有 `pwsh`，再重跑一次 `register-watch.bat`。

### 已知問題 Known issues
- 見 `README.md`「已知限制」。

## 2026-12-04 首次公開 First public release
### 變更 Changes
- 首次公開：啟動器、hooks、看門、Claude Code 設定表、`.claude/settings.json`。

### 遷移步驟 Migration steps
- 無（首版）。None (first release).

### 已知問題 Known issues
- 見 `README.md`「已知限制」。
