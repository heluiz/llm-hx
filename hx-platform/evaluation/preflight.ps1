# Refuse coexistence with legacy GPU workloads; never stops them.
param([string]$Root='C:\LLM')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
. (Join-Path $PSScriptRoot '..\runtime\workloads.ps1')
$os=Get-CimInstance Win32_OperatingSystem
$llama=@(Get-Process -Name llama-server,llama-bench -ErrorAction SilentlyContinue)
$gpuRows=@(& nvidia-smi.exe --query-gpu=memory.total,memory.used --format=csv,noheader,nounits 2>$null)
if ($LASTEXITCODE -ne 0 -or $gpuRows.Count -ne 1) { throw 'GPU indisponivel ou topologia nao suportada' }
$parts=$gpuRows[0] -split ',\s*'
@{ freeRamMiB=[math]::Round($os.FreePhysicalMemory/1024); gpuTotalMiB=[double]$parts[0]; gpuUsedMiB=[double]$parts[1]; existingLlamaProcesses=$llama.Count; externalGpuWorkloads=@(Get-HxExternalGpuWorkloads $Root).Count } | ConvertTo-Json -Compress
