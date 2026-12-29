# Keep the shared reservation while the original image/voice application runs.
param([Parameter(Mandatory=$true)][ValidateSet('image','voice')][string]$Application)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'gpu-lease.ps1')
$root='C:\LLM'
$reservation=$null
try {
    $reservation=Open-HxGpuLease $root ('legacy-'+$Application)
    $os=Get-CimInstance Win32_OperatingSystem
    if($os.FreePhysicalMemory/1024 -lt 8192){throw 'Preserve pelo menos 8 GiB de RAM livre antes de abrir imagem ou voz.'}
    $gpu=@(& nvidia-smi.exe --query-gpu=memory.used --format=csv,noheader,nounits 2>$null)
    if($LASTEXITCODE -ne 0 -or $gpu.Count -ne 1 -or [double]$gpu[0] -gt 512){throw 'GPU ocupada ou indisponivel. Feche a carga anterior.'}
    if($Application -eq 'image'){
        $folder=Join-Path $root 'Imagem\ComfyUI_windows_portable'
        $executable=Join-Path $folder 'python_embeded\python.exe'
        if(-not (Test-Path -LiteralPath $executable -PathType Leaf)){throw 'ComfyUI existente nao encontrado.'}
        Push-Location -LiteralPath $folder
        try{& $executable -s 'ComfyUI\main.py' --windows-standalone-build --output-directory (Join-Path $root 'Imagem\Resultados')}
        finally{Pop-Location}
        if($LASTEXITCODE -ne 0){throw 'ComfyUI encerrou com erro; confira a mensagem acima.'}
    } else {
        $executable=Join-Path $root 'Voz\models\voicebox.exe'
        if(-not (Test-Path -LiteralPath $executable -PathType Leaf)){throw 'Voicebox existente nao encontrado.'}
        $previousModels=$env:VOICEBOX_MODELS_DIR
        try{
            $env:VOICEBOX_MODELS_DIR=Join-Path $root 'Voz\models'
            $voice=Start-Process -FilePath $executable -WorkingDirectory (Split-Path $executable) -WindowStyle Normal -PassThru
            $voice.WaitForExit()
        } finally {$env:VOICEBOX_MODELS_DIR=$previousModels}
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
} finally {Close-HxGpuLease $reservation}
