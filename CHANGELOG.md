---
type: Changelog
title: fujie-claude-code 變更紀錄
status: draft
---
# fujie-claude-code 變更紀錄 Changelog
每版 1 段，新的在上。每段固定 3 小段：變更、遷移步驟、已知問題。格式同 [fujie](https://github.com/chiyulo-ai/fujie) 的 `CHANGELOG.md`。
One section per release, newest first. Each has: changes, migration steps, known issues.

已在用舊版的人：先看「遷移步驟」，照做完再照 `README.md` 選配安裝第 4 步跑檢查與測試。

## v1.0.0（未發布 Unreleased）
### 變更 Changes
- 新增 `CHANGELOG.md`（本檔）。原因：每個大改動要記原因與變更紀錄；本包原本沒有變更紀錄。
- 新增 `.gitignore`（`__pycache__/`、`*.pyc`、`.pytest_cache/`）。原因：跑過測試後工作區留下未追蹤的 `__pycache__/`，容易誤提交。
- 新增 `NOTICE.md`：外部來源指到 fujie 的 `NOTICE.md`，商標與隸屬說明與 fujie 同文；`README.md` 授權段指向它。原因：3 包的商標說法不一，只有 fujie 有 NOTICE。
- `README.md`「方案一覽」：3 包對照表改成連到 fujie README 的同一張表。原因：同一張表只定義在 1 處，免得 3 包各改各的。
- `README.md` 開頭：「只支援 Windows」後註明移植自理，起點見「已知限制」。原因：原寫「不提供移植」，跟「已知限制」附 `launch.sh` 當移植起點相衝。
- `README.md` 選配安裝第 1 步：裝共用包後只跑 1 次 `check.py`，全部測試等第 4 步疊完再跑。原因：原寫先跑完共用包全部測試，疊完又跑 1 次，同一套測試跑 2 次。
- `README.md` 第 4 步：Playwright 安裝改指到 fujie `docs/REFERENCE.md`「安裝細節」第 4 步；提交範例改成 `chore:setup-疊入 fujie-claude-code`。原因：原指的共用包 README 沒有安裝步驟；提交訊息要符合 `check.py --commit-msg` 的格式。
- `README.md` 選配安裝第 3 步列出要複製的 3 個夾，註明會覆蓋同名檔（含 `.claude/settings.json`）；第 4 步後加疊裝後的提交範例與不提交的後果。原因：原文沒有覆蓋提醒，也沒說疊完要不要提交。
- `README.md` 加「測試」段：測試要先疊進 fujie 再跑；`20_shared/30_tools/cli/watch/README.md` 的 pytest 指令同樣註明。實測數字改成發布前實跑填入。原因：只在本包根跑 pytest 會因缺主包檔大量失敗；舊數字對不上 v1.0.0。
- `README.md`「已知限制」：「用別家 AI」與 `PORTING.md` 改成連到 fujie 該節；說明為何只支援 Windows 仍附 `launch.sh`；加 1 條：hooks（含 `pay_guard.py` 第 2 層）只在經啟動器開的 session 生效，直接開 `claude` 只有 `.claude/settings.json` 的 deny。原因：讀者找不到「用別家 AI」；Windows 限定卻附 `.sh` 看似矛盾；不經啟動器時守門少 1 層，原本沒寫。
- 5 份 README 的行內倉內路徑與指令改用 `/`，圍欄內的 Windows 指令示範保留。原因：疊進 fujie 後 `check.py` path-sep 報 WARN。
- 啟動器 `launch.py --dry-run` 加預查：`claude` CLI 在 PATH（或 `AI_CLAUDE_BIN`）、角色設定檔指到的 hook 與狀態列 `.py` 都在、根的 `.claude/settings.json` 合法；缺項印 `FAIL` 與修法，結束碼 1。原因：乾跑原本不查環境，缺件要等開 lead 才發現。
- `launch.py`：sub-lead 等級高於基準時，印出可直接用的 card.py 指令與要改的設定鍵，並註明 launch.py 沒有等級參數。原因：原訊息只說在卡的 Decisions 記 1 行，讀者不知道怎麼寫。
- `register-watch.bat` 改用 PowerShell 7（`pwsh`）；PATH 上沒有 `pwsh` 時印 `FAIL` 與安裝提示、結束碼 1、不註冊（issue #5）。原因：本包其餘說明都寫 pwsh，bat 卻叫 Windows PowerShell 5.1。
- worker、reviewer 每回合的 1 行（`turn_line.py`）附「靜默施工」1 句，收尾格式取設定 `common.reply.worker_final_format`；自動整理後（`compact_reread.py`，SessionStart compact）除了提醒重讀卡，再附卡的 `rules`、`rules_ref` 與同一句；5 份角色設定檔加 PreCompact hook（matcher auto）。原因：worker 跑久了工具呼叫之間的話越來越多，主要由系統的靜默提醒引出；自動整理後開場包與規章不在上下文，要重新注入。，印摘要須保留的項目。原因：工作中途的文字多半是在回系統的靜默提醒；規則只在開頭、離決策點太遠，自動整理的摘要也可能漏掉。
- hooks：用 `card.py do`、`state`、`log` 改自己的卡也算寫卡，唯讀用法不算。原因：提醒原本只認 Edit、Write 改卡檔，用 card.py 改卡時計數不歸零，會誤報。
- hooks：狀態列改以 session 的 total_input_tokens 有無變動判讀數新鮮，新鮮讀數即使較低也取代；ctx 改印「ctx 壓縮窗 N%」，README 註明全窗比例看 `context_tokens / context_size`。原因：用量重設後 resets_at 不變，狀態列一直顯示舊的高讀數；Claude Code 2.1.336 起 `used_percentage` 對自動壓縮窗算，舊標示易誤讀成全窗。
- hooks：新增 `post_edit_check.py`（編輯後即驗）與 `subagent_report_check.py`（子代理結束時查回報格式），附測試；未登記進角色設定檔，要用時自行登記。`subagent_report_check.py` 遇 SubagentHandback 交件改讀 `agent_transcript_path` 判斷後略過。原因：及早擋下格式錯誤；是否啟用留給使用者決定；收尾句原本會誤判成報告。
- hooks：`pay_guard.py` 加第 2 段判斷：拆開或藏起來的紅線指令（變數拼字、引號拆字、`eval`、編碼後執行等）一律擋，接受誤擋。原因：原本只比對字面，拆開寫就漏過。（以 patch 交付，套用後生效）
- hooks：`root_guard.py` 擋的動作補上建資料夾、重導寫檔、複製、建檔，並展開 `~` 與比對萬用字元。原因：原本只看少數寫入指令，用這些寫法仍能在根目錄新增項目。（以 patch 交付，套用後生效）
- hooks：`battery_watch.py` 檔頭用途改成跟實際行為一致（危險才提示，平時不輸出）。原因：原檔頭寫的行為跟程式不符，讀者會誤判它平時也會輸出。（以 patch 交付）
- hooks、launch 測試：指令字串裡的磁碟代號與身分夾名改在執行時組字，測試不寫死真實路徑；加 Windows 長指令分割下的守門測試；guard-bypass 測試的 xfail 理由改通用說法。原因：`check.py` te-no-real-path 會報；長指令分割下的守門判定原本沒驗。（以 patch 交付）
- 註解、測試與文件去掉維護者工作區的卡號、草稿與研究出處引用；`CHANGELOG.md` 原因欄去掉日期時刻與引述。原因：公開包不帶維護者的內部紀錄。（hooks、launch、watch、`notes.md` 的改動以 patch 交付）
- `notes.md`：加 Claude Code 專屬失誤：輸出存檔後整檔讀回、PowerShell 下 `gh --jq` 引號會壞，以及 auto mode 在 Claude Code 2.1.336、2.1.337 的行為變化，各附避免做法。原因：這幾種會多耗額度或重送。
- `watch`：暫停時仍關閒置過久與已結案的 session。原因：暫停原本連收尾都不做，暫停幾天就留下一堆開著的 session；改成暫停只擋重開。
- 啟動器：視窗標題總寬限 40（可調 20–120）；sub-lead 的 session 名改 `sub-<線名>-<任次>`、reviewer 改 `rev-<卡號>`，設定 `session_name` 範例同步；`report_route.py` 認新名。原因：工作列放不下長標題；同一條線換人時舊名看不出第幾任。
- 啟動器：標題開頭只去掉角色字（如 `sub-lead：`、`steward:`），`session-stop：` 這類主題字保留；lead 設定裡關 sub-lead 的說明改寫成新名 `sub-`。原因：原本凡是小寫字加冒號都去掉，誤刪主題字。
- 啟動器：加 `--no-rulebook`，用 baseline 角色開 1 個不帶規章、開場包與卡的 session，供自由審查；拿掉讀規章的 3 個 hook，deny 與 `pay_guard` 照掛。原因：要請 AI 不照本規章、從外部角度審查時，原本只能開沒有守門的 `claude`。
- 啟動器：角色設定檔的保護路徑 deny 改用 `${AI_ROOT_ANCHOR}`，開 session 時換成 repo 根的絕對形式；`launch.py` 與測試的範例路徑改成不指本機的通用 repo 根。原因：相對寫法在 session 換工作目錄後就對不上，保護路徑會漏擋；`check.py` stale-paths 會把舊範例當成寫死的舊路徑。要搭配 fujie 同版的 `denylist.json`。
- hooks：worker、reviewer 不交棒（交棒門檻回 None，設定 `limits.json` 拿掉這 2 個值）。原因：規章定這 2 個角色靠自動整理續跑，原本照 lead 的門檻提醒交棒，會叫它們做不該做的事。
- hooks：每個擋下理由附 1 行「改法」。原因：只說擋下、不說怎麼改，AI 常換個寫法重送同一動作。
- hooks：用電池時，開工的 CPU 門檻改用 `cpu_pct_battery`，電量到底線也擋開工。原因：插電與用電池共用 1 個門檻，用電池時開太多 session 會耗光電。
- hooks：`stop_gate.py` Waiting 過期時提示轉 blocked 的指令（只提示，不改檔）；Running 上的卡取消時也重新判定，提示改「已交件或取消」；`stop_gate.log` 第 5 欄記規則條號；額度到上限的條號與 checkpoint 分開。原因：過期的等待原本只擋下、不給下一步；取消的卡原本卡住收工；log 看不出是哪一條擋的，2 種情況共用 1 個條號也分不出。
- hooks：`pay_guard.py` 修 3 種誤擋：萬用字元只在可能落到身分夾或憑證檔時才擋；`push`、開 session 的判斷略過引號內的純文字參數（只限 echo、grep 這類與跑腳本檔）；Bash 單引號內（如 awk 的 `$1`）不算動態呼叫。`cd` 出 repo 根（無參數、`cd -`、含變數或 `..`、絕對路徑）照舊擋。原因：正常的搜尋、awk 指令遭當成紅線擋下；放寬時同步收緊 `cd`，避免借道漏過。另補封存夾寫入擋、讀與複製放行的測試。
- `README.md` 縮短：「特點」段改成 1 句指到 fujie README，「方案一覽」併進開頭。原因：本包是選配層，介紹 fujie 的長段與主包重複，README 從 108 行減到 86 行。
- hooks：新增 `subagent_quota.py`，worker、reviewer 可開子代理，由 `pay_guard.py` 的 `agent-quota` 加鎖檢查數量並記帳，SubagentStop 扣回；reviewer 角色設定檔不再 deny `Agent`，worker、reviewer 加 SubagentStop hook。原因：reviewer 原本不能開子代理，大檔只能自己讀；worker 開子代理原本沒有等級與數量上限；數量上限讀設定 `common.session.subagent_quota`，要搭配 fujie 同版的 `session.json`。
- hooks：`activity_log.py` 在工具呼叫中距上次注入滿 5 分時，於 PostToolBatch 重附「現在」行，和沒寫卡提醒合成 1 則。原因：「現在」行只在使用者送訊息時注入，長時間施工後回覆首行時刻會落後。
- 啟動器：卡的 Decisions 有使用者指明 sub-lead 等級、且高於卡檔頭等級時，`launch.py` 拒開並印要改的檔頭值。原因：原本那行只放行較高的檔頭等級，檔頭寫較低時照低等級開，違反使用者指明。
- 測試：`test_launch.py` 角色設定檔斷言改成 worker、reviewer 多 SubagentStop、reviewer 可用 `Agent`。原因：角色設定檔已改，舊斷言沒跟上。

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
