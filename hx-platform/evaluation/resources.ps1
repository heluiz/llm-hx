# Samples only the owned process and NVIDIA; no command lines or user files.
param([Parameter(Mandatory=$true)][int]$TargetPid)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
while ($true) {
    $target = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
    if (-not $target) { break }
    $sample = @{ at=(Get-Date).ToUniversalTime().ToString('o'); processRamMiB=[math]::Round($target.WorkingSet64 / 1MB); gpuUsedMiB=$null; freeRamMiB=$null }
    try { $sample.freeRamMiB = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024) } catch {}
    try {
        $gpuLine = @(& nvidia-smi.exe --query-gpu=memory.used --format=csv,noheader,nounits 2>$null)
        if ($LASTEXITCODE -eq 0 -and $gpuLine.Count -gt 0) { $sample.gpuUsedMiB=[double]$gpuLine[0] }
    } catch {}
    $sample | ConvertTo-Json -Compress
    Start-Sleep -Seconds 1
}
