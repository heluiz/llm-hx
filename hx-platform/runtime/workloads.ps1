# Only exact installed executable paths; never inspect arguments or stop applications.
function Get-HxExternalGpuWorkloads([string]$Root) {
    $expected=@(
        (Join-Path $Root 'Imagem\ComfyUI_windows_portable\python_embeded\python.exe'),
        (Join-Path $Root 'Voz\models\voicebox.exe'),
        (Join-Path $Root 'Voz\models\voicebox-server.exe'),
        (Join-Path $env:APPDATA 'sh.voicebox.app\backends\cuda\voicebox-server-cuda.exe')
    )
    @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='voicebox.exe' OR Name='voicebox-server.exe' OR Name='voicebox-server-cuda.exe'" -ErrorAction Stop | Where-Object { $_.ExecutablePath -and $expected -icontains $_.ExecutablePath })
}
