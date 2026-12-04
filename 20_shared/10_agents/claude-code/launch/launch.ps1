# Purpose: thin shell for launch.py (logic lives there)
# Usage: pwsh -File launch.ps1 <role> [--card <id or path>] [--name <session>] [--dry-run]
# Exit codes: 0 launched | 1 refused | 2 failed
$py = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'python3' }
& $py (Join-Path $PSScriptRoot 'launch.py') @args
exit $LASTEXITCODE
