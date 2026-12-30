# Teste curto da trava de recursos do Orca. Nao liga nada.
#   powershell -NoProfile -ExecutionPolicy Bypass -File orca-precheck.ps1
$ErrorActionPreference = 'Stop'
$kit = Split-Path $PSScriptRoot -Parent
. (Join-Path $kit 'orca-precheck.ps1')
function Assert($Ok, $What) { if (-not $Ok) { throw "FALHOU: $What" }; Write-Host "ok  $What" }
$cfg = '{"pausaPregao":{"ativa":true,"dias":"seg,ter,qua,qui,sex","inicio":"09:00","fim":"13:30"}}' | ConvertFrom-Json
Assert (Test-AgPregao $cfg '2026-12-30T09:00:00') 'quarta 09:00 esta no pregao'
Assert (-not (Test-AgPregao $cfg '2026-12-30T13:30:00')) 'quarta 13:30 ja saiu do pregao'
Assert (-not (Test-AgPregao $cfg '2027-01-02T10:00:00')) 'sabado nao tem pregao'
Assert ((Get-OrcaPerfil 'pausa do pregao' $false 30).Max -eq 0) 'pregao: nenhum agente, mesmo com RAM livre'
Assert ((Get-OrcaPerfil '' $true 20).Max -eq 2) 'NinjaTrader aberto: no maximo 2'
Assert ((Get-OrcaPerfil '' $true 8.9).Max -eq 0) 'NinjaTrader aberto e pouca RAM: nenhum'
Assert ((Get-OrcaPerfil '' $false 20).Max -eq 4) 'sem NinjaTrader: no maximo 4'
Assert ((Get-OrcaPerfil '' $false 4.5).Max -eq 1) '4,5 GB livres: cabe 1'
Assert ((Get-OrcaPerfil '' $false 1).Max -eq 0) 'RAM no fim: nenhum'
$h = 3600000
$runs = '[{"title":"rel run 2","status":"dispatched","dispatchedAt":36000000},{"title":"rel run 1","status":"completed","dispatchedAt":35000000},{"title":"velha run 1","status":"dispatched","dispatchedAt":0}]' | ConvertFrom-Json
Assert (Test-OrcaRodando $runs 'rel' (11 * $h)) 'rodada anterior ativa: sobrepoe'
Assert (-not (Test-OrcaRodando $runs 're' (11 * $h))) 'nome parecido nao conta'
Assert (-not (Test-OrcaRodando $runs 'velha' (11 * $h))) 'rodada presa ha mais de 6 h nao bloqueia'
Assert (-not (Test-OrcaRodando @() 'rel' (11 * $h))) 'sem rodadas: livre'
function Pausa($Inicio, $Fim, $Dias) { [pscustomobject]@{ ativa = $true; inicio = $Inicio; fim = $Fim; dias = $Dias } }
Assert (Test-OrcaPausaValida (Pausa '09:00' '13:30' 'seg,ter')) 'pausa bem escrita: aceita'
Assert (-not (Test-OrcaPausaValida (Pausa '09:xx' '13:30' 'seg'))) 'horario errado: recusa'
Assert (-not (Test-OrcaPausaValida (Pausa '9' '13:30' 'seg'))) 'horario sem minutos (o .NET le como 9 dias): recusa'
Assert (-not (Test-OrcaPausaValida (Pausa '09:00' '13:30' ''))) 'pausa ativa sem dias: recusa'
# processo de verdade, com uma copia do kit em pasta temporaria
$tmp = Join-Path $env:TEMP ('orca-pre-' + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null
try {
    Copy-Item (Join-Path $kit 'agente-comum.ps1'), (Join-Path $kit 'orca-precheck.ps1') $tmp
    function Rodar { $ErrorActionPreference = 'Continue'; & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $tmp 'orca-precheck.ps1') 2>&1 | Out-Null; return $LASTEXITCODE }
    Assert ((Rodar) -ne 0) 'sem config.json: pula'
    Set-Content (Join-Path $tmp 'config.json') '{ estragado' -Encoding ASCII
    Assert ((Rodar) -ne 0) 'config.json estragado: pula'
    Set-Content (Join-Path $tmp 'config.json') '{"pausaPregao":{"ativa":true,"dias":"dom,seg,ter,qua,qui,sex,sab","inicio":"00:00","fim":"23:59:59"}}' -Encoding ASCII
    Assert ((Rodar) -eq 1) 'pregao o dia todo: pula'
    Set-Content (Join-Path $tmp 'config.json') '{"pausaPregao":{"ativa":true,"dias":"seg,ter,qua,qui,sex","inicio":"09:xx","fim":"13:30"}}' -Encoding ASCII
    Assert ((Rodar) -ne 0) 'horario errado no config.json: pula'
    Set-Content (Join-Path $tmp 'config.json') '{}' -Encoding ASCII
    # controle: com config boa ele chega ao fim. Liberar ou nao depende da RAM do momento; errar, nao pode.
    $saida = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $tmp 'orca-precheck.ps1')
    Assert ("$saida" -match 'pode=(True|False)' -and ($LASTEXITCODE -eq 0) -eq ("$saida" -match 'pode=True')) "config boa: decide pela RAM ($saida)"
    Set-Content (Join-Path $tmp 'PAUSADO.flag') '' -Encoding ASCII
    Assert ((Rodar) -eq 1) 'PAUSADO.flag: pula'
} finally { Remove-Item $tmp -Recurse -Force }
Write-Host 'Tudo certo.'
