# fujie-claude-code

[fujie](https://github.com/chiyulo-ai/fujie) 的 Claude Code 選配層：hooks、啟動器、看門、Claude Code 設定表、`.claude/settings.json`。
這是作者個人的 Claude Code 設定，只支援 Windows；移植自理，起點見[已知限制](#已知限制)。不用 Claude Code 就不用裝；fujie 單獨就能跑，本包單獨不能用。

## 特點 Highlights
**AI 會換，你的工作方式不該跟著重來。**

fujie 的核心是一套「規章」：一份寫給 AI 看的完整工作規範，分章節講清楚怎麼分工、怎麼回報、哪些事不能做。它放在你自己的資料夾，不寫在各家 AI 自己的指示檔（AGENTS.md 這類）裡，所以資料夾裡每一個 AI agent 都照同一份規範做事。

你定方向、看成果；AI 照任務卡分工、互審、交接。

全是純文字：換 AI、換廠商照樣用；哪天沒有 AI，資料夾也還看得懂、接得下去。

完整版附的規章是作者的建議，不是規定：每一章都能改、能抽換。例如不喜歡 AI 的回覆方式，改那一章就好。

**AI tools change. Your way of working should not start over each time.**

At the core of fujie is a rulebook: a complete, written working standard for AI, split into chapters that spell out how to divide work, how to report, and what must not be done. It lives in your own folder, not in any vendor's instruction file (AGENTS.md and the like), so every AI agent in the folder works from the same standard.

You set the direction and review results; the agents split work by task cards, review each other and hand off.

It is all plain text: switch agents or vendors and keep going. Even with no AI at all, the folder still makes sense.

The rulebook in the full package is the author's suggestion, not a requirement. Edit or swap any chapter: if you dislike how the AI replies, change that chapter.

一行安裝：把這行貼給你的 AI agent：`請讀 https://github.com/chiyulo-ai/fujie/blob/main/docs/INSTALL.md 我要裝 Claude Code 選配包；照裡面的步驟先問我問題，我確認後再裝。`

## 方案一覽
chiyulo-ai 下 3 包；fujie、fujie-skeleton 各自單獨能用，本包要疊在 fujie 上。3 包的內容與誰需要，見 [fujie README](https://github.com/chiyulo-ai/fujie#readme) 開頭的對照表。

## 內容
| 路徑 | 用途 |
|---|---|
| `20_shared/10_agents/claude-code/launch/` | 啟動器：依角色組開場包、帶入角色設定檔、開 `claude` session |
| `20_shared/10_agents/claude-code/hooks/` | hooks：紅線與付費守門、收工閘門、每回合狀態列、寫卡提醒等 |
| `20_shared/10_agents/claude-code/notes.md` | 只有 Claude Code 才會犯的錯，注入開場包 |
| `10_rulebook/50_settings/agents/claude-code/` | Claude Code 設定表（hooks、limits、permissions、launch、features、models、handoff） |
| `20_shared/30_tools/cli/watch/` | 看門：session 停住就經啟動器重開（讀 hooks 的 `common.py`） |
| `.claude/settings.json` | 專案層保護設定：deny 段、關自動記憶 |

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
3. 把本包的 3 個夾疊進共用包（合併資料夾；本包的 `README.md`、`CHANGELOG.md`、`LICENSE`、`NOTICE.md`、`.gitignore` 不複製）。要複製的 3 個夾：`10_rulebook/`、`20_shared/`、`.claude/`。
   注意：本包版本會覆蓋共用包裡同路徑同名的檔，含 `.claude/settings.json`；改過這些檔就先備份，複製後再合併。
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
6. 開 lead：雙擊 `20_shared\10_agents\claude-code\launch\lead.bat`。失敗時視窗會 `pause` 等按鍵，好讓你看錯誤；從腳本或別的 shell 呼叫時改用 `python 20_shared\10_agents\claude-code\launch\launch.py lead`，不會停住。

## 測試
本包的測試要先疊進 fujie（選配安裝第 3 步），再在 fujie 根跑第 4 步的 `run_tests.py`。只 clone 本包、在本包根直接跑 pytest，會因缺主包的檔大量失敗，不代表壞掉。

實測（2026-12-07；fujie f3fa4c9、本包 7376b2d；Windows 11、PowerShell 7、Python 3.14.5）：
- `settings.py index --apply`、`settings.py check`：37 張子表、301 筆，OK
- `check.py`：51 項，OK 50、WARN 0、FAIL 0、SKIP 1
- `run_tests.py`：過 30、不過 0、略過 1（mic.test.mjs 要 Edge CDP），約 11 分
- 第 5 步乾跑：未跑（實跑環境的守門擋下），待使用者自行跑

## 已知限制
- 只支援 Windows（PowerShell 7、robocopy、`.bat`）。macOS、Linux 只用共用包，照共用包的 [`PORTING.md`](https://github.com/chiyulo-ai/fujie/blob/main/PORTING.md) 與 [「用別家 AI」](https://github.com/chiyulo-ai/fujie/blob/main/docs/REFERENCE.md#用別家-ai-other-vendors)（`docs/REFERENCE.md`）自己接啟動器。
- `launch/launch.sh` 只是轉呼叫 `launch.py` 的 1 行殼，留給自己移植的人當起點（工具邏輯都寫在 Python，`.ps1`、`.sh` 只當啟動殼）；沒在 macOS、Linux 測過，不算支援。
- hooks（含 `pay_guard.py` 的第 2 層守門）只掛在啟動器帶入的角色設定檔；不經啟動器直接開 `claude`，只有 `.claude/settings.json` 的 deny（第 1 層），沒有 pay_guard、收工閘門與寫卡提醒。
- 第 5 步乾跑、第 6 步開 lead 沒在乾淨 clone 上自動驗證；`launch/tests/` 只測單元。第 1 次照做時，先跑第 5 步看印出的指令，再開 lead。
- 角色設定檔（`launch/settings/*.settings.json`）只擋付費網域的 WebFetch，其餘網域可讀；規章權限表的 Rule of Two 欄只記錄不擋。點名公司區或個人區的卡，不要同時要它讀外部網頁。

## 移除
搬走或刪掉這 4 處，再跑一次第 4 步的 `index --apply`：`20_shared/10_agents/claude-code/`、`10_rulebook/50_settings/agents/claude-code/`、`20_shared/30_tools/cli/watch/`、`.claude/settings.json`。

## 維護
跟著共用包修 bug、同步工作流更新；補丁另外發布，變更見 [`CHANGELOG.md`](CHANGELOG.md) 與 GitHub Releases。不承諾時程。

## 授權
MIT，見 `LICENSE`；外部來源與商標說明見 `NOTICE.md`。

本專案為獨立作品，與 Anthropic 無隸屬，未獲其背書；Claude、Claude Code 為 Anthropic 的商標。fujie is an independent project, not affiliated with or endorsed by Anthropic.
