param([ValidateRange(1024,65535)][int]$Port,[ValidateRange(1,2147483647)][int]$OwnerPid,[double]$StartedMs)
$ErrorActionPreference='Stop'
try {
  $owner=Get-Process -Id $OwnerPid
  $actual=([DateTimeOffset]$owner.StartTime.ToUniversalTime()).ToUnixTimeMilliseconds()
  $listeners=@(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop | Where-Object {$_.LocalAddress -eq '127.0.0.1'})
  if([math]::Abs($actual-$StartedMs) -gt 2000 -or $listeners.Count -ne 1 -or $listeners[0].OwningProcess -ne $OwnerPid){throw 'Identity mismatch'}
  Write-Output '{"verified":true}'
} catch { Write-Error 'Panel identity unavailable'; exit 1 }
