# Shared helpers for the HASF launcher scripts (Windows PowerShell 5.1 compatible).
# Nothing here ever prints or logs a secret value: environment values are only tested, never echoed.

Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'

$script:Root         = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script:BackendDir   = Join-Path $script:Root 'backend'
$script:FrontendDir  = Join-Path $script:Root 'frontend'
$script:StateDir     = Join-Path $script:Root '.hasf'
$script:StateFile    = Join-Path $script:StateDir 'processes.json'
$script:LogDir       = Join-Path $script:Root 'logs'
$script:VenvPython   = Join-Path $script:BackendDir '.venv\Scripts\python.exe'
# Ports can be overridden (HASF_BACKEND_PORT / HASF_FRONTEND_PORT) when 8000 or 5173 belong to another program.
$script:BackendPort  = $(if ($env:HASF_BACKEND_PORT -match '^\d{2,5}$') { [int]$env:HASF_BACKEND_PORT } else { 8000 })
$script:FrontendPort = $(if ($env:HASF_FRONTEND_PORT -match '^\d{2,5}$') { [int]$env:HASF_FRONTEND_PORT } else { 5173 })
$script:OllamaUrl    = 'http://127.0.0.1:11434'
$script:Model        = 'qwen2.5:3b'
$script:AppUrl       = "http://localhost:$($script:FrontendPort)"
$script:Unattended   = ($env:HASF_UNATTENDED -eq '1')

# Required settings. Secret = typed without echo during setup.
$script:BackendEnv = @(
    @{ Key = 'SUPABASE_URL';              Secret = $false; Hint = 'the project URL, e.g. https://abcd1234.supabase.co' },
    @{ Key = 'SUPABASE_KEY';              Secret = $true;  Hint = 'the publishable (anon) key' },
    @{ Key = 'SUPABASE_SERVICE_ROLE_KEY'; Secret = $true;  Hint = 'the service-role key (server only; ask the project owner)' }
)
$script:FrontendEnv = @(
    @{ Key = 'VITE_SUPABASE_URL';             Secret = $false; Hint = 'the same project URL as the backend' },
    @{ Key = 'VITE_SUPABASE_PUBLISHABLE_KEY'; Secret = $true;  Hint = 'the same publishable (anon) key' }
)

# ---------------------------------------------------------------- output
function Say   { param([string]$m) Write-Host $m }
function Ok    { param([string]$m) Write-Host "  [ OK ] $m" -ForegroundColor Green }
function Warn  { param([string]$m) Write-Host "  [WARN] $m" -ForegroundColor Yellow }
function Bad   { param([string]$m) Write-Host "  [FAIL] $m" -ForegroundColor Red }
function Info  { param([string]$m) Write-Host "  [ .. ] $m" -ForegroundColor Cyan }
function Title { param([string]$m) Write-Host ""; Write-Host "== $m" -ForegroundColor White }
function Fix   { param([string]$m) Write-Host "         -> $m" -ForegroundColor Gray }

function Hide-Secrets {
    # Last line of defence for log excerpts shown on screen: tokens and long key-like strings are masked.
    param([string]$Text)
    if (-not $Text) { return $Text }
    $t = [regex]::Replace($Text, 'eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}', '<token hidden>')
    $t = [regex]::Replace($t, '(sb_(?:publishable|secret)_)[A-Za-z0-9_\-]+', '$1<hidden>')
    $t = [regex]::Replace($t, '(?i)(apikey|authorization|bearer|secret|password|service_role_key)(["'':= ]+)[A-Za-z0-9._\-]{20,}', '$1$2<hidden>')
    return $t
}

function Show-LogTail {
    param([string]$Path, [int]$Lines = 12)
    if (Test-Path -LiteralPath $Path) {
        Say "         last lines of $(Split-Path $Path -Leaf):"
        Get-Content -LiteralPath $Path -Tail $Lines -ErrorAction SilentlyContinue | ForEach-Object { Say ("           " + (Hide-Secrets $_)) }
    }
}

function Ask-YesNo {
    param([string]$Question, [bool]$Default = $true)
    if ($script:Unattended) { return $false }
    $suffix = if ($Default) { '[Y/n]' } else { '[y/N]' }
    $a = Read-Host "$Question $suffix"
    if ([string]::IsNullOrWhiteSpace($a)) { return $Default }
    return ($a.Trim().ToLower() -in @('y', 'yes', 'j', 'ja'))
}

# ---------------------------------------------------------------- tools
function Update-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machine;$user"
}

function Get-ToolVersion {
    param([string]$Exe, [string[]]$Arguments)
    try { $v = & $Exe @Arguments 2>$null; return (($v | Select-Object -First 1) -as [string]).Trim() } catch { return $null }
}

function Find-Python {
    # Returns @{ Exe; Version } for Python 3.11 or 3.12 (the versions the backend dependencies are tested with), or $null.
    $found = $null
    foreach ($spec in @(@('py', '-3.12'), @('py', '-3.11'), @('python', ''), @('python3', ''))) {
        $cmd = Get-Command $spec[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $arguments = @(); if ($spec[1]) { $arguments += $spec[1] }
        $arguments += @('-c', 'import sys;print(sys.executable+chr(124)+str(sys.version_info[0])+chr(46)+str(sys.version_info[1]))')
        try { $out = (& $cmd.Source @arguments 2>$null | Select-Object -First 1) } catch { continue }
        if (-not $out -or $out -notmatch '\|') { continue }
        $exe, $ver = $out.Trim().Split('|')
        if ($exe -like '*WindowsApps*' -and -not (Test-Path -LiteralPath $exe)) { continue }
        if ($ver -in @('3.11', '3.12')) { return @{ Exe = $exe; Version = $ver } }
        if (-not $found) { $found = @{ Exe = $exe; Version = $ver; Unsupported = $true } }
    }
    return $found
}

function Find-Node {
    $cmd = Get-Command node -ErrorAction SilentlyContinue
    if (-not $cmd) { return $null }
    $v = Get-ToolVersion $cmd.Source @('--version')
    if (-not $v) { return $null }
    $major = [int](($v -replace '^v', '').Split('.')[0])
    return @{ Exe = $cmd.Source; Version = $v; Major = $major }
}

function Find-Npm {
    $cmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $cmd) { $cmd = Get-Command npm -ErrorAction SilentlyContinue }
    if ($cmd) { return $cmd.Source }
    return $null
}

function Find-Ollama {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $default = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path -LiteralPath $default) { return $default }
    return $null
}

function Install-Prerequisite {
    # Offers a winget install (with the user's consent). Returns $true when the install command succeeded.
    param([string]$Name, [string]$WingetId, [string]$DownloadUrl)
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget -and (Ask-YesNo "$Name is missing. Install it now with Windows Package Manager (winget)?")) {
        & $winget.Source install -e --id $WingetId --accept-package-agreements --accept-source-agreements
        Update-SessionPath
        return ($LASTEXITCODE -eq 0)
    }
    Warn "$Name is not installed."
    Fix "Download it from $DownloadUrl, install it, then run SETUP.bat again."
    if (-not $script:Unattended -and (Ask-YesNo "Open the download page for $Name now?" $false)) { Start-Process $DownloadUrl }
    return $false
}

# ---------------------------------------------------------------- environment files (values are never printed)
function Read-EnvFile {
    param([string]$Path)
    $map = @{}
    if (-not (Test-Path -LiteralPath $Path)) { return $map }
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $v = $Matches[2]
            if ($v.Length -ge 2 -and (($v.StartsWith('"') -and $v.EndsWith('"')) -or ($v.StartsWith("'") -and $v.EndsWith("'")))) { $v = $v.Substring(1, $v.Length - 2) }
            $map[$Matches[1]] = $v
        }
    }
    return $map
}

function Test-Placeholder {
    param([string]$Value)
    if ([string]::IsNullOrWhiteSpace($Value)) { return $true }
    return ($Value -match '^(your[-_ ]|<|changeme|todo|xxx)' -or $Value -match 'your-project-ref|your-service-role-key|your-publishable|your-anon')
}

function Set-EnvValue {
    # Replaces KEY=... in place (keeps every other line) or appends it. Never echoes the value.
    param([string]$Path, [string]$Key, [string]$Value)
    $lines = @(); if (Test-Path -LiteralPath $Path) { $lines = @(Get-Content -LiteralPath $Path -Encoding UTF8) }
    $done = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s*$([regex]::Escape($Key))\s*=") { $lines[$i] = "$Key=$Value"; $done = $true; break }
    }
    if (-not $done) { $lines += "$Key=$Value" }
    [System.IO.File]::WriteAllLines($Path, $lines, (New-Object System.Text.UTF8Encoding($false)))
}

function Test-EnvValueShape {
    # Returns an error text for an obviously wrong value (never includes the value), or $null.
    param([string]$Key, [string]$Value)
    if ($Key -like '*URL') {
        if ($Value -notmatch '^https?://[^/\s]+') { return "$Key must start with https:// (copy it from Supabase: Project Settings > API)." }
        if ($Value.TrimEnd('/') -match '/(rest|auth)/v1$') { return "$Key must be the project root URL, without /rest/v1 or /auth/v1." }
        if ($Value -match '\s') { return "$Key must not contain spaces." }
    } else {
        if ($Value -match '\s') { return "$Key must not contain spaces or line breaks (paste the whole key on one line)." }
        if ($Value.Length -lt 20) { return "$Key looks too short to be a Supabase key." }
    }
    return $null
}

function Get-EnvProblems {
    # Missing or placeholder required keys for one file. Names only.
    param([string]$Path, $Spec)
    $problems = @()
    if (-not (Test-Path -LiteralPath $Path)) { return @("file $(Split-Path (Split-Path $Path) -Leaf)\.env is missing") }
    $values = Read-EnvFile $Path
    foreach ($item in $Spec) {
        $v = if ($values.ContainsKey($item.Key)) { $values[$item.Key] } else { '' }
        if (Test-Placeholder $v) { $problems += "$($item.Key) is not set" }
        else {
            $shape = Test-EnvValueShape $item.Key $v
            if ($shape) { $problems += $shape }
        }
    }
    return $problems
}

# ---------------------------------------------------------------- network and ports
function Get-HttpStatus {
    # Status code, or 0 when nothing answered (connection refused, DNS, timeout). Never throws.
    param([string]$Url, [hashtable]$Headers = @{}, [string]$Method = 'GET', [int]$TimeoutSec = 8)
    try {
        $r = Invoke-WebRequest -Uri $Url -Method $Method -Headers $Headers -UseBasicParsing -TimeoutSec $TimeoutSec
        return @{ Status = [int]$r.StatusCode; Headers = $r.Headers; Body = $r.Content }
    } catch {
        $resp = $null
        if ($_.Exception.PSObject.Properties.Name -contains 'Response') { $resp = $_.Exception.Response }
        if ($resp) { return @{ Status = [int]$resp.StatusCode; Headers = $resp.Headers; Body = '' } }
        return @{ Status = 0; Headers = @{}; Body = ''; Error = $_.Exception.Message }
    }
}

function Wait-Http {
    param([string]$Url, [int]$Seconds, [scriptblock]$Abort = $null)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $r = Get-HttpStatus -Url $Url -TimeoutSec 3
        if ($r.Status -ge 200 -and $r.Status -lt 400) { return $true }
        if ($Abort -and (& $Abort)) { return $false }
        Start-Sleep -Milliseconds 700
    }
    return $false
}

function Wait-HttpAnswer {
    # Waits until the server answers with ANY HTTP status (even an error): the process is up.
    param([string]$Url, [int]$Seconds, [scriptblock]$Abort = $null)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $r = Get-HttpStatus -Url $Url -TimeoutSec 5
        if ($r.Status -gt 0) { return $r }
        if ($Abort -and (& $Abort)) { return $null }
        Start-Sleep -Milliseconds 700
    }
    return $null
}

function Get-PortOwner {
    param([int]$Port)
    $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $c) { return $null }
    $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
    return @{ Pid = [int]$c.OwningProcess; Name = $(if ($p) { $p.ProcessName } else { 'unknown' }) }
}

# ---------------------------------------------------------------- processes owned by this launcher
function New-LogFile {
    param([string]$Name)
    New-Item -ItemType Directory -Force -Path $script:LogDir | Out-Null
    $path = Join-Path $script:LogDir $Name
    if (Test-Path -LiteralPath $path) { Move-Item -LiteralPath $path -Destination ($path -replace '\.log$', '.previous.log') -Force -ErrorAction SilentlyContinue }
    return $path
}

function Get-State {
    if (-not (Test-Path -LiteralPath $script:StateFile)) { return @() }
    # One JSON object per line (robust in Windows PowerShell 5.1, which mangles JSON arrays of objects).
    $entries = @()
    try {
        foreach ($line in Get-Content -LiteralPath $script:StateFile -Encoding UTF8) {
            if ([string]::IsNullOrWhiteSpace($line)) { continue }
            $o = ConvertFrom-Json $line
            if ($o -and $o.PSObject.Properties['pid'] -and $o.PSObject.Properties['name']) {
                $entries += [pscustomobject]@{ name = [string]$o.name; pid = [int]$o.pid; started = [string]$o.started; root = [string]$o.root }
            }
        }
    } catch { }
    return $entries
}

function Save-State {
    param($Entries)
    New-Item -ItemType Directory -Force -Path $script:StateDir | Out-Null
    $list = @($Entries)
    if ($list.Count -eq 0) { Remove-Item -LiteralPath $script:StateFile -Force -ErrorAction SilentlyContinue; return }
    $lines = @()
    foreach ($e in $list) { $lines += (ConvertTo-Json -Compress -InputObject ([pscustomobject]@{ name = [string]$e.name; pid = [int]$e.pid; started = [string]$e.started; root = [string]$e.root })) }
    Set-Content -LiteralPath $script:StateFile -Value $lines -Encoding UTF8
}

function Register-Process {
    param([string]$Name, $Process)
    $p = Get-Process -Id $Process.Id -ErrorAction Stop
    $entries = @(Get-State | Where-Object { $_.name -ne $Name })
    $entries += [pscustomobject]@{ name = $Name; pid = $p.Id; started = $p.StartTime.ToUniversalTime().ToString('o'); root = $script:Root }
    Save-State $entries
}

function Test-OwnedProcess {
    # True only if the PID is alive, started at the recorded moment and belongs to THIS repository folder.
    param($Entry)
    $p = Get-Process -Id ([int]$Entry.pid) -ErrorAction SilentlyContinue
    if (-not $p) { return $false }
    try { if ([math]::Abs(($p.StartTime.ToUniversalTime() - [datetime]::Parse($Entry.started).ToUniversalTime()).TotalSeconds) -gt 2) { return $false } } catch { return $false }
    return ($Entry.root -eq $script:Root)
}

function Get-OwnedProcesses {
    return @(Get-State | Where-Object { Test-OwnedProcess $_ })
}

function Stop-OwnedTree {
    param($Entry)
    & (Join-Path $env:SystemRoot 'System32\taskkill.exe') /PID ([int]$Entry.pid) /T /F 2>&1 | Out-Null
}

# ---------------------------------------------------------------- Ollama
function Get-OllamaModels {
    $r = Get-HttpStatus "$($script:OllamaUrl)/api/tags" -TimeoutSec 4
    if ($r.Status -ne 200) { return $null }
    try { return @((ConvertFrom-Json $r.Body).models | ForEach-Object { $_.name }) } catch { return @() }
}
