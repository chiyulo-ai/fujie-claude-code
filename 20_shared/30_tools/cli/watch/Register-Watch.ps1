# 用途：註冊 Windows 排程 AI-watch（登入時與每 10 分鐘跑 watch.py --apply）。新建排程屬紅線：使用者自己執行，或 lead 在使用者當次同意後執行（守門 schedule-deny 查 lead 卡的同意行）。
# 用法：雙擊同夾的 register-watch.bat。移除：Unregister-ScheduledTask -TaskName 'AI-watch' -Confirm:$false
# 結束碼：0 已註冊；2 註冊失敗。
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..')).Path
$watch = Join-Path $root '20_shared\30_tools\cli\watch\watch.py'
$py = (Get-Command pythonw.exe).Source
$act = New-ScheduledTaskAction -Execute $py -Argument "`"$watch`" --apply" -WorkingDirectory $root
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 10)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$desc = 'AI watch: restart dead or stalled sessions from their cards'
try {
    Register-ScheduledTask -TaskName 'AI-watch' -Action $act -Trigger @($logon, $every) -Settings $set -Description $desc -Force | Out-Null
    Write-Host '[register-watch] OK AI-watch registered (logon + every 10 min)'
} catch {
    try {
        Register-ScheduledTask -TaskName 'AI-watch' -Action $act -Trigger $every -Settings $set -Description $desc -Force | Out-Null
        Write-Host '[register-watch] WARN AI-watch registered (every 10 min only; logon trigger needs admin)'
    } catch {
        Write-Host "[register-watch] FAIL $($_.Exception.Message)"
        exit 2
    }
}
exit 0
