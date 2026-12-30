# Teste curto do encerramento do Orca, com processos de mentira. Nao encerra nada.
#   powershell -NoProfile -ExecutionPolicy Bypass -File orca-encerrar.ps1
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'orca-encerrar.ps1')
function Assert($Ok, $What) { if (-not $Ok) { throw "FALHOU: $What" }; Write-Host "ok  $What" }
$base = "$env:LOCALAPPDATA\Programs\Orca"
Assert (Test-OrcaDaqui ([pscustomobject]@{ ExecutablePath = "$base\resources\orca-sidecar.exe" })) 'auxiliar do Orca conta'
Assert (Test-OrcaDaqui ([pscustomobject]@{ ExecutablePath = $null })) 'processo sem caminho legivel conta'
Assert (-not (Test-OrcaDaqui ([pscustomobject]@{ ExecutablePath = 'C:\Outro\orca.exe' }))) 'programa de outra pasta nao conta'
function Get-OrcaProcs { @($script:vivos | ForEach-Object { [pscustomobject]@{ ProcessId = $_ } }) }
function Get-OrcaResposta { if ($script:resposta -eq 'cai') { throw 'sem conexao' }; $script:resposta | ConvertFrom-Json }
function Stop-OrcaProc([int]$Id) { $script:mortos += $Id; $script:vivos = @($script:vivos | Where-Object { $_ -ne $Id -or $_ -eq $script:imortal }) }
function Rodar($Vivos, $Resposta, [bool]$Forcar = $false, $Imortal = 0) {
    $script:vivos = @($Vivos); $script:resposta = $Resposta; $script:imortal = $Imortal; $script:mortos = @()
    return Invoke-OrcaEncerrar $Forcar 1
}
$livre = '{"ok":true,"result":{"agents":[{"agent":"claude","state":"done","title":"x"}]}}'
$ocupado = '{"ok":true,"result":{"agents":[{"agent":"codex","state":"working","title":"x"}]}}'
Assert ((Rodar @() $livre) -eq 0) 'ja fechado: 0'
Assert ((Rodar @(1, 2) $livre) -eq 0 -and $mortos.Count -eq 2) 'sem agente ativo: encerra todos'
Assert ((Rodar @(1, 2) $ocupado) -eq 1 -and $mortos.Count -eq 0) 'agente trabalhando: recusa e nao toca em nada'
Assert ((Rodar @(1) 'cai') -eq 1 -and $mortos.Count -eq 0) 'Orca nao responde: recusa'
Assert ((Rodar @(1) '{"ok":false}') -eq 1 -and $mortos.Count -eq 0) 'Orca devolve erro: recusa'
Assert ((Rodar @(1) '{"ok":true,"result":{}}') -eq 1 -and $mortos.Count -eq 0) 'resposta sem a lista de agentes: recusa'
Assert ((Rodar @(1, 2) $ocupado $true) -eq 0 -and $mortos.Count -eq 2) '-Forcar encerra mesmo com agente ativo'
Assert ((Rodar @(1, 2) $livre $false 2) -eq 1) 'processo que nao morre: avisa e sai com 1'
Write-Host 'Tudo certo.'
