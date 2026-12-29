# Stops only the runner, with the Claude it started.
$found = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object { $_.CommandLine -match '-m alzengebari_runner\.main' })
if (-not $found) { 'Not running.'; exit 0 }
foreach ($p in $found) { taskkill /T /F /PID $p.ProcessId 2>$null | Out-Null }
'Stopped.'
