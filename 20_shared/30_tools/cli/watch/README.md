---
type: README
title: watch
status: draft
---
# watch

看門。不用模型，1 秒內跑完。看 4 件事：該活著的 session 行程在不在｜在做的卡，它的 session 多久沒有工具呼叫（Waiting 時限過後另用較短的門檻）｜worker 啟動後卡是否還是 todo｜lead 卡的 deadline 與喚醒間隔。不符就先停原行程，再經啟動器重開或喚醒。不判斷進度、不讀對話、不發通知。它壞了不影響任何工作。

## 用法
`python watch.py [--apply] [--card <卡號或路徑>] [--close-done]`
- 預設乾跑：只列每張卡的判定與會做的事。`--apply` 才停行程、重開、收尾。
- `--close-done`：不等時刻，現在就跑每日收尾（下節）；沒帶 `--apply` 只列會關哪些。
- 結束碼：0 沒事或已處理｜1 乾跑發現要處理的，或超過重開上限未動｜2 重開失敗。
- 每次執行的結果附加到 `20_shared/20_work/usage/logs/watch/<yyyyMMdd>.log`。
- 列行程失敗（session-stop 讀不到行程表）：該輪印 WARN「查不到行程；不判、不重開」，不停也不重開。
- 停行程：Windows 用 `taskkill /T /F`；Linux、macOS 經 `session-stop` 的 `kill_tree`（含子行程；macOS unverified：未實機跑過）。

## 判定
1. 有 `usage\pause.flag` → 全部不動。
2. 讀 `20_shared\20_work\cards\*.md` 與 `30_workspace` 底下各專案的 `card.md`；只看 `status: doing`、`drive: auto`、`owner` 不空的卡。
3. 行程在不在：讀 `usage\launch\<owner>.json` 的 pid，核對行程存在且建立時刻相同；沒有啟動紀錄才掃行程命令列的 `--name <owner>`。
4. 行程不在 → 重開。額度用完（設定 `common.quota.five_hour_stop`）還沒重設時先不開，重設後下一輪再開。
5. 行程在：`usage\sessions\<owner>.json` 的最後工具呼叫超過設定 `common.watch.idle_minutes`（45）分 → 先停再重開。不算的情況：卡的 Waiting 有 `until:` 未過期｜額度用完在等重設｜卡的 State 寫了預估（`預估 90 分`、`estimate: 2h`）且還在預估內。
6. 行程在、卡的 Waiting 有 `until:`、現在已過該時刻滿設定 `common.watch.waiting_overdue_minutes`（10）分、最後工具呼叫（或啟動時刻）早於該時刻 → 先停再重開，不等 45 分。時限後有工具呼叫的照第 5 點判。額度用完在等重設時不判（維護者 2026-11-27 同意第 6 題，卡 L####）。
7. 重開：`launch.py <角色> --card <卡> --name <owner> --resume <session id>`（接原對話）。同一個 session 60 分內第 2 次重開改成不帶 `--resume`，從卡重開。6 小時內重開滿 3 次就不再動，印 `STOP` 等人看。

## 沒開工與喚醒 lead
8. 沒開工（F5）：`usage\launch\*.json` 中 `role: worker`、卡 `drive: auto`、啟動滿 10 分、卡仍 `status: todo` → 先停再從卡重開（不帶 `--resume`），worker 卡與 lead 卡的 Log 各加 1 行。同一個 session 只重開 1 次，記在 `watch.state.json` 的 `_not_started`；再犯印 `STOP` 等人看。
9. lead 卡（`common.lead_card`）`status` 是 `doing` 或 `blocked`、`drive: auto`、`owner` 不空，且本輪沒重開過它，才看第 10、11 點。不喚醒的情況：查不到行程｜額度用完｜lead 行程在且 5 分內有工具呼叫（正在做，不打斷）。
10. deadline（F4）：lead 卡的 Waiting 或 `## Must` 寫 `deadline: 08:00`（或 `deadline: 2026-12-03T08:00`；只寫時刻時取離現在 12 小時內的那次）。deadline 前 30 分到 deadline 之間喚醒 1 次（收尾、準備總報告），deadline 到 60 分內再喚醒 1 次（照 an-09 出總報告）。各 1 次，記在 `watch.state.json` 的 `_deadline`。
11. 間隔（F8）：距 max（最後工具呼叫、啟動、上次喚醒）滿設定 `common.autonomy.lead_wake_minutes`（40）分 → 喚醒 1 次，記在 `_lead_wake`。設 0 關掉。
12. 喚醒：行程在先停，再 `launch.py lead --card <卡> --name <owner> --resume <session id> --prompt <1 行>`；不算進第 7 點的重開次數。

## 每日收尾（維護者 2026-11-24，卡 L####）
Claude Code 做完一回合不會自己結束，視窗會一直開著；這段把結案的關掉。
- 何時：設定 `common.session.daily_close` 登記後才啟動；每天 `at`（20:00）之後的第 1 次 `--apply` 跑 1 次，跑完在 `usage\watch.state.json` 記 `_daily_close` 日期。沒登記時只有 `--close-done` 會跑。`--card` 時不跑。
- 對象：`usage\launch\*.json` 中 `role` 在 `roles`（worker、reviewer）、行程還在、卡 `status: done`、卡檔 `done_grace_minutes`（20）分內沒改過；不是別張未結案的卡或 lead 卡的 `owner`、`previous`。lead、sub-lead、assistant 不收。
- 做法：`taskkill /PID <claude pid> /T /F` → 等行程消失（10 秒）→ 啟動器的內層 python 跟著結束，Windows Terminal 分頁關掉 → `archive.py` 的 `archive_one` 收掉 claude.ai 左欄（要有 `usage\sessions\<名>.json` 的 `session_id`）→ 卡的 Log 加 1 行「看門每日收尾」。
- 每次最多 8 個（排程 5 分逾時）；沒收完不記日期，下一輪續收。
- 回復：關掉的用 `launch.py <角色> --card <卡> --resume <session id>` 接回；左欄在 claude.ai/code/sessions 的 Archived 頁找回。封存紀錄在 `20_shared\20_work\usage\logs\archive\<yyyyMMdd>.log`。

## Windows 排程（由 lead 註冊；本工具不註冊）
排程名 `AI-watch`。登入時與每 10 分鐘各跑 1 次；用 `pythonw.exe`，不跳視窗。`$root` 填實際的根。
- 簡便做法：雙擊 `register-watch.bat`。它用 PowerShell 7（`pwsh`）跑 `Register-Watch.ps1`，跟本包其餘 `.ps1` 一致；PATH 找不到 `pwsh` 就印 FAIL 與安裝方法、結束碼 1，不註冊。
- 手動做法：在 `pwsh` 貼下面這段。
```powershell
$root = '<根>'
$py  = (Get-Command pythonw.exe).Source
$act = New-ScheduledTaskAction -Execute $py -Argument "`"$root\20_shared\30_tools\cli\watch\watch.py`" --apply" -WorkingDirectory $root
$trg = @(
  (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME),
  (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 10))
)
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName 'AI-watch' -Action $act -Trigger $trg -Settings $set -Description 'AI watch: restart dead or stalled sessions from their cards'
```
- 查：`Get-ScheduledTask -TaskName 'AI-watch' | Get-ScheduledTaskInfo`
- 移除：`Unregister-ScheduledTask -TaskName 'AI-watch' -Confirm:$false`
- 要在使用者登入的桌面工作階段跑（預設就是）；重開的 session 才開得出 Windows Terminal 視窗。重開機後要有人登入 Windows。

## Linux
`*/10 * * * * cd <根> && python3 20_shared/30_tools/cli/watch/watch.py --apply >/dev/null 2>&1`（crontab）；重開用 `tmux`。移除：刪掉這一行。

## 測試
`python -m pytest 20_shared\30_tools\cli\watch\tests -q -p no:cacheprovider`（要先疊進 fujie、在 fujie 根跑；只在本包根跑會缺主包的檔而失敗）（行程查詢、停止、啟動都換成假函式）
