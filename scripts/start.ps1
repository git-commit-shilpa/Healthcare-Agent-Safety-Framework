# Starts HASF (Ollama if needed, backend, frontend), waits until everything answers, then opens the browser.
param([switch]$NoBrowser)
. (Join-Path $PSScriptRoot 'common.ps1')

Title 'Starting HASF'

# ------------------------------------------------------------------ pre-flight
$viteJs = Join-Path $script:FrontendDir 'node_modules\vite\bin\vite.js'
$node = Find-Node
$problems = @()
if (-not (Test-Path -LiteralPath $script:VenvPython)) { $problems += 'the backend virtual environment is missing' }
if (-not (Test-Path -LiteralPath $viteJs)) { $problems += 'the frontend dependencies are missing' }
if (-not $node -or $node.Major -lt 20) { $problems += 'Node.js 20 or newer was not found' }
$problems += @(Get-EnvProblems (Join-Path $script:BackendDir '.env') $script:BackendEnv | ForEach-Object { "backend\.env: $_" })
$problems += @(Get-EnvProblems (Join-Path $script:FrontendDir '.env') $script:FrontendEnv | ForEach-Object { "frontend\.env: $_" })
if ($problems.Count -gt 0) {
    foreach ($p in $problems) { Bad $p }
    Fix 'Double-click SETUP.bat to fix this (it keeps everything that is already configured).'
    exit 1
}

# ------------------------------------------------------------------ already running?
$owned = @(Get-OwnedProcesses)
$backendOwned = @($owned | Where-Object { $_.name -eq 'backend' }).Count -gt 0
$frontendOwned = @($owned | Where-Object { $_.name -eq 'frontend' }).Count -gt 0
if ($backendOwned -and $frontendOwned -and (Get-HttpStatus "http://127.0.0.1:$($script:FrontendPort)/api/health").Status -eq 200) {
    Ok 'HASF is already running. Opening it again.'
    if (-not $NoBrowser) { Start-Process $script:AppUrl }
    Say "  Address: $script:AppUrl     (STOP_HASF.bat stops it)"
    exit 0
}
# a half-started earlier run: stop only our own leftovers, then start cleanly
foreach ($o in $owned) { Info "Stopping a leftover HASF $($o.name) process from an earlier start."; Stop-OwnedTree $o }
Save-State @()
Start-Sleep -Milliseconds 500

# ------------------------------------------------------------------ ports
$blocked = $false
foreach ($port in @($script:BackendPort, $script:FrontendPort)) {
    $owner = Get-PortOwner $port
    if ($owner) {
        $blocked = $true
        Bad "Port $port is already used by '$($owner.Name)' (process $($owner.Pid))."
        if ($port -eq $script:BackendPort) { Fix 'Close that program, or restart the computer. (The frontend proxy expects the backend on port 8000.)' }
        else { Fix 'Close that program (often another Vite/npm window from a different project), then start HASF again.' }
        Fix 'HASF never closes programs it did not start itself.'
    }
}
if ($blocked) { exit 1 }

# ------------------------------------------------------------------ Ollama (optional for login and non-AI pages)
Title 'AI model service (Ollama)'
$models = Get-OllamaModels
if ($null -ne $models) {
    Ok 'Ollama is already running (left untouched).'
} else {
    $ollama = Find-Ollama
    if ($ollama) {
        $p = Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden -PassThru
        Register-Process 'ollama' $p
        for ($i = 0; $i -lt 20 -and $null -eq $models; $i++) { Start-Sleep -Seconds 1; $models = Get-OllamaModels }
        if ($null -ne $models) { Ok 'Ollama started.' } else { Warn 'Ollama did not answer yet; the AI assistant may be unavailable for a minute.' }
    } else {
        Warn 'Ollama is not installed. Login and non-AI pages work; the AI assistant will say it is unavailable (SETUP.bat can install it).'
    }
}
if ($null -ne $models -and -not ($models -contains $script:Model)) { Warn "The AI model $($script:Model) is not downloaded. Run: ollama pull $($script:Model)" }

# ------------------------------------------------------------------ backend
Title 'Backend'
# child processes inherit these (only differ from the defaults when custom ports were requested)
$env:HASF_BACKEND_PORT = "$($script:BackendPort)"
if ($script:FrontendPort -ne 5173) { $env:FRONTEND_URL = $script:AppUrl }
$backendLog = New-LogFile 'backend.log'
$backendErr = New-LogFile 'backend.error.log'
$backend = Start-Process -FilePath $script:VenvPython -WorkingDirectory $script:BackendDir -WindowStyle Hidden -PassThru `
    -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$($script:BackendPort)") `
    -RedirectStandardOutput $backendLog -RedirectStandardError $backendErr
Register-Process 'backend' $backend
Info 'Waiting for the backend (the first start loads the AI safety rules and can take up to a minute) ...'
$health = Wait-HttpAnswer "http://127.0.0.1:$($script:BackendPort)/api/health" 180 { $backend.Refresh(); $backend.HasExited }
if (-not $health) {
    if ($backend.HasExited) { Bad 'The backend stopped while starting.' } else { Bad 'The backend did not answer within 3 minutes.' }
    Show-LogTail $backendErr 12
    Fix "Full logs: $backendErr"
    Fix 'Run CHECK_SETUP.bat for a step-by-step diagnosis.'
    foreach ($o in @(Get-OwnedProcesses)) { Stop-OwnedTree $o }
    Save-State @()
    exit 1
}
Ok "Backend is running on port $($script:BackendPort)."
$supabaseOk = ($health.Status -eq 200)
if ($supabaseOk) { Ok 'The backend can reach Supabase.' }
else {
    Warn "The backend is running but its Supabase check failed (HTTP $($health.Status)). Login will not work until this is fixed."
    Fix 'Run CHECK_SETUP.bat: it shows whether the URL, the keys or your internet connection is the problem.'
}

# ------------------------------------------------------------------ frontend
Title 'Frontend'
$frontendLog = New-LogFile 'frontend.log'
$frontendErr = New-LogFile 'frontend.error.log'
$frontend = Start-Process -FilePath $node.Exe -WorkingDirectory $script:FrontendDir -WindowStyle Hidden -PassThru `
    -ArgumentList @("`"$viteJs`"", '--host', 'localhost', '--port', "$($script:FrontendPort)", '--strictPort') `
    -RedirectStandardOutput $frontendLog -RedirectStandardError $frontendErr
Register-Process 'frontend' $frontend
$upF = Wait-Http "http://localhost:$($script:FrontendPort)/" 90 { $frontend.Refresh(); $frontend.HasExited }
if (-not $upF) {
    Bad 'The frontend did not start.'
    Show-LogTail $frontendErr 8; Show-LogTail $frontendLog 8
    Fix "Full logs: $frontendLog"
    foreach ($o in @(Get-OwnedProcesses)) { Stop-OwnedTree $o }
    Save-State @()
    exit 1
}
Ok "Frontend ready on port $($script:FrontendPort)."

# the browser talks to the frontend only; /api is proxied to the backend (same origin, no CORS needed)
$proxy = Get-HttpStatus "http://localhost:$($script:FrontendPort)/api/health" -TimeoutSec 10
$proxyReachesBackend = ($proxy.Status -eq 200) -or ((-not $supabaseOk) -and $proxy.Status -eq $health.Status)
if (-not $proxyReachesBackend) {
    Bad "The frontend cannot reach the backend through its /api proxy (answer: $($proxy.Status))."
    Fix 'Run CHECK_SETUP.bat. Most often a firewall or security program blocks local connections.'
    foreach ($o in @(Get-OwnedProcesses)) { Stop-OwnedTree $o }
    Save-State @()
    exit 1
}
Ok 'The /api proxy works.'

Title 'HASF is running'
Say "  Address : $script:AppUrl"
Say "  Logs    : $script:LogDir"
Say '  Stop    : double-click STOP_HASF.bat'
if (-not $NoBrowser) { Start-Process $script:AppUrl }
exit 0
