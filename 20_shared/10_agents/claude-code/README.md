---
type: README
title: Claude Code 層
status: draft
---
# Claude Code 層

現況：單元測試全過，並已日常用於真 session（lead、sub-lead、worker、reviewer）。第 1 次在新機器開，先跑第 2 節的 `--dry-run`，再開 lead 看 hook 與狀態列是否正常。

Claude Code 專屬的東西只放這裡與根的 `.claude/settings.json`。換別家 AI 時，這兩處以外不用動。接新 AI 照 `../_template/`。

## 1 檔案
| 路徑 | 用途 |
|---|---|
| `launch/launch.py` | 啟動器：找根 → 組開場包 → 選角色設定檔 → 組 `claude` 指令 → 開新視窗 |
| `launch/lead.bat`、`worker.bat`、`launch.ps1`、`launch.sh` | 薄殼，只轉呼叫 `launch.py` |
| `launch/settings/<角色>.settings.json` | 5 份角色設定檔（lead、sub-lead、worker、reviewer、baseline），用 `--settings` 帶入 |
| `hooks/stop_gate.py` | 收工閘門（Stop）：10 條規則 |
| `hooks/turn_line.py` | 每回合 1 行（UserPromptSubmit）：時刻、額度；存原文；暫停旗標；worker、reviewer 附靜默施工 1 句 |
| `hooks/pay_guard.py` | 付費與紅線守門（PreToolUse）：照 `10_rulebook/denylist.json` 的 guard；同行程內跑 `root_guard.py`、`report_route.py` |
| `hooks/report_route.py` | 回報收件者（pay_guard 內呼叫）：worker、reviewer 用 SendMessage 送給不是 lead 卡現任 owner 的 lead 名就擋，提示現任 lead |
| `hooks/activity_log.py` | 蓋最後工具呼叫時刻、記遭擋、存最後回覆、沒寫卡的提醒 |
| `hooks/subagent_context.py` | 把 baseline 開場包交給子代理（SubagentStart） |
| `hooks/subagent_quota.py` | worker、reviewer 子代理數量閘（pay_guard 的 `agent-quota` 加鎖檢查並記帳；SubagentStop 扣回），數字見設定 `common.session.subagent_quota` |
| `hooks/compact_reread.py` | 自動整理後提醒重讀卡，附卡的 rules、rules_ref 與靜默施工 1 句（SessionStart，matcher compact）；整理前印摘要須保留項（PreCompact，matcher auto） |
| `hooks/usage_statusline.py` | 狀態列：寫 `quota.json`、印 1 行 |
| `hooks/root_guard.py`、`battery_watch.py`、`mojibake_check.py` | 根目錄白名單、電量提示、亂碼偵測（沿用） |
| `hooks/common.py` | 共用：找根、路徑、卡解析、額度、設定值、執行期檔、行程存活 |
| `notes.md` | 只有 Claude Code 才會犯的錯；只注入給 Claude Code |
| 根的 `.claude/settings.json` | 只留保護型設定：deny 段（由禁止清單產生）、關自動記憶、不載入內建 skill |

外部工具：組包 `20_shared/30_tools/cli/bundle/`｜禁止清單 `cli/denylist/`｜看門 `cli/watch/`｜關 session `cli/session-stop/`｜交棒 `cli/handoff/`。

## 2 開 session
```
python 20_shared\10_agents\claude-code\launch\launch.py <角色> [--card <路徑或卡號>] [--name <session 名>] [--type <worker 型>]
       [--resume <session id>] [--prompt <首句>] [--remote|--no-remote] [--mode auto|wt|console|tmux|here] [--title <視窗標題>] [--dry-run]
```
- 開 lead：雙擊 `launch/lead.bat`，或 `python …/launch.py lead`。沒給卡時找 `20_work/cards/<id>_lead.md`。
- 開 worker：`launch/worker.bat <卡號>`，或 `python …/launch.py worker --card <卡號> --type builder`。
- 自由審查（不帶規章）：`python …/launch.py --no-rulebook [--name <名>] [--prompt <首句>]`。角色固定 baseline，不帶開場包、卡；拿掉 `compact_reread`、`subagent_context`、`stop_gate` 3 個 hook；`permissions.deny` 與 `pay_guard`（含根目錄白名單、denylist）照掛。配 `--card` 或其他角色就拒絕。
- `--dry-run`：只印根、名稱、等級、設定檔、開場包字數、環境變數、完整指令。不寫檔、不開視窗。
  - 另查 3 項：`claude` CLI 在 PATH（或 `AI_CLAUDE_BIN`）、角色設定檔裡 hook 與狀態列指到的 `.py` 都在、根的 `.claude/settings.json` 在且是合法 JSON。缺項印 `FAIL` 與修法，結束碼 1；全過印 `OK`，結束碼 0。
- 視窗標題（wt 模式）：各角色＝`<session 名>｜<卡 title 去開頭角色字首（如 `sub-lead：`）>`，總顯示寬度截到設定 `claude-code.launch.title_max_width`（預設 40；中日韓等全形字算 2），截斷處補 `…`；沒卡或卡 title 只是角色名＝session 名；`--title` 覆寫；`;` 換成空白（wt.exe 的指令分隔字元）。`--dry-run` 印 `title=`。
- 啟動器做的事：
  1. 找根：從自己的位置往上，找同時有 `10_rulebook` 與 `20_shared` 的夾。
  2. 卡：路徑或卡號；卡的 `owner` 是空的就填 session 名並在 Log 記 1 行（reviewer、baseline 不填）。
  3. 等級：卡的 `tier`（lead 不看卡）→ 角色檔的 `tier` → 設定 `common.models.role_tiers` → 內建。型號讀設定 `claude-code.models.<等級>`；讀不到用內建別名並警告。
  4. session 名：給了就照用；沒給：lead＝`lead`，sub-lead＝`sub-<線名>-<任次>`（線名＝卡短名去 `lead-`，任次從 1 起、取第 1 個沒用過的；`--resume` 取最後 1 任），reviewer＝`rev-<卡號>`，其餘＝`<型>-<卡號>`（舊式 `sub-lead-<範圍>`、`reviewer-<卡號>` 回報改道、關閉照認）；reviewer、worker 名字用過就加 `-2`、`-3`。
  5. 開場包：`cli/bundle/bundle.py` 組到 `usage/bundles/<名>.md`；超過上限就不開（`--resume` 時沿用上次的）。另組 `bundles/baseline.md` 給子代理。
  6. 設定檔：把角色設定檔的 `${CLAUDE_PROJECT_DIR}` 換成根的絕對路徑、`python` 換成目前的直譯器、保險絲照設定 `common.session.compact_fuse`，寫到 `usage/launch/<名>.settings.json`。
  7. 指令：`claude --append-system-prompt-file <開場包> --settings <設定檔> --model <型號> --effort <effort> --permission-mode auto --name <名> [--remote-control <名>] [--resume <id>] "<首句>"`。不用 `-p`。
  8. 環境：清掉 `CLAUDE*`、`ANTHROPIC_API_KEY`、`ANTHROPIC_AUTH_TOKEN`；設 `CLAUDE_CODE_RETRY_WATCHDOG=1`、`CLAUDE_CODE_DISABLE_FAST_MODE=1`、`AI_ROOT`、`AI_SESSION`、`AI_ROLE`、`AI_CARD`、`AI_WORKER_TYPE`。
  9. 視窗：Windows 用 `wt -w new`，沒有 wt 開新主控台；非 Windows（Linux、Mac）用 `tmux new-session -d`，沒有 tmux 原地執行。新視窗裡跑 `launch.py --inner <啟動檔> --name <名>`，寫啟動紀錄（含 pid）。外層等到啟動紀錄才回報 OK。
- 首句預設：「照開場包裡卡 <路徑> 的 State 的 Next 做；要最新內容再讀卡。」reviewer：「審這張卡：<路徑>。只看 Done when、Scope 與實物；不讀 Log 與 worker 的過程；把結果寫到審查結果檔 `20_shared/20_work/cards/reviews/<卡號>.md`。」
- reviewer 的開場包只附卡的 Goal、Done when、Scope、Result（`10_rulebook/bundles.json` 的 `card_sections`）；不附檔頭、State、Decisions、Log。
- Remote Control：lead、sub-lead、worker、reviewer 預設帶 `--remote-control <名>`；baseline 預設不帶。`--remote` 強制帶，`--no-remote` 強制不帶。
- 第一次在新夾開 Claude Code 會跳「是否信任這個資料夾」，使用者要按同意 1 次。設定消不掉這個對話框。

## 3 角色設定檔
- 5 份都有：`permissions.denyInsteadOfPrompting: true`（會問的一律直接拒，回合繼續）、`autoCompactEnabled: true`＋`autoCompactWindow`（lead、sub-lead 400000，啟動器照 `common.session.compact_window` 寫入；其餘 250000，照 `common.session.compact_fuse`）；lead、sub-lead 另有 `env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE: "87"`，在約 348000 自動整理（實際觸發點未查證）、`idleCompaction: false`、`autoContinueAtUsageLimit: true`、`crossSessionInbound: accept`、`fastModePerSessionOptIn: true`、`skillOverrides.auto-mode-setup: off`、hook 掛載、狀態列。
- 自動模式由啟動參數 `--permission-mode auto` 帶，不寫 `defaultMode`。
- `permissions.allow`、`permissions.deny`、`autoMode` 4 個清單由 `cli/denylist/denylist.py build --apply` 產生。手改會在 `check` 時報不一致。
- 開、關 session 的 3 種放行寫在 lead 與 sub-lead 的 `autoMode.allow`：開接手者或派工（`launch.py`）｜關同一張卡的前任（`session_stop.py`）｜舊的關掉自己開的接手者。
- 只能放這一層的鍵：`denyInsteadOfPrompting`、`autoMode`、`autoContinueAtUsageLimit`、`askUserQuestionTimeout`。寫進專案設定無效；`autoContinueAtUsageLimit` 寫進專案設定會把功能關掉。`denylist.py check` 會查。

## 4 hook
| 事件 | 檔 | 輸出 |
|---|---|---|
| UserPromptSubmit | `turn_line.py`、`battery_watch.py` | 1 行 additionalContext |
| PreToolUse（Bash、PowerShell、WebFetch、Write、Edit、NotebookEdit、Agent、Task、Read、Grep、Glob、SendMessage） | `pay_guard.py` | 命中就 `permissionDecision: deny`＋「已擋下。記進卡的 Open，改做下一項」 |
| PostToolUse、PostToolUseFailure | `activity_log.py` | 平時無；連續 10 次沒寫卡、到交棒門檻時各附 1 行 |
| PermissionDenied | `activity_log.py` | 無；記 `blocked.log` |
| Stop | `activity_log.py`、`stop_gate.py`、`mojibake_check.py` | 擋下時 `{"decision":"block","reason":…}` |
| StopFailure | `activity_log.py` | 無；記錯誤種類 |
| SubagentStart | `subagent_context.py` | baseline 開場包（9,500 字內） |
| SubagentStop | `subagent_quota.py`（worker、reviewer） | 無；扣回同 agent_type 最低等級 1 列（只會多算，不會少算） |
| SessionStart（compact） | `compact_reread.py` | 先重讀卡 `AI_CARD`；附卡的 rules、rules_ref；worker、reviewer 附靜默施工 1 句 |
| PreCompact（auto） | `compact_reread.py` | 純文字：摘要須保留的項目 |

- hook 只掛在角色設定檔，只跟啟動器走。不經啟動器開的 Claude 只受專案設定的 deny 擋。
- hook 出錯：`pay_guard.py` 的紅線類（push、paid-guard、identity-read）擋下（fail-closed），其餘 hook 靜默放行；`pay_guard.py`、`stop_gate.py` 出錯時記 1 行進 blocked.log（source `hook-error`）；結束碼恆 0。
- 收工閘門的規則代號與順序以 `hooks/stop_gate.py` 的程式為準（另有 0、0s、0c、4b、5p、R 等），本檔不重抄全部。主要幾條：卡的 `owner` 不是本 session、有 `pause.flag`、`drive: wait` → 放行｜額度到上限（設定 `common.quota.five_hour_stop`）或到 `common.quota.five_hour_checkpoint` 而 State 不是最新 → 擋 1 次要求寫 State｜Waiting 有 `until:` 未過期且等的 session 還在，或有背景子代理、session 內排程 → 放行｜對話到交棒門檻（設定 `common.session.handoff_point`）→ 擋 1 次｜Next 只剩遭擋或要使用者決定的事 → 要求改 `blocked`｜`status: doing`、`drive: auto`、Next 不空 → 擋「接著做」｜其餘放行。
- 規則 0s（接在 0 之後、1 之前）：不擋。lead、sub-lead、worker、reviewer 回合結尾有文字時記 1 行到 `20_shared/20_work/usage/logs/silent-text/<yyyyMMdd>.log`（Tab 分欄：時刻、session、角色、字數、非空行數、自己的卡的 status，不是 owner 寫 `-`），供用量檢討統計。
- 防空轉：閘門連續擋 5 次而中間沒有任何工具呼叫就放行並記 `blocked.log`（Claude Code 自己的上限是 8 次）。
- State 是最新：最後 1 次寫卡之後的工具呼叫 ≤3 次，或卡檔 5 分內改過。
- 暫停旗標：lead、sub-lead 收到的使用者訊息含「暫停」「收工」就設，含「開工」就清（字在設定 `common.autonomy.pause_words`、`resume_words`）。前面 2 字內有「不、別、勿、沒、未、無、免」不算；以 `<` 開頭的機器訊息不算。

## 5 執行期檔（都在 `20_shared/20_work/usage/`，不進 git）
| 檔 | 誰寫 | 欄位 |
|---|---|---|
| `quota.json` | 狀態列 | `captured_at`、`captured_epoch`、`session`、`session_id`、`five_hour`、`seven_day`；各區間：`used_percentage`（0–100）、`resets_at`（epoch 秒）、`resets_at_local`、`stale`（沿用舊值時為 true）。同一區間取較高的讀數，閒置 session 的舊讀數蓋不掉新的 |
| `sessions/<名>.json` | hook | `session`、`session_id`、`role`、`card`、`last_tool_at`、`last_tool_epoch`、`last_tool`、`tool_calls`、`calls_since_card_write`、`last_card_write_at`、`stop_blocks`、`last_block_at`、`last_block_rule`、`last_stop_at`、`last_stop_rule`、`handoff_block_done`、`quota_block_key`、`rule8_key`、`reminded_handoff`、`blocked_count`、`last_prompt_at`、`last_reply_at`、`last_error`、`last_error_at` |
| `sessions/<名>.status.json` | 狀態列 | `session`、`session_id`、`model`、`context_tokens`、`context_pct`、`context_size`、`updated_at`、`updated_epoch`。`context_pct` 是官方 `used_percentage`：對壓縮窗（`autoCompactWindow`）算，關掉自動壓縮才對全窗，狀態列印成「ctx 壓縮窗 N%」；全窗比例用 `context_tokens / context_size`；交棒門檻讀 `context_tokens` |
| `launch/<名>.json` | 啟動器 | 啟動紀錄：`session`、`role`、`type`、`card`、`model`、`effort`、`settings`、`bundle`、`resume`、`mode`、`pid`、`pid_created`、`launcher_pid`、`started_at`、`started_epoch`、`cwd`、`exited_at`、`exit_code` |
| `launch/<名>.spec.json`、`launch/<名>.settings.json` | 啟動器 | 啟動檔（指令與環境變數）、解析後的設定檔 |
| `bundles/<名>.md`、`bundles/baseline.md` | 啟動器 | 開場包 |
| `pause.flag` | `turn_line.py` | 1 行：時刻、session、原因。存在＝暫停。清掉時改名成 `pause.cleared` |
| `blocked.log` | hook | 1 行 1 件，tab 分隔：時刻、session、來源（`pay_guard:<項目 id>`、`root_guard`、`report_route`、`permission_denied`、`stop_gate`）、工具、理由、內容（300 字內） |
| `stop_gate.log` | `stop_gate.py` | 1 行 1 次判定：時刻、session、擋或放行、規則號、條號（`10_rulebook/enforcement.json` stop-gate 的 `subrules`；對不到寫 `-`；`<N>R` 用 N 的條號）、理由 |
| `watch.log`、`watch.state.json` | 看門 | 每次執行的結果；各 session 的重開時刻 |

紀錄檔在 `20_shared/20_work/records/raw/`：`<session>/<YYYYMMDD-HHMMSS>.md`（使用者每則原文；檔頭 `time`、`session`、`session_id`）、`<session>.last.md`（最後 1 則回覆，每次 Stop 覆寫）。

## 6 權限 3 層
| 層 | 位置 | AI 收到什麼 |
|---|---|---|
| 1 | `permissions.deny`（專案設定＋角色設定檔） | 工具呼叫失敗，回合繼續 |
| 2 | `pay_guard.py` | 「已擋下（<項目>）。記進卡的 Open，改做下一項。」 |
| 3 | `autoMode.soft_deny`、`hard_deny` | 規則名；`soft_deny` 在使用者當次明說那個動作時放行 |

清單正本：`10_rulebook/denylist.json`。改完跑 `python 20_shared/30_tools/cli/denylist/denylist.py build --apply`，再 `check`。

## 7 測試
```
python -m pytest 20_shared\10_agents\claude-code\hooks -q
python -m pytest 20_shared\10_agents\claude-code\launch -q
python -m pytest 20_shared\30_tools\cli\bundle\tests 20_shared\30_tools\cli\denylist\tests 20_shared\30_tools\cli\watch\tests -q -p no:cacheprovider
python 20_shared\10_agents\claude-code\launch\launch.py lead --dry-run
python 20_shared\30_tools\cli\denylist\denylist.py check
```
要開真 session 才能測的項目：照 repo 根 `PORTING.md` 最後 1 節逐項看。

## 8 Claude 專屬與一般的分界
- Claude 專屬：本夾全部、根的 `.claude/settings.json`、hook 的輸入輸出格式、`autoMode` 規則、`permissions` 規則的寫法。
- 一般（別家 AI 也能用）：規章、卡、開場包（`bundle.py` 的輸出是純文字）、`denylist.json` 的項目與 regex、`quota.json` 與 `sessions/<名>.json` 的欄位、看門的判斷。
