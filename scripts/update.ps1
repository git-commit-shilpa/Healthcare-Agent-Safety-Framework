# Updates dependencies only. Never pulls, resets or overwrites source code, .env files, logs or data.
. (Join-Path $PSScriptRoot 'common.ps1')
Title 'HASF update (dependencies only)'
if (@(Get-OwnedProcesses).Count -gt 0) { Bad 'HASF is running.'; Fix 'Double-click STOP_HASF.bat, then run UPDATE_HASF.bat again.'; exit 1 }

if (Test-Path -LiteralPath (Join-Path $script:Root '.git')) {
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git) {
        $dirty = @(& $git.Source -C $script:Root status --porcelain 2>$null).Count
        if ($dirty -gt 0) { Warn "You have $dirty locally changed file(s). They are untouched; update the code yourself when ready." }
        & $git.Source -C $script:Root fetch --quiet 2>$null
        $behind = (& $git.Source -C $script:Root rev-list --count 'HEAD..@{u}' 2>$null)
        if ($LASTEXITCODE -eq 0 -and $behind -and [int]$behind -gt 0) {
            Info "$behind newer change(s) are available on the server."
            Fix 'This script never pulls for you. When you have no local changes, run:  git pull --ff-only   then UPDATE_HASF.bat again.'
        } elseif ($LASTEXITCODE -eq 0) { Ok 'Your code is up to date with the server.' }
    } else { Warn 'Git is not installed, so newer code cannot be checked.' }
} else {
    Info 'ZIP download: to get newer code, download the new ZIP and copy its files over this folder. Your .env files are not part of the ZIP, so they stay.'
}

Title 'Refreshing dependencies'
& (Join-Path $PSScriptRoot 'setup.ps1') -SkipModel
exit $LASTEXITCODE
