# LLM-HX - abre a plataforma hibrida: confere a instalacao, liga a plataforma dentro da distro isolada,
# abre a interface no navegador e deixa a ponte do Windows rodando nesta janela.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param(
    [switch] $SemNavegador,
    [int]    $Port = 8077
)
. (Join-Path $PSScriptRoot 'agente-comum.ps1')
$cfg = Get-AgConfig
$distro = "$($cfg.distro)"

function Test-HxUp([int]$PortNum) {
    try { return ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri "http://127.0.0.1:$PortNum/api/health").StatusCode -eq 200) } catch { return $false }
}

Write-Host ''
Write-Host '=== LLM-HX: plataforma hibrida (nuvem planeja, local executa) ===' -ForegroundColor Cyan
if (-not (Test-AgDistro $distro)) { throw 'O agente ainda nao foi instalado. Rode "4 - Agente (tarefas longas)\0-INSTALAR-AGENTE" primeiro.' }

# Kit novo no Windows? Leva para dentro da distro (instala/atualiza a plataforma junto).
$needSync = -not (Test-AgScriptsAtualizados $distro)
if (-not $needSync) {
    $venv = Invoke-Wsl @('-d', $distro, '-u', 'root', '--cd', '~', '-e', 'test', '-x', '/opt/agente-hx-venv/bin/python')
    $needSync = ($venv.Code -ne 0)
}
if ($needSync) {
    Say 'Instalando/atualizando a plataforma dentro da distro (primeira vez leva alguns minutos)...'
    $ErrorActionPreference = 'Continue'
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $AgKit 'agente-instalar.ps1') -SoScripts -Auto
    $syncExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($syncExit -ne 0) { throw 'Nao consegui instalar a plataforma na distro. Rode 0-INSTALAR-AGENTE e veja a mensagem.' }
}

if (Test-HxUp $Port) {
    Say "A plataforma ja estava no ar na porta $Port." 'Green'
} else {
    Say 'Ligando a plataforma (janela minimizada "LLM-HX - plataforma"; fechar = desligar)...'
    Start-Process -FilePath 'wsl.exe' -ArgumentList @('-d', $distro, '-u', 'hx', '--cd', '~', '-e', '/opt/agente-hx/hx/bin/hx-serve', '--port', "$Port") -WindowStyle Minimized | Out-Null
    $up = $false
    for ($i = 0; $i -lt 45; $i++) { Start-Sleep -Seconds 2; if (Test-HxUp $Port) { $up = $true; break } }
    if (-not $up) { throw "A plataforma nao respondeu na porta $Port. Abra a janela minimizada do WSL para ver o erro." }
}

if (-not (Test-AgServer ([int]$cfg.porta))) {
    Write-Host "Aviso: o modelo local (llama-server na porta $($cfg.porta)) esta desligado. Ligue pelo 1-LIGAR-SERVIDOR" -ForegroundColor Yellow
    Write-Host '       do agente ou pela aba Modelos da interface.' -ForegroundColor Yellow
}

if (-not $SemNavegador) {
    $tok = Invoke-Wsl @('-d', $distro, '-u', 'hx', '--cd', '~', '-e', 'cat', '/var/lib/hx/api-token')
    if ($tok.Code -eq 0) { Start-Process ("http://127.0.0.1:{0}/#t={1}" -f $Port, $tok.Text.Trim()) }
    else { Write-Host 'Nao consegui ler o token da interface; use "hx token" dentro da distro.' -ForegroundColor Yellow }
}

& (Join-Path $PSScriptRoot 'hx-host.ps1') -Port $Port -Distro $distro
