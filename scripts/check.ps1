# Read-only diagnosis of an HASF installation. Prints names and results only; secrets are never shown.
. (Join-Path $PSScriptRoot 'common.ps1')
$script:fails = 0; $script:warns = 0
function Fail { param([string]$m, [string]$fix) $script:fails++; Bad $m; if ($fix) { Fix $fix } }
function Soft { param([string]$m, [string]$fix) $script:warns++; Warn $m; if ($fix) { Fix $fix } }

Title '1. Tools'
$py = Find-Python
if ($py -and -not $py.ContainsKey('Unsupported')) { Ok "Python $($py.Version)" }
elseif ($py) { Fail "Python $($py.Version) is not supported (3.11 or 3.12 needed)." 'Install Python 3.12 and run SETUP.bat.' }
else { Fail 'Python was not found.' 'Run SETUP.bat (it can install Python).' }
$node = Find-Node
if ($node -and $node.Major -ge 20 -and (Find-Npm)) { Ok "Node.js $($node.Version) and npm" }
elseif ($node) { Fail "Node.js $($node.Version) is too old or npm is missing (20+ needed)." 'Install Node.js LTS and run SETUP.bat.' }
else { Fail 'Node.js was not found.' 'Run SETUP.bat (it can install Node.js).' }

Title '2. Installation'
if (Test-Path -LiteralPath $script:VenvPython) {
    Ok 'Backend virtual environment exists.'
    & $script:VenvPython -c 'import fastapi, uvicorn, httpx, dotenv, nemoguardrails' 2>$null
    if ($LASTEXITCODE -eq 0) { Ok 'Backend dependencies import correctly.' } else { Fail 'Backend dependencies are missing or broken.' 'Run SETUP.bat (or UPDATE_HASF.bat).' }
} else { Fail 'Backend virtual environment is missing.' 'Run SETUP.bat.' }
if (Test-Path -LiteralPath (Join-Path $script:FrontendDir 'node_modules\vite\bin\vite.js')) { Ok 'Frontend dependencies are installed.' } else { Fail 'Frontend dependencies are missing.' 'Run SETUP.bat.' }

Title '3. Configuration (values are never shown)'
$beProblems = @(Get-EnvProblems (Join-Path $script:BackendDir '.env') $script:BackendEnv)
$feProblems = @(Get-EnvProblems (Join-Path $script:FrontendDir '.env') $script:FrontendEnv)
if ($beProblems.Count -eq 0) { Ok 'backend\.env is complete.' } else { foreach ($p in $beProblems) { Fail "backend\.env: $p" 'Run SETUP.bat; it asks only for what is missing.' } }
if ($feProblems.Count -eq 0) { Ok 'frontend\.env is complete.' } else { foreach ($p in $feProblems) { Fail "frontend\.env: $p" 'Run SETUP.bat; it asks only for what is missing.' } }
$be = Read-EnvFile (Join-Path $script:BackendDir '.env'); $fe = Read-EnvFile (Join-Path $script:FrontendDir '.env')
$old = @('HASF_CHAT_HISTORY_ENABLED', 'HASF_SERVICE_REQUESTS_ENABLED', 'HASF_APPOINTMENTS_ENABLED', 'HASF_PHYSICIAN_MODULE_ENABLED') | Where-Object { $be.ContainsKey($_) }
$oldF = @('VITE_SERVICE_REQUESTS_ENABLED', 'VITE_APPOINTMENTS_ENABLED', 'VITE_PHYSICIAN_MODULE_ENABLED') | Where-Object { $fe.ContainsKey($_) }
if ($old -or $oldF) { Soft 'Old feature-flag settings are present in your .env files. They are ignored; you can delete those lines.' }
if ($fe.ContainsKey('VITE_API_BASE_URL') -and $fe['VITE_API_BASE_URL'] -ne '/api') { Soft 'VITE_API_BASE_URL is not /api, so the browser calls the backend directly.' 'Set VITE_API_BASE_URL=/api (same-origin proxy) unless you know you need CORS.' }
$beUrl = if ($be.ContainsKey('SUPABASE_URL')) { $be['SUPABASE_URL'].TrimEnd('/') } else { '' }
$feUrl = if ($fe.ContainsKey('VITE_SUPABASE_URL')) { $fe['VITE_SUPABASE_URL'].TrimEnd('/') } else { '' }
if ($beUrl -and $feUrl -and $beUrl -ne $feUrl) { Fail 'SUPABASE_URL (backend) and VITE_SUPABASE_URL (frontend) point to different projects.' 'Use the same project URL in both files.' }

Title '4. Supabase connectivity (read-only requests)'
if ($feProblems.Count -eq 0 -and $feUrl) {
    $r = Get-HttpStatus "$feUrl/auth/v1/health" @{ apikey = $fe['VITE_SUPABASE_PUBLISHABLE_KEY'] }
    if ($r.Status -eq 200) { Ok 'Supabase sign-in service answers; the publishable key is accepted.' }
    elseif ($r.Status -in 401, 403) { Fail "Supabase rejected the publishable key (HTTP $($r.Status))." 'Copy VITE_SUPABASE_PUBLISHABLE_KEY / SUPABASE_KEY again from the project owner (whole key, one line).' }
    elseif ($r.Status -eq 404) { Fail 'Supabase answered 404: the URL is not a Supabase project root.' 'Use https://<project>.supabase.co without any extra path.' }
    elseif ($r.Status -eq 0) { Fail 'Cannot reach Supabase.' 'Check your internet connection / VPN / firewall and that VITE_SUPABASE_URL is spelled correctly (no typo in the project id).' }
    else { Soft "Supabase answered HTTP $($r.Status)." }
} else { Info 'Skipped (frontend configuration incomplete).' }
if ($beProblems.Count -eq 0 -and $beUrl) {
    $key = $be['SUPABASE_SERVICE_ROLE_KEY']
    $r = Get-HttpStatus "$beUrl/rest/v1/" @{ apikey = $key; Authorization = "Bearer $key" }
    if ($r.Status -eq 200) { Ok 'The backend service-role key is accepted by the database API.' }
    elseif ($r.Status -in 401, 403) { Fail "The database API rejected SUPABASE_SERVICE_ROLE_KEY (HTTP $($r.Status))." 'Ask the project owner for the current service-role key, then delete that line in backend\.env and run SETUP.bat.' }
    elseif ($r.Status -eq 0) { Soft 'Cannot reach the database API from the backend settings.' 'Check SUPABASE_URL and your connection.' }
    else { Soft "Database API answered HTTP $($r.Status)." }
}

Title '5. Local AI (Ollama)'
$models = Get-OllamaModels
if ($null -ne $models) {
    Ok 'Ollama is running.'
    if ($models -contains $script:Model) { Ok "Model $($script:Model) is installed." } else { Soft "Model $($script:Model) is not installed (the AI assistant will not answer)." "Run: ollama pull $($script:Model)" }
} elseif (Find-Ollama) { Soft 'Ollama is installed but not running.' 'START_HASF.bat starts it. Login and non-AI pages work without it.' }
else { Soft 'Ollama is not installed.' 'Optional: run SETUP.bat to install it. Login and non-AI pages work without it.' }

Title '6. Running application'
$running = @(Get-OwnedProcesses)
foreach ($port in @($script:BackendPort, $script:FrontendPort)) {
    $o = Get-PortOwner $port
    if ($o) {
        $mine = $false
        foreach ($e in $running) { if ([int]$e.pid -eq $o.Pid) { $mine = $true } }
        if (-not $mine) {
            # a child of one of our processes (for example uvicorn workers) also counts as ours
            $parent = (Get-CimInstance Win32_Process -Filter "ProcessId=$($o.Pid)" -ErrorAction SilentlyContinue).ParentProcessId
            foreach ($e in $running) { if ($parent -and [int]$e.pid -eq [int]$parent) { $mine = $true } }
        }
        if (-not $mine) { Fail "Port $port is used by '$($o.Name)' (process $($o.Pid)), not by HASF." 'Close that program, then start HASF again.' }
    }
}
$h = Get-HttpStatus "http://127.0.0.1:$($script:BackendPort)/api/health" @{} 'GET' 4
if ($h.Status -gt 0) {
    if ($h.Status -eq 200) { Ok 'Backend API answers and reaches Supabase (/api/health).' }
    else { Fail "The backend runs, but its own Supabase check fails (HTTP $($h.Status)); login cannot work." 'See section 4 above for the cause (URL, key or internet), fix backend\.env, then STOP_HASF.bat and START_HASF.bat.' }
    $c = Get-HttpStatus "http://127.0.0.1:$($script:BackendPort)/api/health" @{ Origin = $script:AppUrl; 'Access-Control-Request-Method' = 'GET' } 'OPTIONS' 5
    $allow = ''
    if ($c.Headers -and $c.Headers['Access-Control-Allow-Origin']) { $allow = [string]$c.Headers['Access-Control-Allow-Origin'] }
    if ($allow -eq $script:AppUrl) { Ok "CORS allows $($script:AppUrl)." }
    else { Soft "The backend does not allow the origin $($script:AppUrl) (CORS)." 'Only matters if the browser calls the backend directly. Set FRONTEND_URL=http://localhost:5173 in backend\.env or keep VITE_API_BASE_URL=/api.' }
    $p = Get-HttpStatus "http://localhost:$($script:FrontendPort)/api/health" @{} 'GET' 6
    if ($p.Status -eq $h.Status) { Ok 'Frontend proxy reaches the backend.' }
    elseif ($p.Status -eq 0) { Fail 'The frontend is not running.' 'Use START_HASF.bat.' }
    else { Fail "Frontend proxy answered HTTP $($p.Status): it cannot reach the backend." 'The backend must listen on port 8000; check for a firewall or security program blocking localhost.' }
} elseif ($running.Count -gt 0) { Fail 'HASF was started but the backend does not answer.' 'See logs\backend.error.log, then run STOP_HASF.bat and START_HASF.bat.' }
else { Info 'HASF is not running (start it with START_HASF.bat). The backend and frontend checks were skipped.' }

Title 'Result'
if ($script:fails -eq 0) { Ok "No problems found ($($script:warns) note(s))."; exit 0 }
Bad "$($script:fails) problem(s) found. Fix the items marked FAIL above, then run CHECK_SETUP.bat again."
exit 1
