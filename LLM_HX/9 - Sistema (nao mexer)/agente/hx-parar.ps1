# LLM-HX - PARADA DE EMERGENCIA: derruba na hora todos os agentes locais e os orquestradores.
# O trabalho em andamento vira patch e cada projeto volta ao ultimo ponto seguro (git).
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param([int] $Port = 8077, [switch] $DesligarModelo)
. (Join-Path $PSScriptRoot 'agente-comum.ps1')
$cfg = Get-AgConfig
$distro = "$($cfg.distro)"
$ErrorActionPreference = 'Continue'
$tok = Invoke-Wsl @('-d', $distro, '-u', 'hx', '--cd', '~', '-e', 'cat', '/var/lib/hx/api-token')
$done = $false
if ($tok.Code -eq 0) {
    try {
        $r = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$Port/api/control/emergency" -Headers @{ Authorization = "Bearer $($tok.Text.Trim())" } -TimeoutSec 30
        Write-Host ("PARADO: {0} processo(s) de agente derrubado(s). Retome pela interface quando quiser." -f $r.killed_processes) -ForegroundColor Red
        $done = $true
    } catch { }
}
if (-not $done) {
    Write-Host 'A plataforma nao respondeu: derrubando tudo pelo WSL...' -ForegroundColor Yellow
    # argumentos separados: o Windows PowerShell 5.1 nao escapa aspas dentro de um argumento
    [void](Invoke-Wsl @('-d', $distro, '-u', 'agente', '--cd', '~', '-e', '/opt/agente-hx/hx/bin/hx-run', '--kill-all'))   # so o que a plataforma iniciou
    [void](Invoke-Wsl @('-d', $distro, '-u', 'root', '--cd', '~', '-e', 'pkill', '-KILL', '-f', 'hx serve'))
    Write-Host 'Feito: processos do agente e da plataforma derrubados.' -ForegroundColor Red
}
# orquestradores rodando no Windows (iniciados pela ponte)
try {
    $orq = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop | Where-Object { "$($_.CommandLine)" -match 'LLM-HX\\orq\\job_' })
    foreach ($p in $orq) { & taskkill.exe /PID $p.ProcessId /T /F 2>$null | Out-Null }
    if ($orq.Count -gt 0) { Write-Host "$($orq.Count) orquestrador(es) do Windows encerrado(s)." -ForegroundColor Red }
} catch { }
if ($DesligarModelo) {
    # primeiro o vigia (agente-servidor.ps1): se so o modelo cair, ele religa em ate 20 segundos
    try {
        $vigias = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='powershell.exe'" -ErrorAction Stop | Where-Object { "$($_.CommandLine)" -match 'agente-servidor\.ps1' })
        foreach ($v in $vigias) { Stop-Process -Id $v.ProcessId -Force -ErrorAction SilentlyContinue }
    } catch { }
    $procs = Get-AgLlamaProcs ([int]$cfg.porta)
    foreach ($p in $procs.Agent) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Host 'Modelo local desligado (placa de video liberada).' -ForegroundColor Red
}
