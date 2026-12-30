# LLM-HX - trava de recursos das automacoes do Orca (--precheck). Sai com 0 se pode rodar agora; outro codigo pula a rodada.
#   powershell -NoProfile -ExecutionPolicy Bypass -File orca-precheck.ps1 [-Agentes 1]
# Usa a mesma pausa do pregao e o mesmo PAUSADO.flag do agente local. Qualquer erro tambem pula a rodada.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param([int] $Agentes = 1)
. (Join-Path $PSScriptRoot 'agente-comum.ps1')

# Medido em 30/12/2026: cada agente de nuvem no Orca usa ate 0,8 GB. Reserva 1 GB por agente e deixa 3 GB livres
# (a mesma folga do Get-AgTetoQwen4). Com o NinjaTrader aberto a folga e 8 GB, porque ele cresce varios GB de repente.
function Get-OrcaPerfil([string]$Pausa, [bool]$NinjaAberto, [double]$LivreGb) {
    if ($Pausa) { return [pscustomobject]@{ Nome = 'TRADING'; Max = 0; Motivo = $Pausa } }
    $nome = 'INTENSIVO'; $teto = 4; $folga = 3
    if ($NinjaAberto) { $nome = 'EQUILIBRADO'; $teto = 2; $folga = 8 }
    $cabem = [int][math]::Max(0, [math]::Min($teto, [math]::Floor($LivreGb - $folga)))
    return [pscustomobject]@{ Nome = $nome; Max = $cabem; Motivo = ('{0:N1} GB livres, folga de {1} GB' -f $LivreGb, $folga) }
}

if ($MyInvocation.InvocationName -ne '.') {
    # Get-AgPauseReason devolve '' se o config.json falhar; ler antes faz o erro pular a rodada.
    [void](Get-AgConfig)
    $livre = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
    $ninja = [bool](Get-Process -Name 'NinjaTrader' -ErrorAction SilentlyContinue)
    $perfil = Get-OrcaPerfil (Get-AgPauseReason) $ninja $livre
    $pode = ($Agentes -ge 1 -and $perfil.Max -ge $Agentes)
    Write-Host ('perfil={0} cabem={1} pedidos={2} pode={3} ({4})' -f $perfil.Nome, $perfil.Max, $Agentes, $pode, $perfil.Motivo)
    if (-not $pode) { exit 1 }
    exit 0
}
