> **Merged into fujie.** The Claude Code layer is now part of [fujie](https://github.com/chiyulo-ai/fujie) and is optional there. This repository is archived and gets no further changes.
> Start here: <https://github.com/chiyulo-ai/fujie/blob/main/docs/claude-code.md>
> Already installed from this repository? The upgrade steps are in the fujie [CHANGELOG](https://github.com/chiyulo-ai/fujie/blob/main/CHANGELOG.md).

# fujie-claude-code

[fujie](https://github.com/chiyulo-ai/fujie) 的 Claude Code 選配層：hooks、啟動器、看門、Claude Code 設定表、[`.claude/settings.json`](.claude/settings.json)。
這是作者個人的 Claude Code 設定，只支援 Windows；移植自理，起點見[已知限制](#已知限制)。不用 Claude Code 就不用裝；fujie 單獨就能跑，本包單獨不能用。

狀態：`preview`（預覽）。沒有正式 Release、只在 Windows 11 驗過、有已知限制；字樣定義見 [fujie 的 `CONTRIBUTING.md`「專案狀態」](https://github.com/chiyulo-ai/fujie/blob/main/CONTRIBUTING.md#專案狀態-project-status)。

fujie 是什麼、3 包（fujie、fujie-skeleton、本包）的對照，見 [fujie README](https://github.com/chiyulo-ai/fujie#readme)。

一行安裝：把這行貼給你的 AI agent：`請讀 https://github.com/chiyulo-ai/fujie/blob/main/docs/INSTALL.md 我要裝 Claude Code 選配包；照裡面的步驟先問我問題，我確認後再裝。`

## 內容
| 路徑 | 用途 |
|---|---|
| [`20_shared/10_agents/claude-code/launch/`](20_shared/10_agents/claude-code/launch/) | 啟動器：依角色組開場包、帶入角色設定檔、開 `claude` session |
| [`20_shared/10_agents/claude-code/hooks/`](20_shared/10_agents/claude-code/hooks/) | hooks：紅線與付費守門、收工閘門、每回合狀態列、寫卡提醒等 |
| [`20_shared/10_agents/claude-code/notes.md`](20_shared/10_agents/claude-code/notes.md) | 只有 Claude Code 才會犯的錯，注入開場包 |
| [`10_rulebook/50_settings/agents/claude-code/`](10_rulebook/50_settings/agents/claude-code/) | Claude Code 設定表（hooks、limits、permissions、launch、features、models、handoff） |
| [`20_shared/30_tools/cli/watch/`](20_shared/30_tools/cli/watch/) | 看門：session 停住就經啟動器重開（讀 hooks 的 `common.py`） |
| [`.claude/settings.json`](.claude/settings.json) | 專案層保護設定：deny 段、關自動記憶 |

各夾的 `README.md` 寫用法、參數、結束碼。

## 選配安裝
需求：Windows、PowerShell 7、Python 3.11 以上（工具只用標準函式庫；測試要 `pip install pytest`）、git、Claude Code CLI。

1. 先裝共用包，在它的根跑 1 次 `check.py`（全部測試等第 4 步疊完再跑 1 次）：
   ```
   git clone https://github.com/chiyulo-ai/fujie.git
   cd fujie
   python 20_shared/30_tools/cli/check/check.py
   cd ..
   ```
2. 在同一層取本包：
   ```
   git clone https://github.com/chiyulo-ai/fujie-claude-code.git
   ```
3. 把本包的 3 個夾疊進共用包（合併資料夾；本包的 [`README.md`](README.md)、[`CHANGELOG.md`](CHANGELOG.md)、[`LICENSE`](LICENSE)、[`NOTICE.md`](NOTICE.md)、[`.gitignore`](.gitignore) 不複製）。要複製的 3 個夾：`10_rulebook/`、`20_shared/`、`.claude/`。
   注意：本包版本會覆蓋共用包裡同路徑同名的檔，含 [`.claude/settings.json`](.claude/settings.json)；改過這些檔就先備份，複製後再合併。
   ```
   robocopy fujie-claude-code\10_rulebook fujie\10_rulebook /E
   robocopy fujie-claude-code\20_shared fujie\20_shared /E
   robocopy fujie-claude-code\.claude fujie\.claude /E
   ```
   robocopy 結束碼 0 到 7 都是成功（1 = 有複製檔）。
4. 在共用包根目錄重產設定總表、跑檢查與全部測試：
   ```
   cd fujie
   python 20_shared/30_tools/cli/settings/settings.py index --apply
   python 20_shared/30_tools/cli/settings/settings.py check
   python 20_shared/30_tools/cli/check/check.py
   python 20_shared/30_tools/cli/run-tests/run_tests.py
   ```
   預期：`settings.py check` OK；`check.py` 0 FAIL（WARN 可留）；測試全過（page-shot 要先裝 Playwright，見共用包 [`docs/REFERENCE.md`「安裝細節」](https://github.com/chiyulo-ai/fujie/blob/main/docs/REFERENCE.md#安裝細節-install-details)第 4 步）。
   疊完 `git status` 會多出本包帶進的未追蹤夾與 `10_rulebook/50_settings/index.md` 改動。建議提交 1 次；不提交的話，之後自己的改動會混在這批裡，`check.py` 只看改動檔的項目也會一直掃到它們：
   ```
   git add -A
   git commit -m "chore:setup-疊入 fujie-claude-code"
   ```
5. 試跑啟動器（只印指令，不開視窗）：`python 20_shared/10_agents/claude-code/launch/launch.py lead --dry-run`
6. 開 lead：雙擊 [`20_shared\10_agents\claude-code\launch\lead.bat`](20_shared/10_agents/claude-code/launch/lead.bat)。失敗時視窗會 `pause` 等按鍵，好讓你看錯誤；從腳本或別的 shell 呼叫時改用 `python 20_shared\10_agents\claude-code\launch\launch.py lead`，不會停住。

## 測試
本包的測試要先疊進 fujie（選配安裝第 3 步），再在 fujie 根跑第 4 步的 `run_tests.py`。只 clone 本包、在本包根直接跑 pytest，會因缺主包的檔大量失敗，不代表壞掉。

實測（2026-12-09；fujie a0f25d2、本包 34b7612；Windows 11、PowerShell 7、Python 3.14.5）：
- `settings.py index --apply`、`settings.py check`：38 張子表、306 筆，OK
- `check.py`：54 項，OK 50、WARN 2、FAIL 1、SKIP 1（FAIL 是 schedule：比對測試機本機排程，和本包無關；WARN 是 te-no-real-path 指 `launch/tests/test_launch_root_anchor.py` 的 2 個範例絕對路徑，及其帶動的 warn-ratchet）
- `run_tests.py`：過 32、不過 0、略過 1（mic.test.mjs 要 Edge CDP），約 15 分
- 第 5 步乾跑：已有自動測試 [`launch/tests/test_step5_dryrun.py`](20_shared/10_agents/claude-code/launch/tests/test_step5_dryrun.py)，4 項。2026-12-10 實跑（fujie 9b1c9b1、本包 2fcd13e）：過 4、不過 0，9.63 秒

## 已知限制
- 只支援 Windows（PowerShell 7、robocopy、`.bat`）。macOS、Linux 只用共用包，照共用包的 [`PORTING.md`](https://github.com/chiyulo-ai/fujie/blob/main/PORTING.md) 與 [「用別家 AI」](https://github.com/chiyulo-ai/fujie/blob/main/docs/REFERENCE.md#用別家-ai-other-vendors)（`docs/REFERENCE.md`）自己接啟動器。
- `launch/launch.sh` 只是轉呼叫 `launch.py` 的 1 行殼，留給自己移植的人當起點（工具邏輯都寫在 Python，`.ps1`、`.sh` 只當啟動殼）；沒在 macOS、Linux 測過，不算支援。
- 不經啟動器直接開 `claude`：有 [`.claude/settings.json`](.claude/settings.json) 的 deny（第 1 層）與 PreToolUse 的 `pay_guard.py`（第 2 層，只擋不注入）；沒有收工閘門、寫卡提醒與其他注入文字的 hooks（只掛在啟動器帶入的角色設定檔，pl-07 不准放專案設定）。此時角色名空白：只套 denylist 中 scope 含 all 或 roles、且 guard 沒限定角色的項。經啟動器開的 session 兩處都掛 pay_guard，同一個工具呼叫（`tool_use_id`）只第 1 個實例檢查，子代理額度只記 1 次。
- 第 6 步開 lead 沒有自動驗證（會開真 session、花額度）。第 5 步乾跑由 `launch/tests/test_step5_dryrun.py` 驗（2026-12-10 fujie 9b1c9b1、本包 2fcd13e 實跑 4 項全過，9.63 秒）：本機 HEAD 乾淨 clone fujie 與本包到暫存夾、照第 1–4 步疊包（第 1、4 步的 `check.py`、`run_tests.py` 不跑），再跑乾跑比對指令旗標；claude 換成假檔，不連網。來源用環境變數 `FUJIE_SRC`、`FUJIE_CC_SRC`，沒給就找同一層的 `fujie`、`fujie-claude-code` git 夾，找不到就略過。第 1 次照做時，仍先跑第 5 步看印出的指令，再開 lead。
- 角色設定檔（`launch/settings/*.settings.json`）只擋付費網域的 WebFetch，其餘網域可讀；規章權限表的 Rule of Two 欄只記錄不擋。點名公司區或個人區的卡，不要同時要它讀外部網頁。

## 移除
搬走或刪掉這 4 處，再跑一次第 4 步的 `index --apply`：[`20_shared/10_agents/claude-code/`](20_shared/10_agents/claude-code/)、[`10_rulebook/50_settings/agents/claude-code/`](10_rulebook/50_settings/agents/claude-code/)、[`20_shared/30_tools/cli/watch/`](20_shared/30_tools/cli/watch/)、[`.claude/settings.json`](.claude/settings.json)。

## 維護
跟著共用包修 bug、同步工作流更新；補丁另外發布，變更見 [`CHANGELOG.md`](CHANGELOG.md) 與 GitHub Releases。不承諾時程。

## 授權
MIT，見 [`LICENSE`](LICENSE)；外部來源與商標說明見 [`NOTICE.md`](NOTICE.md)。

本專案為獨立作品，與 Anthropic 無隸屬，未獲其背書；Claude、Claude Code 為 Anthropic 的商標。fujie is an independent project, not affiliated with or endorsed by Anthropic.
