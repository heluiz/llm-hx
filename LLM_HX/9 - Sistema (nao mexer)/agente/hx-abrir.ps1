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

function Open-HxPanel([int]$PortNum) {
    $tok = Invoke-Wsl @('-d', $distro, '-u', 'hx', '--cd', '~', '-e', 'cat', '/var/lib/hx/api-token')
    if ($tok.Code -eq 0) { Start-Process ("http://127.0.0.1:{0}/#t={1}" -f $PortNum, $tok.Text.Trim()) }
    else { Write-Host 'Nao consegui ler o token da interface; use "hx token" dentro da distro.' -ForegroundColor Yellow }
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

# Uma ponte por vez. Se outra janela do 1-ABRIR-LLM-HX ja estiver aberta e nada mudou, ela continua
# sendo a ponte (aqui so abre o painel). Se o kit mudou, ela roda o codigo antigo e e fechada aqui.
$old = @()
try {
    $old = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='powershell.exe'" -ErrorAction Stop |
        Where-Object { $_.ProcessId -ne $PID -and "$($_.CommandLine)" -match 'hx-abrir\.ps1' })
} catch { $old = @() }
if ($old.Count -gt 0 -and -not $needSync -and (Test-HxUp $Port)) {
    Say 'O LLM-HX ja esta aberto em outra janela, que continua sendo a ponte. Abrindo so o painel.' 'Green'
    if (-not $SemNavegador) { Open-HxPanel $Port }
    return
}
foreach ($o in $old) { Stop-Process -Id $o.ProcessId -Force -ErrorAction SilentlyContinue }
if ($old.Count -gt 0) { Say 'Fechei a janela antiga do LLM-HX (so pode haver uma ponte aberta).' }

if ($needSync) {
    Say 'Instalando/atualizando a plataforma dentro da distro (primeira vez leva alguns minutos)...'
    $ErrorActionPreference = 'Continue'
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $AgKit 'agente-instalar.ps1') -SoScripts -Auto
    $syncExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($syncExit -ne 0) { throw 'Nao consegui instalar a plataforma na distro. Rode 0-INSTALAR-AGENTE e veja a mensagem.' }
}

# Kit atualizado com a plataforma ainda no ar? Ela continuaria com o codigo antigo: reinicia.
if ($needSync -and (Test-HxUp $Port)) {
    Say 'Reiniciando a plataforma para carregar a versao nova...'
    foreach ($sig in @('-TERM', '-KILL')) {
        [void](Invoke-Wsl @('-d', $distro, '-u', 'root', '--cd', '~', '-e', 'pkill', $sig, '-f', 'hx serve'))
        $gone = $false
        for ($i = 0; $i -lt 10; $i++) {
            Start-Sleep -Seconds 1
            if ((Invoke-Wsl @('-d', $distro, '-u', 'root', '--cd', '~', '-e', 'pgrep', '-f', 'hx serve')).Code -ne 0) { $gone = $true; break }
        }
        if ($gone) { break }
    }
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

if (-not $SemNavegador) { Open-HxPanel $Port }

& (Join-Path $PSScriptRoot 'hx-host.ps1') -Port $Port -Distro $distro
