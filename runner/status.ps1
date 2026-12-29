# Lists the runner's own processes.
param([switch]$Quiet)
$found = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object { $_.CommandLine -match '-m alzengebari_runner\.main' })
if ($Quiet) { return $found.Count -gt 0 }
if ($found) { "Running (process $($found.ProcessId -join ', '))." } else { 'Not running.' }
