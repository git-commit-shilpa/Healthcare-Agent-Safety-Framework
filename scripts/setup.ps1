# HASF one-time setup. Safe to run again: it only fills in what is missing and never overwrites existing settings.
param([switch]$Unattended, [switch]$SkipModel)
. (Join-Path $PSScriptRoot 'common.ps1')
if ($Unattended) { $script:Unattended = $true }
$failed = $false

Title 'HASF setup'
Say "Folder: $script:Root"
if (-not (Test-Path -LiteralPath $script:BackendDir) -or -not (Test-Path -LiteralPath $script:FrontendDir)) {
    Bad 'This does not look like the HASF folder (backend and frontend are missing).'
    Fix 'Extract the whole ZIP (or clone the repository) and run SETUP.bat from inside that folder.'
    exit 1
}
if ($script:Root -like '*\Temp\*' -and $script:Root -like '*.zip*') {
    Warn 'The folder looks like it is still inside a ZIP file. Extract it first (right-click > Extract All).'
}
if (Get-ChildItem -LiteralPath $script:Root -Filter '.git' -Force -ErrorAction SilentlyContinue) { Info 'Git clone detected.' } else { Info 'ZIP download detected (no .git folder). That is fine.' }
if (@(Get-OwnedProcesses).Count -gt 0) { Warn 'HASF is running. Run STOP_HASF.bat first if setup reports locked files.' }

# ------------------------------------------------------------------ prerequisites
Title '1/6  Prerequisites'
$py = Find-Python
if (-not $py -or $py.ContainsKey('Unsupported')) {
    if ($py) { Warn "Python $($py.Version) found, but HASF needs Python 3.11 or 3.12 (the AI libraries do not support newer versions yet)." }
    if (Install-Prerequisite 'Python 3.12' 'Python.Python.3.12' 'https://www.python.org/downloads/release/python-3129/') { $py = Find-Python }
}
if ($py -and -not $py.ContainsKey('Unsupported')) { Ok "Python $($py.Version)" } else { Bad 'Python 3.11 or 3.12 is required.'; Fix 'Install it (tick "Add python.exe to PATH"), close this window and run SETUP.bat again.'; $failed = $true }

$node = Find-Node
if (-not $node -or $node.Major -lt 20) {
    if ($node) { Warn "Node.js $($node.Version) is too old (20 or newer is required)." }
    if (Install-Prerequisite 'Node.js LTS' 'OpenJS.NodeJS.LTS' 'https://nodejs.org/en/download') { $node = Find-Node }
}
$npm = Find-Npm
if ($node -and $node.Major -ge 20 -and $npm) { Ok "Node.js $($node.Version) and npm" } else { Bad 'Node.js 20 or newer (with npm) is required.'; Fix 'Install Node.js LTS, close this window and run SETUP.bat again.'; $failed = $true }

$ollama = Find-Ollama
if (-not $ollama) { if (Install-Prerequisite 'Ollama (the local AI model runner)' 'Ollama.Ollama' 'https://ollama.com/download') { $ollama = Find-Ollama } }
if ($ollama) { Ok 'Ollama' } else { Warn 'Ollama is not installed. Login and all non-AI pages still work; the AI assistant will say it is unavailable.' }

if ($failed) { Say ''; Bad 'Setup stopped: install the missing items above and run SETUP.bat again.'; exit 1 }

# ------------------------------------------------------------------ backend
Title '2/6  Backend (Python virtual environment)'
if (-not (Test-Path -LiteralPath $script:VenvPython) -or -not (Get-ToolVersion $script:VenvPython @('--version'))) {
    Info 'Creating backend\.venv ...'
    if (Test-Path -LiteralPath (Join-Path $script:BackendDir '.venv')) { Remove-Item -LiteralPath (Join-Path $script:BackendDir '.venv') -Recurse -Force }
    & $py.Exe -m venv (Join-Path $script:BackendDir '.venv')
    if ($LASTEXITCODE -ne 0) { Bad 'Could not create the virtual environment.'; Fix 'Close editors that use backend\.venv, or delete that folder and run SETUP.bat again.'; exit 1 }
}
$reqFile = Join-Path $script:BackendDir 'requirements.txt'
$reqHash = (Get-FileHash -LiteralPath $reqFile -Algorithm SHA256).Hash
$stamp = Join-Path $script:StateDir 'requirements.sha256'
$upToDate = (Test-Path -LiteralPath $stamp) -and ((Get-Content -LiteralPath $stamp -Raw).Trim() -eq $reqHash)
if ($upToDate) { & $script:VenvPython -c 'import fastapi, uvicorn, httpx, nemoguardrails' 2>$null; $upToDate = ($LASTEXITCODE -eq 0) }
if ($upToDate) {
    Ok 'Backend dependencies already installed.'
} else {
    Info 'Installing backend dependencies (a few minutes the first time) ...'
    & $script:VenvPython -m pip install --disable-pip-version-check --quiet --upgrade pip
    & $script:VenvPython -m pip install --disable-pip-version-check --quiet -r $reqFile
    if ($LASTEXITCODE -ne 0) { Bad 'pip could not install the backend dependencies.'; Fix 'Check your internet connection (or proxy) and run SETUP.bat again; details are shown above.'; exit 1 }
    New-Item -ItemType Directory -Force -Path $script:StateDir | Out-Null
    Set-Content -LiteralPath $stamp -Value $reqHash -Encoding ASCII
    Ok 'Backend dependencies installed.'
}

# ------------------------------------------------------------------ frontend
Title '3/6  Frontend (npm ci)'
$lock = Join-Path $script:FrontendDir 'package-lock.json'
$lockHash = (Get-FileHash -LiteralPath $lock -Algorithm SHA256).Hash
$stampN = Join-Path $script:StateDir 'package-lock.sha256'
$viteJs = Join-Path $script:FrontendDir 'node_modules\vite\bin\vite.js'
$nUpToDate = (Test-Path -LiteralPath $viteJs) -and (Test-Path -LiteralPath $stampN) -and ((Get-Content -LiteralPath $stampN -Raw).Trim() -eq $lockHash)
if ($nUpToDate) {
    Ok 'Frontend dependencies already installed.'
} else {
    Info 'Installing frontend dependencies ...'
    Push-Location $script:FrontendDir
    try { & $npm ci --no-audit --no-fund } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $viteJs)) { Bad 'npm ci failed.'; Fix 'Check your internet connection and run SETUP.bat again. If it keeps failing, delete frontend\node_modules and retry.'; exit 1 }
    New-Item -ItemType Directory -Force -Path $script:StateDir | Out-Null
    Set-Content -LiteralPath $stampN -Value $lockHash -Encoding ASCII
    Ok 'Frontend dependencies installed.'
}

# ------------------------------------------------------------------ configuration
Title '4/6  Configuration (backend\.env and frontend\.env)'
Say '  Ask the project owner for the Supabase values. Existing values are never overwritten, secrets are typed hidden'
Say '  and are never printed or logged. Do NOT run any database migration: the shared database is already set up.'
$files = @(
    @{ Path = (Join-Path $script:BackendDir '.env');  Example = (Join-Path $script:BackendDir '.env.example');  Spec = $script:BackendEnv;  Label = 'backend\.env' },
    @{ Path = (Join-Path $script:FrontendDir '.env'); Example = (Join-Path $script:FrontendDir '.env.example'); Spec = $script:FrontendEnv; Label = 'frontend\.env' }
)
$configMissing = $false
foreach ($f in $files) {
    if (-not (Test-Path -LiteralPath $f.Path)) { Copy-Item -LiteralPath $f.Example -Destination $f.Path; Info "Created $($f.Label) from the example." }
    $values = Read-EnvFile $f.Path
    foreach ($item in $f.Spec) {
        $v = if ($values.ContainsKey($item.Key)) { $values[$item.Key] } else { '' }
        $shape = if (Test-Placeholder $v) { 'missing' } else { Test-EnvValueShape $item.Key $v }
        if (-not $shape) { Ok "$($f.Label): $($item.Key) is set"; continue }
        if ($shape -ne 'missing') { Warn "$($f.Label): $shape" }
        if ($script:Unattended) { Bad "$($f.Label): $($item.Key) needs a value."; $configMissing = $true; continue }
        $entered = ''
        for ($try = 0; $try -lt 3; $try++) {
            if ($item.Secret) {
                $secure = Read-Host "  $($item.Key) ($($item.Hint)) - input is hidden" -AsSecureString
                $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
                try { $entered = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
            } else {
                $entered = (Read-Host "  $($item.Key) ($($item.Hint))").Trim()
            }
            if (-not $entered) { break }
            $problem = Test-EnvValueShape $item.Key $entered
            if (-not $problem) { break }
            Warn $problem; $entered = ''
        }
        if ($entered) { Set-EnvValue $f.Path $item.Key $entered; Ok "$($f.Label): $($item.Key) saved" }
        else { Bad "$($f.Label): $($item.Key) was left empty."; $configMissing = $true }
        $entered = $null
    }
}
# The frontend must use the same-origin proxy (/api); never leave it pointing elsewhere by accident.
$fe = Read-EnvFile (Join-Path $script:FrontendDir '.env')
if (-not $fe.ContainsKey('VITE_API_BASE_URL') -or [string]::IsNullOrWhiteSpace($fe['VITE_API_BASE_URL'])) { Set-EnvValue (Join-Path $script:FrontendDir '.env') 'VITE_API_BASE_URL' '/api' }
elseif ($fe['VITE_API_BASE_URL'] -ne '/api') { Warn "frontend\.env: VITE_API_BASE_URL is not /api. A direct URL needs CORS to match FRONTEND_URL; the default /api is recommended." }
$be = Read-EnvFile (Join-Path $script:BackendDir '.env')
$beUrl = if ($be.ContainsKey('SUPABASE_URL')) { $be['SUPABASE_URL'].TrimEnd('/') } else { '' }
$feUrl = if ($fe.ContainsKey('VITE_SUPABASE_URL')) { $fe['VITE_SUPABASE_URL'].TrimEnd('/') } else { '' }
if ($beUrl -and $feUrl -and $beUrl -ne $feUrl) { Warn 'SUPABASE_URL (backend) and VITE_SUPABASE_URL (frontend) are different projects. Login will fail unless that is intended.' }
if ($configMissing) { Say ''; Bad 'Configuration is incomplete. Run SETUP.bat again after you receive the values (nothing already saved is lost).'; exit 1 }

# ------------------------------------------------------------------ AI model
Title '5/6  Local AI model'
if ($SkipModel) { Info 'Skipped (-SkipModel).' }
elseif (-not $ollama) { Warn 'Ollama is not installed: skipping. Install it later and run SETUP.bat again.' }
else {
    $models = Get-OllamaModels
    $started = $null
    if ($null -eq $models) {
        Info 'Starting Ollama briefly ...'
        $started = Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden -PassThru
        for ($i = 0; $i -lt 20 -and $null -eq $models; $i++) { Start-Sleep -Seconds 1; $models = Get-OllamaModels }
    }
    if ($null -eq $models) { Warn 'Ollama did not answer. Start the Ollama app once, then run SETUP.bat again.' }
    elseif ($models -contains $script:Model) { Ok "$($script:Model) is already installed." }
    elseif (Ask-YesNo "Download the AI model $($script:Model) now (about 2 GB, one time)?") {
        & $ollama pull $script:Model
        if ($LASTEXITCODE -eq 0) { Ok "$($script:Model) downloaded." } else { Warn 'The download failed. Run SETUP.bat again later; everything except the AI assistant works without it.' }
    } else { Warn "Skipped. Run: ollama pull $($script:Model) (the AI assistant needs it)." }
    if ($started -and -not $started.HasExited) { & (Join-Path $env:SystemRoot 'System32\taskkill.exe') /PID $started.Id /T /F 2>&1 | Out-Null }
}

# ------------------------------------------------------------------ finish
Title '6/6  Done'
Ok 'HASF is set up.'
Say ''
Say '  Next: double-click START_HASF.bat   (CHECK_SETUP.bat explains any problem, STOP_HASF.bat stops HASF)'
exit 0
