---
type: Agent Notes
title: Claude Code notes
status: draft
source: 2026-11-22 picked from card lessons, only those specific to Claude Code; checked against official docs
---
# Claude Code notes

Mistakes only Claude Code makes. 1 line each: mistake → how to avoid. Mistakes other agents also make go back into the rulebook, not here.

## Tools and commands
- Writing content with `\` or `$` through shell strings corrupts it → write files with the Edit or Write tool.
- Auto mode blocks commands whose paths or arguments are built from variables or strings → write arguments as literals; chain literal commands with `&&` in 1 call: `;` swallows an earlier failure; under PowerShell 7 `&&` stops on an earlier failure and auto mode does not block it (card L####, L####; classifier criteria unverified).
- Changing `permissions.allow` without reading what is blocked → read `permissions.deny` and `10_rulebook\denylist.json` first; deny wins over allow.
- Wrong shell syntax → pick syntax by the Shell field in Environment; on Windows with PowerShell as the shell, do not use Bash-tool syntax (bash forms other than `&&`, `2>/dev/null`, here-doc).
- Deleting with `Remove-Item` (Windows) or `rm` is blocked → use `20_shared\30_tools\cli\safe-delete\safe_delete.py` to move into the trash folder.
- Moving a large folder at once is refused → move it subfolder by subfolder.
- Glob `20_shared/**` also scans `20_shared\90_trash\` and scratch → narrow to the tool folder, e.g. `20_shared/30_tools/**/<file name>`.
- `!` commands the user pastes run in bash, not PowerShell → in commands for the user use `/` in paths and `rm` to delete; give a command once, resend only on failure (card L####).
- Saving output to a file, then reading the whole file back → Grep for line numbers first, then Read with offset/limit.
- `gh --jq` under PowerShell breaks on quoting and gets resent → use `gh … --json <fields> | ConvertFrom-Json`; do not write `--jq`.

## Sessions and settings
- `-p` mode opens a frontier-tier model and charges past the plan limit without asking → do not use `claude -p`; always open sessions through `launch\launch.py`.
- `denyInsteadOfPrompting`, `autoMode`, `autoContinueAtUsageLimit` have no effect in project settings, and the last one turns the feature off → write them only in the role settings file.
- New auto mode refusals appear after an update with no settings change → since 2.1.336 auto mode reviews more Bash and PowerShell commands, and since 2.1.337 it asks for approval instead of refusing when its safety check can't run (official changelog); check these first, and watch new refusals for 1 week before adding to `permissions.allow`. Whether `denyInsteadOfPrompting` turns that ask into a deny is unverified.
- Subagents do not receive the bundle injected by launch arguments → they get baseline from the SubagentStart hook; the dispatch prompt still states scope and report format.
- Background subagents disappear when the main process ends and do not rerun after resume → when dispatching, write 1 line in the card's Running; check it first on return.
- You cannot run `/compact`, `/goal`, `/exit` yourself → hand off at the threshold; the stop gate decides when to stop.
- The time on the reply's first line drifts when estimated → use the 「現在」 line the per-turn hook gives.
- silent_turn_reminder ("The user hasn't heard from you in a while") draws out "staying silent…" text and costs 1 extra turn → no role prints any text while working, including on this reminder; only the final reply follows the role's limit, for worker and reviewer 1 line `common.reply.worker_final_format`. Official docs do not document turning this reminder off (card L####, L####).
- Listing all sessions with ListAgents to check one (about 10k characters per call) → read `20_shared\20_work\usage\sessions\<name>.status.json` (`context_tokens`) and `<name>.json` (`last_prompt_at`); when the recipient name is known, SendMessage directly.
- Polling with background `Start-Sleep` (Windows; POSIX `sleep`) sends a task-notification at the end and wakes 1 turn, wasted when the worker already reported by SendMessage → do not start polling when a message report is expected; when the awaited event arrives, TaskStop it (card L####).

## Testing
- Python `subprocess` text mode on Windows turns `\n` into `\r\n` → pass bytes, or separate with NUL via `-z`.
