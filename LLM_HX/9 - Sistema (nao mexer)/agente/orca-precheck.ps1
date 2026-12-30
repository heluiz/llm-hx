# LLM-HX - trava de recursos das automacoes do Orca (--precheck). Sai com 0 se pode rodar agora; outro codigo pula a rodada.
#   powershell -NoProfile -ExecutionPolicy Bypass -File orca-precheck.ps1 [-Agentes 1] [-Nome "nome da automacao"]
# Com -Nome, pula tambem se a rodada anterior dessa automacao ainda estiver ativa: o Orca 1.4.327 deixa sobrepor.
# Usa a mesma pausa do pregao e o mesmo PAUSADO.flag do agente local. Qualquer erro tambem pula a rodada.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param([int] $Agentes = 1, [string] $Nome = '')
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

# Get-AgPauseReason devolve '' quando o horario ou os dias estao errados no config.json: aqui isso tem de barrar.
function Test-OrcaPausaValida($Pausa) {
    if (-not $Pausa -or -not $Pausa.ativa) { return $true }
    $hora = '^([01]?\d|2[0-3]):[0-5]\d(:[0-5]\d)?$'
    return ("$($Pausa.inicio)" -match $hora -and "$($Pausa.fim)" -match $hora -and "$($Pausa.dias)" -match '(^|[,; ])(dom|seg|ter|qua|qui|sex|s.b)')
}

# Rodada 'dispatched' = em andamento. Depois de 6 horas conta como presa (o Orca nao a encerra sozinho se for reiniciado).
function Test-OrcaRodando($Runs, [string]$Nome, [double]$AgoraMs) {
    $padrao = '^' + [regex]::Escape($Nome) + ' run \d+$'
    return [bool](@($Runs) | Where-Object { $_.title -match $padrao -and $_.status -eq 'dispatched' -and ($AgoraMs - $_.dispatchedAt) -lt 21600000 })
}

if ($MyInvocation.InvocationName -ne '.') {
    if (-not (Test-OrcaPausaValida (Get-AgConfig).pausaPregao)) { throw 'pausaPregao com horario ou dias invalidos no config.json.' }
    $livre = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
    $ninja = [bool](Get-Process -Name 'NinjaTrader' -ErrorAction SilentlyContinue)
    $perfil = Get-OrcaPerfil (Get-AgPauseReason) $ninja $livre
    $pode = ($Agentes -ge 1 -and $perfil.Max -ge $Agentes)
    Write-Host ('perfil={0} cabem={1} pedidos={2} pode={3} ({4})' -f $perfil.Nome, $perfil.Max, $Agentes, $pode, $perfil.Motivo)
    if (-not $pode) { exit 1 }
    if ($Nome) {
        $orca = Join-Path $env:LOCALAPPDATA 'Programs\Orca\resources\bin\orca.exe'
        $resp = (& $orca automations runs --json) -join "`n" | ConvertFrom-Json
        if (-not $resp.ok -or $null -eq $resp.result.runs) { throw 'O Orca nao informou as rodadas.' }
        if (Test-OrcaRodando $resp.result.runs $Nome ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())) {
            Write-Host "a rodada anterior de '$Nome' ainda esta ativa"
            exit 1
        }
    }
    exit 0
}
