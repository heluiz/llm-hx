# Samples only the owned process and NVIDIA; no command lines or user files.
param([Parameter(Mandatory=$true)][int]$TargetPid,[int]$OwnerPid)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$target = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
if (-not $target) { exit }
$null=$target.Handle
$owner=$null
if($OwnerPid -gt 0){
    $owner=Get-Process -Id $OwnerPid -ErrorAction SilentlyContinue
    if(-not $owner){exit}
    $null=$owner.Handle
    $targetInfo=Get-CimInstance Win32_Process -Filter "ProcessId=$TargetPid"
    if($targetInfo.ParentProcessId -ne $OwnerPid){exit}
}
while ($true) {
    if($owner -and $owner.HasExited){break}
    if($target.HasExited){break}
    $target.Refresh()
    $sample = @{ at=(Get-Date).ToUniversalTime().ToString('o'); processRamMiB=[math]::Round($target.WorkingSet64 / 1MB); gpuUsedMiB=$null; freeRamMiB=$null }
    try { $sample.freeRamMiB = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024) } catch {}
    try {
        $gpuLine = @(& nvidia-smi.exe --query-gpu=memory.used --format=csv,noheader,nounits 2>$null)
        if ($LASTEXITCODE -eq 0 -and $gpuLine.Count -gt 0) { $sample.gpuUsedMiB=[double]$gpuLine[0] }
    } catch {}
    $sample | ConvertTo-Json -Compress
    Start-Sleep -Seconds 1
}
