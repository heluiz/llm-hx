# LLM-HX launcher - sobe o llama-server ajustado para:
# Predator PHN16-72: i9-14900HX (8P+16E), 32 GB RAM, RTX 4070 Laptop 8 GB
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
# Obs.: variaveis do PowerShell NAO diferenciam maiusculas/minusculas - use nomes distintos.
param(
    [Parameter(Mandatory = $true)] [string] $Dir,   # pasta do modelo dentro de C:\LLM\models
    [ValidateSet('qwen', 'qwen4', 'qwen4h', 'gemma', 'coder', 'gptoss')] [string] $Preset = 'qwen',   # qwen4h = Qwen4 Heretic
    [int] $Ctx = 32768,
    [switch] $Vision,
    [int] $Port = 8080
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'gpu-lease.ps1')

$Root = 'C:\LLM'
if ($env:LLMHX_ROOT) { $Root = $env:LLMHX_ROOT }   # apenas para testes
$serverExe = Join-Path (Join-Path $Root 'llama.cpp') 'llama-server.exe'
$modelDir  = Join-Path (Join-Path $Root 'models') $Dir
if (-not (Test-Path $serverExe)) { throw 'llama.cpp nao esta instalado. Rode 0-INSTALAR.bat primeiro.' }
if (-not (Test-Path $modelDir))  { throw "A pasta $modelDir nao existe. Rode 0-INSTALAR.bat primeiro." }

# Modelo principal = maior .gguf que nao seja projetor de visao (mmproj) nem cabeca MTP.
# Downloads incompletos ficam como .part e nunca entram aqui.
$modelFile = Get-ChildItem -Path $modelDir -Filter '*.gguf' |
    Where-Object { ($_.Name -notmatch 'mmproj') -and ($_.Name -notmatch '^mtp') } |
    Sort-Object Length -Descending | Select-Object -First 1
if (-not $modelFile) { throw "Nenhum modelo completo em $modelDir. Rode 0-INSTALAR.bat de novo." }
$mmprojFile = Get-ChildItem -Path $modelDir -Filter '*mmproj*.gguf' | Select-Object -First 1
# Adaptador LoRA opcional do Qwen4 Heretic (V2, 1.3 MB): tira as recusas que sobravam no raciocinio e em outros
# idiomas. Para nao usar, apague ou renomeie o arquivo *-V2-DenseOnly.gguf da pasta do modelo.
$loraFile = Get-ChildItem -Path $modelDir -Filter '*-V2-DenseOnly.gguf' | Select-Object -First 1
$isQwen4 = ($Preset -like 'qwen4*')   # qwen4 e qwen4h carregam do mesmo jeito

# Porta ocupada = outro modelo ja aberto.
$portBusy = $null
try { $portBusy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop } catch { $portBusy = $null }
if ($portBusy) { throw "A porta $Port ja esta em uso (outro modelo aberto?). Feche a outra janela e tente de novo." }

# Ajuste medido no seu PC pelo 4-OTIMIZAR.bat (se existir): margem de VRAM, lote e threads.
$threadCount = '8'                                  # padrao: so os 8 P-cores (E-cores atrasam)
$tunedArgs   = @()
$tunedMtp    = -1                                   # Qwen4: tokens extras do MTP medidos pelo OTIMIZAR (-1 = padrao)
$tunedKvQ8   = $false                               # Qwen4: cache de contexto em q8_0 so se o OTIMIZAR achar melhor
$tunedNote   = 'padrao (rode 4-OTIMIZAR.bat para ajustar ao seu PC)'
$tunedFile   = Join-Path (Join-Path $Root 'tuned') "$Dir.json"
if (Test-Path $tunedFile) {
    try {
        $tunedCfg = Get-Content $tunedFile -Raw | ConvertFrom-Json
        if ($tunedCfg.fitTarget) { $tunedArgs += @('--fit-target', "$($tunedCfg.fitTarget)") }
        if ($tunedCfg.ubatch)    { $tunedArgs += @('-ub', "$($tunedCfg.ubatch)") }
        if ($tunedCfg.threads)   { $threadCount = "$($tunedCfg.threads)" }
        if ($null -ne $tunedCfg.mtp)  { $tunedMtp = [int]$tunedCfg.mtp }
        if ($null -ne $tunedCfg.kvq8) { $tunedKvQ8 = [bool]$tunedCfg.kvq8 }
        # Cache dos especialistas mais usados na placa (medido pelo OTIMIZAR; o fitTarget salvo ja reserva o espaco dele).
        if ($tunedCfg.moeCacheMiB -and ([int]$tunedCfg.moeCacheMiB -gt 0)) { $tunedArgs += @('--moe-cache-mib', "$([int]$tunedCfg.moeCacheMiB)") }
        if ($tunedCfg.loadMode -and (-not $isQwen4)) {
            # Modo "RAM" so se houver memoria livre agora (ex.: NinjaTrader aberto pode consumir); senao usa mmap.
            $needMiB = [int]$tunedCfg.ramMiB + 2048
            $freeMiB = $null
            try { $freeMiB = [int]((Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop).FreePhysicalMemory / 1024) } catch { }
            if (($null -eq $freeMiB) -or ($freeMiB -ge $needMiB)) {
                $tunedArgs += @('--load-mode', "$($tunedCfg.loadMode)")
            } else {
                Write-Host ("Pouca RAM livre agora ({0} MB; o modo rapido pede ~{1} MB). Usando o modo economico (mmap)." -f $freeMiB, $needMiB) -ForegroundColor Yellow
            }
        }
        $tunedNote = "otimizada em $($tunedCfg.data): ~$($tunedCfg.gen_tok_s) tok/s gerando, ~$($tunedCfg.pp_tok_s) tok/s lendo"
    } catch {
        Write-Host 'Aviso: arquivo de otimizacao invalido; usando o padrao.' -ForegroundColor Yellow
    }
}

$logDir = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$llamaArgs = @(
    '-m', $modelFile.FullName,
    '--host', '127.0.0.1', '--port', "$Port",
    '-c', "$Ctx",
    '--fit', 'on',                                  # calcula sozinho quanto do modelo cabe nos 8 GB (resto vai p/ RAM)
    '--parallel', '1',                              # 1 usuario: contexto inteiro para voce
    '--threads', $threadCount,
    '--jinja',
    '--log-file', (Join-Path $logDir "$Dir.log")    # copia do log em LLM_HX\logs (para diagnostico)
)
$llamaArgs += $tunedArgs
if ($isQwen4) {
    # Qwen4: a tabela de n-gramas (11,5 GB) fica no SSD e e lida aos pedacos - nada dela vai para a RAM fixa nem para a placa.
    $llamaArgs += @('--load-mode', 'mmap', '--lazy-mode', 'on')   # sem -ot: com ele o --fit desiste (veja tune.ps1)
    # Cache de contexto: o do Qwen4 ja e pequeno; q8_0 so se o OTIMIZAR achar mais rapido.
    if ($tunedKvQ8) { $llamaArgs += @('--cache-type-k', 'q8_0', '--cache-type-v', 'q8_0') }
    # MTP (o modelo adianta tokens e confere): padrao 1 token extra; o OTIMIZAR mede sem, 1 e 2.
    # O Heretic vem sem a cabeca MTP no arquivo (e o autor recomenda sem MTP em 8 GB): padrao desligado.
    $mtpN = 1
    if ($Preset -eq 'qwen4h') { $mtpN = 0 }
    if ($tunedMtp -ge 0) { $mtpN = $tunedMtp }
    if ($mtpN -gt 0) { $llamaArgs += @('--spec-type', 'draft-mtp', '--spec-draft-n-max', "$mtpN") }
} else {
    $llamaArgs += @('--cache-type-k', 'q8_0', '--cache-type-v', 'q8_0')
}
if ($Preset -eq 'gemma') {
    $llamaArgs += @('--temp', '1.0', '--top-p', '0.95', '--top-k', '64', '--min-p', '0')
} elseif ($Preset -eq 'coder') {
    # valores recomendados pela Qwen para o Qwen3-Coder
    $llamaArgs += @('--temp', '0.7', '--top-p', '0.8', '--top-k', '20', '--repeat-penalty', '1.05')
} elseif ($Preset -eq 'gptoss') {
    # GPT-OSS (OpenAI): amostragem neutra recomendada
    $llamaArgs += @('--temp', '1.0', '--top-p', '1.0', '--top-k', '0')
} elseif ($Preset -eq 'qwen4') {
    # Qwen4 com raciocinio (recomendado pela Qwen): temperatura 1.0, top-p 0.95, top-k 20
    $llamaArgs += @('--temp', '1.0', '--top-p', '0.95', '--top-k', '20', '--min-p', '0')
} elseif ($Preset -eq 'qwen4h') {
    # Qwen4 Heretic: amostragem recomendada pelo autor (synthetic0x) junto com o adaptador V2
    $llamaArgs += @('--temp', '0.7', '--top-p', '0.85', '--top-k', '20', '--min-p', '0.05')
} else {
    $llamaArgs += @('--temp', '0.6', '--top-p', '0.95', '--top-k', '20', '--min-p', '0')
}
if ($Vision) {
    if ($mmprojFile) {
        # Projetor de visao na CPU: os 8 GB de VRAM ficam para o modelo (imagem leva alguns segundos a mais).
        $llamaArgs += @('--mmproj', $mmprojFile.FullName, '--no-mmproj-offload')
    } else {
        Write-Host 'Aviso: projetor de visao (mmproj) nao encontrado; iniciando so com texto.' -ForegroundColor Yellow
    }
}
if ($loraFile) {
    # So o nome do arquivo: o llama-server roda dentro da pasta do modelo, porque o formato ARQUIVO:ESCALA
    # nao aceita o "C:" de um caminho completo.
    $llamaArgs += @('--lora-scaled', "$($loraFile.Name):1.5")
}
if ($Vision -and $isQwen4 -and $mmprojFile) {
    # Video: o llama.cpp usa o ffmpeg e o ffprobe do PATH para tirar os quadros do video.
    if ((Get-Command 'ffmpeg' -ErrorAction SilentlyContinue) -and (Get-Command 'ffprobe' -ErrorAction SilentlyContinue)) {
        Write-Host 'Le texto, imagens e video.' -ForegroundColor Cyan
    } else {
        Write-Host 'Le texto e imagens. Para ler video, instale o ffmpeg (ffmpeg e ffprobe no PATH).' -ForegroundColor Yellow
    }
}

try { $hxGpuLease = Open-HxGpuLease $Root 'legacy-chat' }
catch { Write-Host $_.Exception.Message -ForegroundColor Red; exit 1 }
try {
$sizeGb = [math]::Round($modelFile.Length / 1GB, 1)
Write-Host "Modelo : $($modelFile.Name)  ($sizeGb GB)" -ForegroundColor Cyan
Write-Host "Config : $tunedNote" -ForegroundColor Cyan
if ($loraFile) { Write-Host "LoRA   : $($loraFile.Name) (escala 1.5, menos recusas)" -ForegroundColor Cyan }
Write-Host "Chat   : http://127.0.0.1:$Port   (API compativel com OpenAI: http://127.0.0.1:$Port/v1)" -ForegroundColor Cyan
Write-Host 'O navegador abre sozinho quando o modelo terminar de carregar.' -ForegroundColor Cyan
Write-Host "Feche esta janela para descarregar o modelo e liberar RAM/VRAM.`n" -ForegroundColor Yellow

# Abre o navegador quando /health responder 200 (desiste se esta janela fechar ou apos 10 min).
$probe = @'
$u = 'http://127.0.0.1:__PORT__'
for ($i = 0; $i -lt 300; $i++) {
    if (-not (Get-Process -Id __PID__ -ErrorAction SilentlyContinue)) { break }
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 -Uri ($u + '/health')
        if ($r.StatusCode -eq 200) { Start-Process $u; break }
    } catch { }
    Start-Sleep -Seconds 2
}
'@
$probe = $probe.Replace('__PORT__', "$Port").Replace('__PID__', "$PID")
$probeEnc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($probe))
try {
    Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-WindowStyle', 'Hidden', '-EncodedCommand', $probeEnc) -WindowStyle Hidden
} catch {
    Write-Host "Nao consegui abrir o navegador sozinho; acesse http://127.0.0.1:$Port quando aparecer 'server is listening'." -ForegroundColor Yellow
}

# llama-server escreve o log no stderr; isso nao e erro.
$ErrorActionPreference = 'Continue'
if ($loraFile) {
    Push-Location -LiteralPath $modelDir
    try { & $serverExe @llamaArgs } finally { Pop-Location }
} else {
    & $serverExe @llamaArgs
}
$serverExit = $LASTEXITCODE
if ($serverExit -ne 0) {
    Write-Host ''
    Write-Host "llama-server terminou com codigo $serverExit. Copie as ultimas linhas acima e me envie." -ForegroundColor Red
}
} finally { Close-HxGpuLease $hxGpuLease }
