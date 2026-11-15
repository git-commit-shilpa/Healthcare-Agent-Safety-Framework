# Stops only the processes this launcher started (checked by PID, start time and folder). Never touches anything else.
. (Join-Path $PSScriptRoot 'common.ps1')
Title 'Stopping HASF'
$entries = @(Get-State)
if ($entries.Count -eq 0) { Info 'HASF was not started by this launcher (nothing to stop).' }
foreach ($e in $entries) {
    if (Test-OwnedProcess $e) { Stop-OwnedTree $e; Ok "Stopped $($e.name) (process $($e.pid))." }
    else { Info "$($e.name) is no longer running (or the process id was reused by another program: left alone)." }
}
Save-State @()
foreach ($port in @($script:BackendPort, $script:FrontendPort)) {
    $o = Get-PortOwner $port
    if ($o) { Warn "Port $port is still used by '$($o.Name)' (process $($o.Pid)). HASF did not start it, so it was left running." }
}
if ($null -ne (Get-OllamaModels) -and -not ($entries | Where-Object { $_.name -eq 'ollama' })) { Info 'Ollama was already running before HASF and is left running.' }
exit 0
