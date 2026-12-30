# LLM-HX - encerra o Orca e o processo de fundo dele, para devolver a RAM (use antes do pregao).
# O "Sair Completamente" do Orca 1.4.327 deixa os chats vivos em segundo plano. As conversas voltam ao reabrir.
# Recusa se houver agente trabalhando; -Forcar encerra assim mesmo. Sai com 0 so se nada do Orca sobrou.
# Mantenha este arquivo so com ASCII.
param([switch] $Forcar)

function Get-OrcaProcs {
    @(Get-CimInstance Win32_Process -Filter "Name='Orca.exe'" -ErrorAction Stop | Where-Object {
        $_.ExecutablePath -like "$env:LOCALAPPDATA\Orca\*" -or $_.ExecutablePath -like "$env:LOCALAPPDATA\Programs\Orca\*" })
}
function Get-OrcaResposta { (& "$env:LOCALAPPDATA\Programs\Orca\resources\bin\orca.exe" agent list --json) -join "`n" | ConvertFrom-Json }
function Stop-OrcaProc([int]$Id) { & taskkill.exe /T /F /PID $Id 2>&1 | Out-Null }

# Devolve o codigo de saida: 0 = fechado, 1 = nao encerrou.
function Invoke-OrcaEncerrar([bool]$Forcar, [int]$Tentativas = 10) {
    $procs = @(Get-OrcaProcs)
    if (-not $procs) { Write-Host 'O Orca ja esta fechado.'; return 0 }
    if (-not $Forcar) {
        $resp = $null
        try { $resp = Get-OrcaResposta } catch { }
        if (-not $resp -or -not $resp.ok) { Write-Host 'O Orca nao respondeu quais agentes estao ativos. Abra o Orca e tente de novo, ou use -Forcar.'; return 1 }
        $ativos = @($resp.result.agents | Where-Object { $_.state -ne 'done' })
        if ($ativos.Count) {
            Write-Host 'Nada foi encerrado. Agentes ainda ativos:'
            $ativos | ForEach-Object { Write-Host "  $($_.agent) ($($_.state)): $($_.title)" }
            return 1
        }
    }
    foreach ($p in $procs) { Stop-OrcaProc $p.ProcessId }
    # o taskkill tambem falha em processo que ja caiu junto com o pai: vale o que sobrou, nao o codigo dele
    for ($i = 0; $i -lt $Tentativas; $i++) {
        $sobrou = @(Get-OrcaProcs)
        if (-not $sobrou) {
            Write-Host ('Orca encerrado. RAM livre: {0:N1} GB.' -f ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB))
            return 0
        }
        Start-Sleep -Seconds 1
    }
    Write-Host "ATENCAO: o Orca NAO foi encerrado por completo; a RAM continua ocupada. Processos: $($sobrou.ProcessId -join ', ')"
    return 1
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Continue'
    try { exit (Invoke-OrcaEncerrar $Forcar.IsPresent) } catch { Write-Host "ATENCAO: nao deu para conferir o Orca: $($_.Exception.Message)"; exit 1 }
}
