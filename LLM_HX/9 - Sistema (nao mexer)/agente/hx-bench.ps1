# LLM-HX - benchmarks dos cenarios A-D com metricas medidas.
#   A = Codex sozinho          (roda aqui no Windows, com a assinatura ja logada no Codex)
#   B = Claude Code sozinho    (roda aqui no Windows, com a assinatura ja logada no Claude Code)
#   C = so modelos locais      (a plataforma roda: orquestrador local + agentes locais)
#   D = nuvem orquestra, local executa (a plataforma roda: Claude Code ou Codex via MCP)
# A e B trabalham numa pasta temporaria em %LOCALAPPDATA%\LLM-HX\bench, com as permissoes de
# edicao do proprio CLI. A nota de qualidade de TODOS os cenarios vem dos mesmos testes ocultos,
# rodados dentro da distro pela plataforma (mesmo Python para todos).
# -Tarefas: pequenas (padrao, t1-t3), grandes (g1-g3, o trabalho local pesa mais), todas, ou ids.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param(
    [string[]] $Cenarios = @('A', 'B', 'C', 'D'),
    [string[]] $Tarefas = @(),
    [string]   $Orquestrador = 'claude',
    [int]      $Port = 8077,
    [int]      $MaxTurnos = 100,
    [int]      $TimeoutMin = 40
)
$ErrorActionPreference = 'Stop'
$Cenarios = @($Cenarios | ForEach-Object { "$_".Split(',') } | ForEach-Object { $_.Trim().ToUpper() } | Where-Object { $_ })
$Tarefas = @($Tarefas | ForEach-Object { "$_".Split(',') } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Base = "http://127.0.0.1:$Port"
$Utf8 = New-Object System.Text.UTF8Encoding($false)

function Get-ApiToken {
    $tok = Invoke-Wsl @('-d', $script:Distro, '-u', 'hx', '--cd', '~', '-e', 'cat', '/var/lib/hx/api-token')
    if ($tok.Code -ne 0) { throw 'Nao consegui ler o token da plataforma. Abra o LLM-HX (1-ABRIR-LLM-HX) primeiro.' }
    return $tok.Text.Trim()
}

function Invoke-Hx([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 120) {
    $params = @{ Method = $Method; Uri = "$Base$Path"; Headers = $script:Hdr; TimeoutSec = $TimeoutSec; UseBasicParsing = $true }
    if ($null -ne $Body) {
        $json = $Body | ConvertTo-Json -Depth 8 -Compress
        $params['Body'] = $Utf8.GetBytes($json)
        $params['ContentType'] = 'application/json; charset=utf-8'
    }
    $resp = Invoke-WebRequest @params
    $text = [System.Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray())
    return ($text | ConvertFrom-Json)
}

function Get-HxErrorText($ErrRecord) {
    # a plataforma responde {"erro": "..."}; o PowerShell 5.1 e o 7 guardam o corpo em lugares diferentes
    $text = ''
    if ($ErrRecord.ErrorDetails -and $ErrRecord.ErrorDetails.Message) { $text = "$($ErrRecord.ErrorDetails.Message)" }
    elseif ($ErrRecord.Exception.Response -is [System.Net.HttpWebResponse]) {
        try { $text = (New-Object System.IO.StreamReader($ErrRecord.Exception.Response.GetResponseStream())).ReadToEnd() } catch { $text = '' }
    }
    if ($text) { try { return "$(($text | ConvertFrom-Json).erro)" } catch { return $text } }
    return $ErrRecord.Exception.Message
}

function Get-BenchTasks([string[]]$Sel) {
    # quem resolve a selecao (grupos e ids) e a plataforma: o mesmo codigo do "hx bench" e do painel
    $query = [uri]::EscapeDataString(($Sel -join ','))
    try { $suite = Invoke-Hx 'GET' "/api/bench/suite?selecao=$query" }
    catch {
        $err = $_
        $code = 0
        if ($err.Exception.Response) { try { $code = [int]$err.Exception.Response.StatusCode } catch { $code = 0 } }
        if ($code -eq 400) { throw "Selecao de tarefas invalida ($($Sel -join ',')): $(Get-HxErrorText $err)" }
        throw $err
    }
    if (-not $suite.PSObject.Properties['selecao']) {
        throw 'A plataforma aberta ainda e a versao anterior (sem as tarefas grandes). Abra o 1-ABRIR-LLM-HX (ele atualiza e reinicia a plataforma) e rode o benchmark de novo.'
    }
    return @($suite.tarefas)
}

function Get-HwInfo {
    $cpu = (Get-CimInstance -ClassName Win32_Processor | Select-Object -First 1).Name
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    $gpus = @()
    try { $gpus = @(& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>$null | ForEach-Object { "$_".Trim() }) } catch { $gpus = @() }
    return @{ cpu = "$cpu".Trim(); ram_gb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1); gpus = $gpus; os = "$($os.Caption) $($os.Version)" }
}

function Get-PythonInfo {
    foreach ($name in @('python', 'py')) {
        $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd) {
            try { return "$((& $cmd.Source --version 2>&1 | Select-Object -First 1))".Trim() } catch { return "$name (versao desconhecida)" }
        }
    }
    return 'sem Python no Windows (o CLI nao consegue rodar os testes durante o trabalho)'
}

function Set-BenchConsole([bool]$Running) {
    # Enquanto o benchmark roda: o Windows nao suspende (a tela pode apagar; fechar a tampa ainda suspende) e um
    # clique na janela nao pausa o script (no console classico, o modo "Selecionar" segura o script ate o Esc).
    if ($env:OS -ne 'Windows_NT') { return }
    try {
        if (-not ('HxNative.HxWin' -as [type])) {
            Add-Type -Namespace 'HxNative' -Name 'HxWin' -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);
[DllImport("kernel32.dll")] public static extern System.IntPtr GetStdHandle(int nStdHandle);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(System.IntPtr hConsole, out uint mode);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(System.IntPtr hConsole, uint mode);
'@
        }
        # ES_CONTINUOUS (2147483648) + ES_SYSTEM_REQUIRED (1); so ES_CONTINUOUS devolve o normal
        $null = [HxNative.HxWin]::SetThreadExecutionState($(if ($Running) { [uint32]2147483649 } else { [uint32]2147483648 }))
        $h = [HxNative.HxWin]::GetStdHandle(-10)
        $mode = [uint32]0
        if ([HxNative.HxWin]::GetConsoleMode($h, [ref]$mode)) {
            if ($Running) {
                $script:ConsoleMode = $mode
                $new = $mode
                if (($mode -band 64) -ne 0) { $new = $mode - 64 }  # tira ENABLE_QUICK_EDIT_MODE
                $null = [HxNative.HxWin]::SetConsoleMode($h, [uint32]($new -bor 128))  # ENABLE_EXTENDED_FLAGS
            } elseif ($null -ne $script:ConsoleMode) {
                $null = [HxNative.HxWin]::SetConsoleMode($h, [uint32]$script:ConsoleMode)
            }
        }
    } catch { Write-Host ("Aviso: nao consegui ajustar suspensao/console ({0})." -f $_.Exception.Message) -ForegroundColor Yellow }
}

function Get-PregaoStart($Cfg, [int]$Minutes) {
    # quando a pausa do pregao (modelo local desligado) comeca dentro dos proximos $Minutes; $null se nao comeca
    $now = Get-Date
    for ($m = 0; $m -le $Minutes; $m += 5) {
        $t = $now.AddMinutes($m)
        if (Test-AgPregao $Cfg $t) { return $t }
    }
    return $null
}

function Invoke-PlatformScenarios($Cfg, [string[]]$Inner, $Tasks) {
    $start = Get-PregaoStart $Cfg ($TimeoutMin * $Tasks.Count * $Inner.Count)
    if ($start -and $start -le (Get-Date).AddMinutes(1)) {
        Write-Host ("  Agora e a pausa do pregao (ate {0}): o modelo local esta desligado, entao {1} ficaram de fora. Rode de novo depois." -f $Cfg.pausaPregao.fim, ($Inner -join ', ')) -ForegroundColor Yellow
        return
    }
    if ($start) {
        Write-Host ("  Aviso: a pausa do pregao comeca as {0} e pode pegar {1} no meio; o que sobrar sem o modelo local conta como falha." -f $Cfg.pausaPregao.inicio, ($Inner -join ', ')) -ForegroundColor Yellow
    }
    try {
        $job = Invoke-Hx 'POST' '/api/bench/run' @{ cenarios = $Inner; orquestrador = $Orquestrador; tarefas = @($Tasks | ForEach-Object { $_.id }); timeout_s = $TimeoutMin * 60 }
        Write-Host "  benchmark $($job.id) iniciado"
        $last = ''
        while ($true) {
            Start-Sleep -Seconds 10
            $st = (Invoke-Hx 'GET' '/api/bench/status').job
            if ($st.atual -and "$($st.atual)" -ne $last) { $last = "$($st.atual)"; Write-Host ("  {0:HH:mm} executando {1} ..." -f (Get-Date), $last) }
            if ($st.estado -ne 'executando') { Write-Host ("  {0:HH:mm} fim: {1} {2}" -f (Get-Date), $st.estado, $st.erro); break }
        }
    } catch {
        # o relatorio ainda sai com o que ja terminou (o benchmark segue na plataforma; veja a aba Relatorios)
        Write-Host ("  Erro acompanhando {0}: {1}" -f ($Inner -join ', '), $_.Exception.Message) -ForegroundColor Red
    }
}

function Write-TaskFiles([string]$Dir, $Files) {
    foreach ($p in $Files.PSObject.Properties) {
        $rel = "$($p.Name)".Replace('/', '\')
        if ($rel.Contains('..') -or [System.IO.Path]::IsPathRooted($rel)) { continue }
        $full = Join-Path $Dir $rel
        $parent = Split-Path -Parent $full
        if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
        [System.IO.File]::WriteAllText($full, "$($p.Value)", $Utf8)
    }
}

function Read-ResultFiles([string]$Dir) {
    $skip = @('.git', '__pycache__', '.pytest_cache', 'node_modules', '.venv', 'venv', '_hx_bench', '.hx')
    $files = @{}
    $root = (Resolve-Path -LiteralPath $Dir).Path.TrimEnd('\') + '\'
    foreach ($f in Get-ChildItem -LiteralPath $Dir -Recurse -File -Force -ErrorAction SilentlyContinue) {
        $rel = $f.FullName.Substring($root.Length)
        $parts = $rel.Split('\')
        if (@($parts | Where-Object { $skip -contains $_ }).Count -gt 0) { continue }
        if ($f.Length -gt 400KB -or $files.Count -ge 200) { continue }
        if (@('prompt.txt', 'saida.jsonl', 'erros.txt') -contains $rel) { continue }
        $text = [System.IO.File]::ReadAllText($f.FullName, [System.Text.Encoding]::UTF8)
        if ($text.IndexOf([char]0) -ge 0) { continue }
        $files[$rel.Replace('\', '/')] = $text
    }
    return $files
}

function Invoke-Solo([string]$Scn, $Task) {
    $exe = if ($Scn -eq 'A') { 'codex' } else { 'claude' }
    $cmd = Get-Command "$exe.cmd", "$exe.exe", $exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $cmd) { Write-Host "  [$Scn] $exe nao encontrado no Windows: cenario pulado." -ForegroundColor Yellow; return }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $work = Join-Path $env:LOCALAPPDATA ("LLM-HX\bench\{0}-{1}-{2}" -f $Scn, $Task.id, $stamp)
    $proj = Join-Path $work 'projeto'
    New-Item -ItemType Directory -Force -Path $proj | Out-Null
    Write-TaskFiles $proj $Task.arquivos
    $promptFile = Join-Path $work 'prompt.txt'
    [System.IO.File]::WriteAllText($promptFile, "$($Task.pedido)`n`nTrabalhe somente nesta pasta.", $Utf8)
    $outFile = Join-Path $work 'saida.jsonl'
    $errFile = Join-Path $work 'erros.txt'
    # Start-Process junta os argumentos sem aspas: o que tiver parenteses/virgulas vai entre aspas
    if ($Scn -eq 'A') {
        # sem aprovacao humana: no modo automatico o Codex recusaria cada comando (a caixa de areia continua workspace-write)
        $argList = @('exec', '--json', '--skip-git-repo-check', '--sandbox', 'workspace-write', '-c', 'approval_policy=never', '-')
    } else {
        $argList = @('-p', '--output-format', 'json', '--permission-mode', 'acceptEdits',
                     '--allowedTools', '"Read,Edit,Write,Glob,Grep,Bash(python:*),Bash(python3:*),Bash(py:*),Bash(pytest:*)"',
                     '--max-turns', "$MaxTurnos", '--no-session-persistence')
    }
    Write-Host ("  [{0}] {1}: {2} trabalhando em {3}" -f $Scn, $Task.id, $exe, $proj)
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process -FilePath $cmd.Source -ArgumentList $argList -WorkingDirectory $proj -NoNewWindow -PassThru `
        -RedirectStandardInput $promptFile -RedirectStandardOutput $outFile -RedirectStandardError $errFile
    $null = $p.Handle  # sem isso o Windows PowerShell 5.1 pode perder o codigo de saida
    $finished = $p.WaitForExit($TimeoutMin * 60 * 1000)
    if (-not $finished) { & taskkill.exe /PID $p.Id /T /F 2>$null | Out-Null }
    $sw.Stop()
    $exitCode = if ($finished) { $p.ExitCode } else { 124 }
    $usage = @{ input_tokens = 0; output_tokens = 0; cached_tokens = 0 }
    $turns = 0; $model = ''; $errText = ''
    $lines = @()
    if (Test-Path -LiteralPath $outFile) { $lines = @([System.IO.File]::ReadAllLines($outFile, [System.Text.Encoding]::UTF8)) }
    if ($Scn -eq 'A') {
        foreach ($ln in $lines) {
            try { $ev = $ln | ConvertFrom-Json } catch { continue }
            if ($ev.type -eq 'turn.completed' -and $ev.usage) {
                $usage.input_tokens += [int64]$ev.usage.input_tokens
                $usage.cached_tokens += [int64]$ev.usage.cached_input_tokens
                $usage.output_tokens += [int64]$ev.usage.output_tokens
                if ($ev.usage.PSObject.Properties['reasoning_output_tokens']) { $usage.output_tokens += [int64]$ev.usage.reasoning_output_tokens }
                $turns++
            } elseif ($ev.type -eq 'turn.failed' -or $ev.type -eq 'error') { $errText = "$($ln)" }
        }
    } else {
        $res = $null
        foreach ($ln in $lines) { try { $o = $ln | ConvertFrom-Json; if ($o.type -eq 'result') { $res = $o } } catch { continue } }
        if ($res) {
            $u = $res.usage
            $cacheRead = [int64]$u.cache_read_input_tokens
            $cacheNew = [int64]$u.cache_creation_input_tokens
            $usage.input_tokens = [int64]$u.input_tokens + $cacheRead + $cacheNew
            $usage.cached_tokens = $cacheRead
            $usage.output_tokens = [int64]$u.output_tokens
            if ($res.PSObject.Properties['total_cost_usd']) { $usage['cost_usd'] = [double]$res.total_cost_usd }
            $turns = [int]$res.num_turns
            if ($res.is_error) { $errText = "$($res.result)" }
        }
    }
    if (-not $errText -and (Test-Path -LiteralPath $errFile) -and $exitCode -ne 0) {
        $errText = (Get-Content -LiteralPath $errFile -Tail 20 -ErrorAction SilentlyContinue) -join "`n"
    }
    $payload = @{
        scenario = $Scn; task = $Task.id; seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1); exit_code = $exitCode
        usage = $usage; turns = $turns; model = $model; error = $errText; files = (Read-ResultFiles $proj)
        hardware = $script:Hw; environment = @{ python_windows = $script:Py; cli = "$($cmd.Source)" }
    }
    $r = Invoke-Hx 'POST' '/api/bench/solo' $payload 600
    $ok = if ($r.passed) { 'PASSOU' } else { 'FALHOU' }
    Write-Host ("  [{0}] {1}: testes ocultos {2} | {3} s | nuvem {4} entrada / {5} saida" -f $Scn, $Task.id, $ok, $r.seconds, $r.cloud_input, $r.cloud_output) -ForegroundColor $(if ($r.passed) { 'Green' } else { 'Yellow' })
}

function Invoke-Main {
    . (Join-Path $PSScriptRoot 'agente-comum.ps1')
    $cfg = Get-AgConfig
    $script:Distro = "$($cfg.distro)"
    Write-Host ''
    Write-Host '=== LLM-HX: benchmarks (A Codex | B Claude Code | C local | D nuvem->local) ===' -ForegroundColor Cyan
    $script:Hdr = @{ Authorization = "Bearer $(Get-ApiToken)" }
    try { $null = Invoke-Hx 'GET' '/api/health' } catch { throw "A plataforma nao respondeu na porta $Port. Abra o LLM-HX (1-ABRIR-LLM-HX) primeiro." }
    Set-BenchConsole $true
    try {
        $tasks = @(Get-BenchTasks $Tarefas)
        if ($tasks.Count -eq 0) { throw 'Nenhuma tarefa de benchmark selecionada.' }
        Write-Host ("Tarefas: {0}" -f (($tasks | ForEach-Object { $_.id }) -join ', '))
        $script:Hw = Get-HwInfo
        $script:Py = Get-PythonInfo
        Write-Host ("Maquina: {0} | {1} GB | GPU: {2}" -f $script:Hw.cpu, $script:Hw.ram_gb, ($script:Hw.gpus -join '; '))
        Write-Host ("Python no Windows: {0}" -f $script:Py)

        foreach ($scn in @('A', 'B')) {
            if ($Cenarios -notcontains $scn) { continue }
            Say ("Cenario {0} ({1} sozinho)" -f $scn, $(if ($scn -eq 'A') { 'Codex' } else { 'Claude Code' }))
            foreach ($t in $tasks) {
                try { Invoke-Solo $scn $t } catch { Write-Host ("  [{0}] {1}: erro: {2}" -f $scn, $t.id, $_.Exception.Message) -ForegroundColor Red }
            }
        }

        $inner = @($Cenarios | Where-Object { $_ -eq 'C' -or $_ -eq 'D' })
        if ($inner.Count -gt 0) {
            Say ("Cenarios {0} pela plataforma (D com {1}); o modelo local precisa estar ligado" -f ($inner -join ', '), $Orquestrador)
            Invoke-PlatformScenarios $cfg $inner $tasks
        }

        $rep = Invoke-Hx 'GET' '/api/bench/report'
        $dir = Join-Path $env:LOCALAPPDATA 'LLM-HX\bench'
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $file = Join-Path $dir ("relatorio-{0}.md" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
        $md = "# Benchmarks LLM-HX`n`n$($rep.markdown)`n`nTokens e tempos medidos. Custos marcados como 'estimado' vem da tabela de precos da configuracao.`n"
        [System.IO.File]::WriteAllText($file, $md, $Utf8)
        Write-Host ''
        Write-Host $rep.markdown
        Write-Host ''
        Write-Host "Relatorio salvo em: $file" -ForegroundColor Green
        Write-Host 'Tambem aparece na interface (aba Relatorios).'
    } finally {
        Set-BenchConsole $false
    }
}

# carregado com ". .\hx-bench.ps1" (testes) so define as funcoes; executado, roda os benchmarks
if ($MyInvocation.InvocationName -ne '.') { Invoke-Main }
