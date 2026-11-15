# Shared with the local panel when installed; keep standalone legacy kits usable.
$HxLeaseScript = $null
foreach ($candidate in @(
    (Join-Path $PSScriptRoot '..\0 - Painel (diagnostico)\runtime\lease.ps1'),
    (Join-Path $PSScriptRoot '..\..\hx-platform\runtime\lease.ps1')
)) {
    if (Test-Path -LiteralPath $candidate) { $HxLeaseScript = (Resolve-Path -LiteralPath $candidate).Path; break }
}
function Invoke-HxLease($Reservation, [string]$Action, [int]$ChildPid = 0) {
    $arguments = @('-NoProfile', '-NonInteractive', '-File', $Reservation.Script, '-Root', $Reservation.Root,
        '-Action', $Action, '-OwnerPid', "$PID", '-LeaseId', $Reservation.Id)
    if ($Action -eq 'Acquire') {
        $details = @{ purpose=$Reservation.Purpose } | ConvertTo-Json -Compress
        $arguments += @('-DetailsBase64', [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($details)))
    }
    if ($ChildPid) { $arguments += @('-TargetPid', "$ChildPid") }
    $result = (& powershell.exe @arguments) | ConvertFrom-Json
    if (-not $result.ok) { throw "Reserva de GPU recusada: $($result.message)" }
}
function Open-HxGpuLease([string]$Root, [string]$Purpose) {
    if (-not $HxLeaseScript) {
        if (Test-Path -LiteralPath (Join-Path $Root '.hx-supervisor.lock')) { throw 'Reserva do painel presente. Feche a sessao ativa antes de abrir outro modelo.' }
        # shortcut: a standalone kit has no panel runtime; install the panel to arbitrate startup races.
        Write-Warning 'Painel nao encontrado: coordenacao de GPU indisponivel neste kit avulso.'
        return $null
    }
    $reservation = @{ Root=$Root; Script=$HxLeaseScript; Id=[guid]::NewGuid().ToString('N'); Purpose=$Purpose }
    Invoke-HxLease $reservation 'Acquire'
    try {
        if (@(Get-Process -Name llama-server,llama-bench -ErrorAction SilentlyContinue).Count) {
            throw 'Outra inferencia esta aberta. Feche sua janela antes de iniciar este modelo.'
        }
        return $reservation
    } catch { Invoke-HxLease $reservation 'Release'; throw }
}
function Set-HxGpuChild($Reservation, [int]$ChildPid) {
    if ($Reservation) { Invoke-HxLease $Reservation 'Attach' $ChildPid }
}
function Close-HxGpuLease($Reservation) {
    if ($Reservation) { Invoke-HxLease $Reservation 'Release' }
}
