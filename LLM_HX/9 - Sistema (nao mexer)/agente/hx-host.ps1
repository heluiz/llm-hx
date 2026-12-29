# LLM-HX - ponte do Windows (hx-host).
# A plataforma roda isolada na distro AgenteHX; esta ponte faz, NO WINDOWS, so o que a distro nao pode:
#   - rodar as CLIs oficiais ja autenticadas (Claude Code, Codex, OpenCode) como orquestradores,
#     numa pasta vazia e SO com as ferramentas hx_* (nada de Bash/edicao no Windows);
#   - ligar/desligar o llama-server (pelo mesmo 1-LIGAR-SERVIDOR do agente: pausa do pregao incluida);
#   - mandar CPU/RAM/GPU/VRAM reais e o inventario de programas e modelos;
#   - manutencao: ler o ultimo relatorio do HX System Manager (sem caminhos pessoais) ou gerar um novo.
# Ela so faz conexoes de SAIDA para 127.0.0.1 (porta da plataforma), com um token proprio.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param(
    [int]    $Port = 8077,
    [string] $Distro = ''
)
. (Join-Path $PSScriptRoot 'agente-comum.ps1')
. (Join-Path $PSScriptRoot 'hx-manutencao.ps1')
$ErrorActionPreference = 'Continue'
$cfg = Get-AgConfig
if (-not $Distro) { $Distro = "$($cfg.distro)" }
$AgentPort = [int]$cfg.porta
$Base = "http://127.0.0.1:$Port"
$RunRoot = Join-Path $env:LOCALAPPDATA 'LLM-HX\orq'
New-Item -ItemType Directory -Force -Path $RunRoot | Out-Null
$Utf8 = New-Object System.Text.UTF8Encoding $false
$Jobs = @{}
$Manut = $null  # uma geracao de relatorio por vez

function Get-BridgeToken {
    $res = Invoke-Wsl @('-d', $Distro, '-u', 'hx', '--cd', '~', '-e', 'cat', '/var/lib/hx/bridge-token')
    if ($res.Code -ne 0 -or -not $res.Text.Trim()) { throw "Nao consegui ler o token da ponte na distro ($($res.Text))." }
    return $res.Text.Trim()
}
$Token = Get-BridgeToken
$Hdr = @{ Authorization = "Bearer $Token" }

function Send-Hx([string]$Path, $Obj) {
    $json = ConvertTo-Json -InputObject $Obj -Depth 10 -Compress
    try {
        Invoke-RestMethod -Method Post -Uri ($Base + $Path) -Headers $Hdr -ContentType 'application/json; charset=utf-8' `
            -Body $Utf8.GetBytes($json) -TimeoutSec 30 | Out-Null
        return $true
    } catch { return $false }
}
function Complete-Job([string]$JobId, $Result) { [void](Send-Hx "/api/host/jobs/$JobId/done" $Result) }

# ---------- inventario e metricas
function Get-CliInfo([string]$Name) {
    $cmd = Get-Command "$Name.exe", "$Name.cmd", $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $cmd) { return $null }
    $ver = ''
    try { $ver = "$((& $cmd.Source --version 2>&1 | Select-Object -First 1))" } catch { }
    return @{ path = $cmd.Source; version = $ver.Trim() }
}
function Get-Gpus {
    $gpus = @()
    $smi = Get-Command 'nvidia-smi.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $smi) { return $gpus }
    $lines = & $smi.Source '--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw' '--format=csv,noheader,nounits' 2>$null
    foreach ($line in @($lines)) {
        $p = "$line" -split ','
        if ($p.Count -lt 4) { continue }
        $num = { param($v) $d = 0.0; if ([double]::TryParse($v.Trim(), [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$d)) { $d } else { $null } }
        $gpus += @{ name = $p[0].Trim(); util = (& $num $p[1]); vram_used_mb = (& $num $p[2]); vram_total_mb = (& $num $p[3])
                    temp_c = $(if ($p.Count -gt 4) { & $num $p[4] } else { $null }); power_w = $(if ($p.Count -gt 5) { & $num $p[5] } else { $null }) }
    }
    return $gpus
}
function Get-HostMetrics {
    $cpu = $null
    try { $cpu = [double](Get-CimInstance -ClassName Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -ErrorAction Stop).PercentProcessorTime } catch { }
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    $tot = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
    $free = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
    return @{ cpu_percent = $cpu; cpu_count = [Environment]::ProcessorCount; ram_used_gb = [math]::Round($tot - $free, 2)
              ram_total_gb = $tot; ram_percent = [math]::Round(100 * ($tot - $free) / $tot, 1); gpus = @(Get-Gpus)
              llama_running = (Test-AgServer $AgentPort); llama_pausa = (Get-AgPauseReason) }
}
function Get-Inventory {
    $models = @()
    foreach ($m in @(Get-AgModels)) {
        $models += @{ dir = $m.Dir; file = $m.File.Name; size_gb = $m.SizeGb; nota = $m.Nota; preset = $m.Preset
                      vision = [bool](Get-AgMmproj $m $cfg) }
    }
    $llamaExe = Join-Path (Join-Path $AgRoot 'llama.cpp') 'llama-server.exe'
    $llamaVer = ''
    if (Test-Path -LiteralPath $llamaExe) { try { $llamaVer = "$((& $llamaExe --version 2>&1 | Select-Object -First 2) -join ' ')" } catch { } }
    $osInfo = Get-CimInstance -ClassName Win32_OperatingSystem
    $cpuInfo = Get-CimInstance -ClassName Win32_Processor | Select-Object -First 1
    $clis = @{}
    foreach ($name in @('claude', 'codex', 'opencode', 'ollama', 'lms', 'node', 'git', 'python', 'wsl')) { $clis[$name] = Get-CliInfo $name }
    return @{ computer = $env:COMPUTERNAME; os = "$($osInfo.Caption) $($osInfo.Version)"; cpu = "$($cpuInfo.Name)".Trim()
              threads = [Environment]::ProcessorCount; ram_gb = [math]::Round($osInfo.TotalVisibleMemorySize / 1MB, 1)
              gpus = @(Get-Gpus); clis = $clis; models = $models; distro = $Distro
              llama = @{ exe = $llamaExe; version = $llamaVer; port = $AgentPort; running = (Test-AgServer $AgentPort) } }
}

# ---------- validacao das CLIs (defesa em profundidade: nem a plataforma pode pedir modo perigoso)
function Test-OrchArgs([string[]]$ArgList, [string]$Cli) {
    $joined = ' ' + ($ArgList -join ' ') + ' '
    $forbidden = @('--dangerously-skip-permissions', 'bypassPermissions', '--add-dir', '--dangerously-bypass-approvals-and-sandbox',
                   '--full-auto', 'danger-full-access', 'workspace-write', '--yolo')
    foreach ($bad in $forbidden) { if ($joined.Contains($bad)) { return "argumento proibido: $bad" } }
    if ($Cli -eq 'claude') {
        if ($ArgList -notcontains '-p') { return 'claude precisa de -p (modo nao interativo)' }
        $idx = [array]::IndexOf($ArgList, '--allowedTools')
        if ($idx -lt 0 -or $ArgList[$idx + 1] -ne 'mcp__hx') { return 'claude: so as ferramentas mcp__hx podem ser liberadas' }
        foreach ($must in @('Bash', 'Edit', 'Write')) { if ($ArgList -notcontains $must) { return "claude: $must precisa estar bloqueado" } }
    }
    if ($Cli -eq 'codex') {
        $idx = [array]::IndexOf($ArgList, '--sandbox')
        if ($idx -lt 0 -or $ArgList[$idx + 1] -ne 'read-only') { return 'codex: precisa de --sandbox read-only' }
    }
    return ''
}

# ---------- jobs
function Start-OrchJob($Job) {
    $p = $Job.params
    $argv = @($p.argv | ForEach-Object { "$_" })
    $cli = $argv[0]
    if (@('claude', 'codex', 'opencode') -notcontains $cli) { Complete-Job $Job.id @{ exit_code = 126; error = "CLI nao permitida: $cli" }; return }
    $exe = Get-Command "$cli.exe", "$cli.cmd" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $exe) { Complete-Job $Job.id @{ exit_code = 127; error = "nao encontrei '$cli' no Windows (instale/entre na conta pela CLI oficial)" }; return }
    $dir = Join-Path $RunRoot $Job.id
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    if ($p.files) {
        foreach ($prop in $p.files.PSObject.Properties) {
            [IO.File]::WriteAllText((Join-Path $dir ([IO.Path]::GetFileName($prop.Name))), "$($prop.Value)", $Utf8)
        }
    }
    $rest = @()
    for ($i = 1; $i -lt $argv.Count; $i++) { $rest += ($argv[$i] -replace '@@RUNDIR@@', $dir) }
    $why = Test-OrchArgs $rest $cli
    if ($why) { Complete-Job $Job.id @{ exit_code = 126; error = "recusado pela ponte: $why" }; return }
    if ($cli -eq 'opencode') {
        $ocCfg = Join-Path $dir 'opencode.json'
        if ((Test-Path $ocCfg) -and ((Get-Content -Raw $ocCfg) -notmatch '"bash"\s*:\s*"deny"')) { Complete-Job $Job.id @{ exit_code = 126; error = 'opencode: bash precisa estar negado' }; return }
    }
    $inFile = Join-Path $dir 'stdin.txt'; $outFile = Join-Path $dir 'stdout.txt'; $errFile = Join-Path $dir 'stderr.txt'
    [IO.File]::WriteAllText($inFile, "$($p.stdin)", $Utf8)
    $setVars = @()
    if ($p.env) {
        foreach ($prop in $p.env.PSObject.Properties) {
            if ($prop.Name -notmatch '^[A-Z_][A-Z0-9_]*$') { continue }
            [Environment]::SetEnvironmentVariable($prop.Name, ("$($prop.Value)" -replace '@@RUNDIR@@', $dir), 'Process')
            $setVars += $prop.Name
        }
    }
    try {
        $proc = Start-Process -FilePath $exe.Source -ArgumentList (ConvertTo-AgArgString $rest) -WorkingDirectory $dir `
            -RedirectStandardInput $inFile -RedirectStandardOutput $outFile -RedirectStandardError $errFile -NoNewWindow -PassThru
        $null = $proc.Handle  # sem isso o Windows PowerShell 5.1 perde o codigo de saida (ExitCode vazio)
    } catch {
        Complete-Job $Job.id @{ exit_code = 127; error = "falha ao iniciar $cli : $($_.Exception.Message)" }; return
    } finally {
        foreach ($v in $setVars) { [Environment]::SetEnvironmentVariable($v, $null, 'Process') }
    }
    $timeout = 14400
    if ($p.timeout_s) { $timeout = [int]$p.timeout_s }
    $Jobs[$Job.id] = @{ Proc = $proc; Out = $outFile; Err = $errFile; OutPos = [long]0; ErrPos = [long]0; Buf = ''
                        Start = (Get-Date); Timeout = $timeout; Dir = $dir; Cli = $cli }
    Write-Host ("[{0}] {1} iniciado (job {2})" -f (Get-Date -Format 'HH:mm:ss'), $cli, $Job.id) -ForegroundColor Cyan
}

function Read-NewText([string]$Path, [long]$Pos) {
    if (-not (Test-Path -LiteralPath $Path)) { return @('', $Pos) }
    $fs = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
    try {
        [void]$fs.Seek($Pos, 'Begin')
        $sr = New-Object IO.StreamReader($fs, $Utf8)
        $txt = $sr.ReadToEnd()
        return @($txt, $fs.Position)
    } finally { $fs.Close() }
}

function Update-Jobs {
    foreach ($id in @($Jobs.Keys)) {
        $j = $Jobs[$id]
        $r = Read-NewText $j.Out $j.OutPos; $j.OutPos = $r[1]
        $e = Read-NewText $j.Err $j.ErrPos; $j.ErrPos = $e[1]
        $text = $j.Buf + $r[0]
        $lines = @()
        if ($text) {
            $parts = $text -split "`n"
            $j.Buf = $parts[-1]
            if ($parts.Count -gt 1) { $lines = $parts[0..($parts.Count - 2)] | ForEach-Object { $_.TrimEnd("`r") } }
        }
        if ($e[0]) { $lines += ($e[0] -split "`n" | Where-Object { $_.Trim() } | ForEach-Object { '[stderr] ' + $_.TrimEnd("`r") }) }
        if ($lines.Count -gt 0) { [void](Send-Hx "/api/host/jobs/$id/lines" @{ lines = @($lines) }) }
        $elapsed = ((Get-Date) - $j.Start).TotalSeconds
        if ($j.Proc.HasExited -or $elapsed -gt $j.Timeout) {
            $code = 124
            if ($j.Proc.HasExited) {
                $code = $null
                try { $code = $j.Proc.ExitCode } catch { $code = $null }
                if ($null -eq $code) { $code = -1 }  # -1 = desconhecido: a plataforma decide pelo que a CLI escreveu
            } else { & taskkill.exe /PID $j.Proc.Id /T /F 2>$null | Out-Null }
            if ($j.Buf) { [void](Send-Hx "/api/host/jobs/$id/lines" @{ lines = @($j.Buf) }) }
            Complete-Job $id @{ exit_code = $code }
            Write-Host ("[{0}] {1} terminou (codigo {2})" -f (Get-Date -Format 'HH:mm:ss'), $j.Cli, $code) -ForegroundColor DarkCyan
            Remove-Item -LiteralPath $j.Dir -Recurse -Force -ErrorAction SilentlyContinue
            $Jobs.Remove($id)
        }
    }
}

function Update-Manut {
    $m = $script:Manut
    if (-not $m) { return }
    $late = ((Get-Date) - $m.Start).TotalSeconds -gt 900
    if (-not $m.Proc.HasExited -and -not $late) { return }
    if (-not $m.Proc.HasExited) {
        & taskkill.exe /PID $m.Proc.Id /T /F 2>$null | Out-Null
        Complete-Job $m.Id @{ ok = $false; error = 'passou de 15 minutos e foi encerrado' }
    } elseif ($m.Proc.ExitCode -eq 0) { Complete-Job $m.Id (Get-HxReport) }
    else { Complete-Job $m.Id @{ ok = $false; error = "hx_manager.py falhou (codigo $($m.Proc.ExitCode)); veja $('%LOCALAPPDATA%\LLM-HX\orq\hx_manager.err.txt')" } }
    $script:Manut = $null
}

function Stop-AgentModel {
    $procs = Get-AgLlamaProcs $AgentPort
    foreach ($proc in $procs.Agent) { Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue }
    try {
        $sup = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='powershell.exe'" -ErrorAction Stop | Where-Object { "$($_.CommandLine)" -match 'agente-servidor\.ps1' })
        foreach ($s in $sup) { Stop-Process -Id $s.ProcessId -Force -ErrorAction SilentlyContinue }
    } catch { }
}

function Invoke-Job($Job) {
    $p = $Job.params
    switch ($Job.type) {
        'orchestrator.run' { Start-OrchJob $Job }
        'process.kill' {
            $t = $Jobs["$($p.job_id)"]
            if ($t) { & taskkill.exe /PID $t.Proc.Id /T /F 2>$null | Out-Null }
            Complete-Job $Job.id @{ ok = $true }
        }
        'model.start' {
            $dir = "$($p.model)"
            $known = @(Get-AgModels | Where-Object { $_.Dir -eq $dir })
            if ($known.Count -eq 0) { Complete-Job $Job.id @{ ok = $false; error = "modelo '$dir' nao existe em $AgRoot\models" }; return }
            Stop-AgentModel
            $srv = Join-Path $AgKit 'agente-servidor.ps1'
            Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$srv`"", '-Dir', "`"$dir`"") | Out-Null
            $ok = $false
            for ($i = 0; $i -lt 120; $i++) { Start-Sleep -Seconds 2; if (Test-AgServer $AgentPort) { $ok = $true; break } }
            Complete-Job $Job.id @{ ok = $ok; model = $dir; port = $AgentPort }
        }
        'model.stop' { Stop-AgentModel; Complete-Job $Job.id @{ ok = $true } }
        'model.status' { Complete-Job $Job.id @{ ok = $true; running = (Test-AgServer $AgentPort) } }
        'doctor' { Complete-Job $Job.id (Get-Inventory) }
        'manut.ler' { Complete-Job $Job.id (Get-HxReport) }
        'manut.gerar' {
            if ($script:Manut) { Complete-Job $Job.id @{ ok = $false; error = 'ja ha um relatorio sendo gerado' }; return }
            $proc = $null
            try { $proc = Start-HxManager $RunRoot } catch { }
            if (-not $proc) { Complete-Job $Job.id @{ ok = $false; error = 'nao consegui iniciar o hx_manager.py no Windows' }; return }
            $script:Manut = @{ Id = $Job.id; Proc = $proc; Start = (Get-Date) }
        }
        default { Complete-Job $Job.id @{ ok = $false; error = "acao desconhecida: $($Job.type)" } }
    }
}

# ---------- laco principal
$host.UI.RawUI.WindowTitle = "LLM-HX - ponte do Windows (porta $Port)"
Write-Host ''
Write-Host '=== LLM-HX: ponte do Windows ligada ===' -ForegroundColor Green
Write-Host 'Deixe esta janela aberta enquanto usa a plataforma. Fechar = os orquestradores do Windows param.' -ForegroundColor Yellow
[void](Send-Hx '/api/host/hello' (Get-Inventory))
$lastMetrics = [datetime]::MinValue
$lastHello = Get-Date
$failures = 0
try {
    while ($true) {
        if (((Get-Date) - $lastMetrics).TotalSeconds -ge 3) { [void](Send-Hx '/api/host/metrics' (Get-HostMetrics)); $lastMetrics = Get-Date }
        if (((Get-Date) - $lastHello).TotalMinutes -ge 10) { [void](Send-Hx '/api/host/hello' (Get-Inventory)); $lastHello = Get-Date }
        Update-Jobs
        Update-Manut
        $wait = 4
        if ($Jobs.Count -gt 0 -or $Manut) { $wait = 1 }
        try {
            $resp = Invoke-WebRequest -UseBasicParsing -Uri "$Base/api/host/next?wait=$wait" -Headers $Hdr -TimeoutSec ($wait + 20)
            $failures = 0
            if ($resp.StatusCode -eq 200) {
                $raw = $Utf8.GetString($resp.RawContentStream.ToArray())
                Invoke-Job ($raw | ConvertFrom-Json)
            }
        } catch {
            $failures++
            if ($failures -eq 1) { Write-Host 'Plataforma fora do ar; tentando de novo...' -ForegroundColor Yellow }
            if ($failures -ge 3) {
                try { $Token = Get-BridgeToken; $Hdr = @{ Authorization = "Bearer $Token" } } catch { }
            }
            Start-Sleep -Seconds 3
        }
    }
} finally {
    if ($Manut) { & taskkill.exe /PID $Manut.Proc.Id /T /F 2>$null | Out-Null }
    foreach ($id in @($Jobs.Keys)) { & taskkill.exe /PID $Jobs[$id].Proc.Id /T /F 2>$null | Out-Null }
}
