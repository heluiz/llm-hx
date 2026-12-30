# LLM-HX - encerra o Orca e o processo de fundo dele, para devolver a RAM (use antes do pregao).
# O "Sair Completamente" do Orca 1.4.327 deixa os chats vivos em segundo plano. As conversas voltam ao reabrir.
# Recusa se houver agente trabalhando; -Forcar encerra assim mesmo. Mantenha este arquivo so com ASCII.
param([switch] $Forcar)
$ErrorActionPreference = 'Stop'
$procs = @(Get-CimInstance Win32_Process -Filter "Name='Orca.exe'" | Where-Object {
    $_.ExecutablePath -like "$env:LOCALAPPDATA\Orca\*" -or $_.ExecutablePath -like "$env:LOCALAPPDATA\Programs\Orca\*" })
if (-not $procs) { Write-Host 'O Orca ja esta fechado.'; exit 0 }
if (-not $Forcar) {
    $resp = $null
    try { $resp = (& "$env:LOCALAPPDATA\Programs\Orca\resources\bin\orca.exe" agent list --json) -join "`n" | ConvertFrom-Json } catch { }
    if (-not $resp -or -not $resp.ok) { Write-Host 'O Orca nao respondeu quais agentes estao ativos. Abra o Orca e tente de novo, ou use -Forcar.'; exit 1 }
    $ativos = @($resp.result.agents | Where-Object { $_.state -ne 'done' })
    if ($ativos.Count) {
        Write-Host 'Nada foi encerrado. Agentes ainda ativos:'
        $ativos | ForEach-Object { Write-Host "  $($_.agent) ($($_.state)): $($_.title)" }
        exit 1
    }
}
$ErrorActionPreference = 'Continue'
foreach ($p in $procs) { & taskkill.exe /T /F /PID $p.ProcessId 2>&1 | Out-Null }
Start-Sleep -Seconds 2
$livre = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
Write-Host ('Orca encerrado. RAM livre: {0:N1} GB.' -f $livre)
