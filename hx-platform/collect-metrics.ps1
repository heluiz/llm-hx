# Read-only collector, compatible with Windows PowerShell 5.1. No WSL startup.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$warnings = @()
$memory = $null
$cpu = $null
$gpu = @()
$listeners = @()
$distros = @()
try {
    $os = Get-CimInstance Win32_OperatingSystem
    $memory = @{ totalMiB = [math]::Round($os.TotalVisibleMemorySize / 1024); freeMiB = [math]::Round($os.FreePhysicalMemory / 1024) }
} catch { $warnings += 'RAM indisponivel' }
try {
    $loads = @(Get-CimInstance Win32_Processor | Where-Object { $null -ne $_.LoadPercentage } | Select-Object -ExpandProperty LoadPercentage)
    if ($loads.Count) { $cpu = [math]::Round(($loads | Measure-Object -Average).Average, 1) }
} catch { $warnings += 'CPU indisponivel' }
try {
    $rows = @(& nvidia-smi.exe --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits 2>$null)
    if ($LASTEXITCODE -ne 0) { throw 'GPU query failed' }
    foreach ($row in $rows) {
        $parts = $row -split ',\s*'
        if ($parts.Count -eq 4) {
            $gpu += @{ name=$parts[0]; totalMiB=[double]$parts[1]; usedMiB=[double]$parts[2]; utilization=[double]$parts[3] }
        }
    }
} catch { $warnings += 'GPU indisponivel' }
try {
    $listeners = @(Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object { $_.LocalPort -in @(8080,8090,8188,17493,8000,5432) } | Select-Object -ExpandProperty LocalPort -Unique)
} catch { $warnings += 'Portas indisponiveis' }
try {
    $env:WSL_UTF8 = '1'
    $distros = @(& wsl.exe --list --quiet 2>$null | ForEach-Object { ($_ -replace "`0", '').Trim() } | Where-Object { $_ })
    if ($LASTEXITCODE -ne 0) { throw 'WSL query failed' }
} catch { $warnings += 'WSL indisponivel' }
@{ collectedAt=(Get-Date).ToUniversalTime().ToString('o'); cpuPercent=$cpu; memory=$memory; gpu=$gpu; listeningPorts=$listeners; distros=$distros; warnings=$warnings } | ConvertTo-Json -Depth 5 -Compress
