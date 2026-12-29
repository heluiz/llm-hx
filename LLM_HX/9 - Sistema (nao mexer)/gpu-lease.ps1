# Um uso da placa de video por vez (texto, agente, imagem e voz): quem usa fica com o arquivo de trava aberto.
# O Windows solta o arquivo sozinho se o processo morrer. Compativel com Windows PowerShell 5.1, so ASCII.
$HxLockPath = Join-Path $env:LOCALAPPDATA 'LLM-HX\gpu.lock'
function Open-HxGpuLease([string]$Root, [string]$Purpose) {
    New-Item -ItemType Directory -Force -Path (Split-Path $HxLockPath) | Out-Null
    try { $stream = [IO.File]::Open($HxLockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
    catch [IO.IOException] {
        $who = ''
        try { $who = "$(Get-Content -LiteralPath "$HxLockPath.quem" -Raw)".Trim() } catch { }
        if (-not $who) { $who = 'outro programa do LLM-HX' }
        throw "A placa de video ja esta em uso por $who. Feche a janela dele e tente de novo."
    }
    # Um llama-server que sobrou de uma janela morta ainda ocupa a placa, mesmo com a trava solta.
    if (@(Get-Process -Name llama-server,llama-bench -ErrorAction SilentlyContinue).Count) {
        $stream.Dispose()
        throw 'Outro modelo ja esta carregado (llama-server). Feche a janela dele antes de abrir este.'
    }
    $names = @{ 'legacy-chat'='o chat de texto'; 'legacy-developer'='o servidor do agente'; 'legacy-image'='a imagem (ComfyUI)'; 'legacy-voice'='a voz (Voicebox)' }
    $who = $names[$Purpose]
    if (-not $who) { $who = $Purpose }
    try { Set-Content -LiteralPath "$HxLockPath.quem" -Value "$who (processo $PID)" -Encoding ASCII } catch { }
    return $stream
}
# A trava e da janela que abriu o modelo; o processo filho nao precisa ser registrado.
function Set-HxGpuChild($Reservation, [int]$ChildPid) { }
function Close-HxGpuLease($Reservation) {
    if ($Reservation) { $Reservation.Dispose() }
}
