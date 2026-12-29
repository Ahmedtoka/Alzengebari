# Starts the runner hidden, once. Stop it with: .\stop.ps1
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (& (Join-Path $PSScriptRoot 'status.ps1') -Quiet) { 'Already running.'; exit 0 }
# Created through WMI so it keeps running after this window closes, with a clean environment.
$show = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = "`"$python`" -m alzengebari_runner.main"; CurrentDirectory = $PSScriptRoot; ProcessStartupInformation = $show }
if ($r.ReturnValue -ne 0) { throw "Could not start (code $($r.ReturnValue))" }
"Started. Log: $HOME\.alzengebari\runner.log"
