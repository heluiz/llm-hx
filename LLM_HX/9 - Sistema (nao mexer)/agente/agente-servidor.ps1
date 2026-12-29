# LLM-HX Agente - servidor do modelo para o agente (llama-server com contexto grande, na porta do agente).
# Fica vigiando: desliga o modelo na pausa do pregao / quando voce pausa, e religa depois sozinho.
# Fechar esta janela desliga o modelo e libera a placa de video.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
# Obs.: variaveis do PowerShell NAO diferenciam maiusculas/minusculas - use nomes distintos.
param(
    [string] $Dir,        # pasta do modelo em C:\LLM\models (sem isso, mostra o menu)
    [int] $DonoPid = 0,   # so no inicio automatico: encerra quando a conversa terminar
    [switch] $Simular     # so mostra o comando que seria usado e sai (diagnostico)
)
. (Join-Path $PSScriptRoot 'agente-comum.ps1')
. (Join-Path $PSScriptRoot '..\gpu-lease.ps1')
$cfg = Get-AgConfig
$autoPick = -not $Dir   # sem -Dir explicito: pode trocar pela reserva se faltar RAM
if ($DonoPid) {
    $owner = Get-Process -Id $DonoPid -ErrorAction Stop
    if (Get-AgPauseReason) { exit 23 }
    $inputPipe = [Console]::OpenStandardInput()
    $stopSignal = $inputPipe.ReadAsync((New-Object byte[] 1), 0, 1)
    if (-not $Dir) { $Dir = "$($cfg.modeloPadrao)" }
    if (-not $Dir) { throw 'Defina modeloPadrao no config.json.' }
}

$serverExe = Join-Path (Join-Path $AgRoot 'llama.cpp') 'llama-server.exe'
if (-not (Test-Path $serverExe)) { throw 'O llama.cpp nao esta instalado. Rode "1 - Texto (LLMs)\INSTALAR-ATUALIZAR" primeiro.' }
$models = @(Get-AgModels)
if ($models.Count -eq 0) { throw "Nenhum modelo em $AgRoot\models. Rode INSTALAR-ATUALIZAR." }

# ---------- escolha do modelo
if ($Dir) {
    $model = $models | Where-Object { $_.Dir -eq $Dir } | Select-Object -First 1
    if (-not $model) { throw "Modelo '$Dir' nao encontrado em $AgRoot\models." }
} else {
    Write-Host ''
    Write-Host '=== Agente HX: escolha o modelo do agente ===' -ForegroundColor Cyan
    $defaultPick = 1
    $defaultDir = ''
    foreach ($wanted in @("$($cfg.modeloPadrao)", 'qwen36-35b-a3b')) {
        if ((-not $defaultDir) -and ($models | Where-Object { $_.Dir -eq $wanted })) { $defaultDir = $wanted }
    }
    for ($idx = 0; $idx -lt $models.Count; $idx++) {
        $item = $models[$idx]
        $speedTxt = ''
        if ($item.Tuned -and $item.Tuned.gen_tok_s) { $speedTxt = ", ~$($item.Tuned.gen_tok_s) tok/s" }
        $star = ' '
        if ($item.Dir -eq $defaultDir) { $star = '*'; $defaultPick = $idx + 1 }
        Write-Host ('  {0}{1}) {2}  ({3} GB{4})' -f $star, ($idx + 1), $item.Dir, $item.SizeGb, $speedTxt)
        if ($item.Nota) { Write-Host ('       {0}' -f $item.Nota) -ForegroundColor DarkGray }
    }
    # Modelos do catalogo que ainda nao foram baixados: aparecem como aviso (nao da para escolher ainda).
    $jaBaixados = @($models | ForEach-Object { $_.Dir })
    $faltando = @(Get-AgCatalogo | Where-Object { $jaBaixados -notcontains $_.Dir })
    if ($faltando.Count -gt 0) {
        Write-Host ''
        Write-Host '  Ainda nao baixados (rode "1 - Texto (LLMs)\INSTALAR-ATUALIZAR"):' -ForegroundColor DarkGray
        foreach ($miss in $faltando) {
            Write-Host ('     - {0}' -f $miss.Dir) -ForegroundColor DarkGray
            if ($miss.Nota) { Write-Host ('         {0}' -f $miss.Nota) -ForegroundColor DarkGray }
        }
    }
    $answer = Read-Host ('Numero do modelo [Enter = {0}]' -f $defaultPick)
    $pickNum = $defaultPick
    if ($answer -match '^\s*\d+\s*$') { $pickNum = [int]$answer; $autoPick = $false }
    if (($pickNum -lt 1) -or ($pickNum -gt $models.Count)) { throw "Opcao invalida: $answer" }
    $model = $models[$pickNum - 1]
}

# ---------- cabe na RAM? (so ao abrir a janela: nao troca o modelo no meio de uma sessao nem nas religadas)
$freeRamGb = 0
try { $freeRamGb = (Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop).FreePhysicalMemory / 1MB } catch { }
$vramGb = 0
try { $vramGb = [double](@(& nvidia-smi.exe --query-gpu=memory.total --format=csv,noheader,nounits)[0]) / 1024 } catch { }
$spareDirs = @('qwen38-35b-a3b-apex', 'qwen36-35b-a3b')
if ($cfg.modelosReserva) { $spareDirs = @($cfg.modelosReserva) }
$ramPick = Select-AgModeloPorRam $models $model $freeRamGb $vramGb $spareDirs ($autoPick -and ($cfg.trocarModeloSeFaltarRam -ne $false))
$model = $ramPick.Modelo
if ($ramPick.Aviso) { Write-Host $ramPick.Aviso -ForegroundColor Yellow }

# ---------- argumentos (mesma base do run-model.ps1, com contexto do agente; visao se o modelo tiver o leitor)
$port = [int]$cfg.porta
$ctx  = [int]$cfg.contexto
$threadCount = '8'
$tunedArgs = @()
$tunedLoadMode = ''
$ramNeedMiB = 0
if ($model.Tuned) {
    if ($model.Tuned.fitTarget) { $tunedArgs += @('--fit-target', "$($model.Tuned.fitTarget)") }
    if ($model.Tuned.ubatch)    { $tunedArgs += @('-ub', "$($model.Tuned.ubatch)") }
    if ($model.Tuned.threads)   { $threadCount = "$($model.Tuned.threads)" }
    # Cache dos especialistas na placa (medido pelo OTIMIZAR; o fitTarget salvo ja reserva o espaco dele).
    if ($model.Tuned.moeCacheMiB -and ([int]$model.Tuned.moeCacheMiB -gt 0)) { $tunedArgs += @('--moe-cache-mib', "$([int]$model.Tuned.moeCacheMiB)") }
    if ($model.Tuned.loadMode -and ($model.Preset -notlike 'qwen4*')) { $tunedLoadMode = "$($model.Tuned.loadMode)"; $ramNeedMiB = [int]$model.Tuned.ramMiB + 2048 }
}
# RAM para guardar conversas ja lidas (o llama.cpp usaria 8 GB). Com 32 GB e o modelo de 21 GB, 2 GB bastam
# e o resto fica para o modelo, a distro e o NinjaTrader.
$cacheRamMiB = 2048
$cacheRamTxt = Get-AgCfgValue $cfg 'cacheRam' '2048'
if ($cacheRamTxt -match '^-?\d+$') { $cacheRamMiB = [int]$cacheRamTxt }
if (($model.Preset -like 'qwen4*') -and ($cacheRamMiB -ne 0)) { $cacheRamMiB = 256 }   # valor da bateria: o cache disputa o limite de RAM do Qwen4
$srvLog = Join-Path $AgLogs ('servidor-{0}.log' -f $model.Dir)
$outFile = Join-Path $AgLogs 'servidor-console-out.txt'
$errFile = Join-Path $AgLogs 'servidor-console-err.txt'
$baseArgs = @(
    '-m', $model.File.FullName,
    '-a', $model.Dir,                               # nome que o agente ve em /v1/models
    '--host', '127.0.0.1', '--port', "$port",
    '-c', "$ctx",                                   # contexto grande: agente le arquivos e saidas de comandos
    '--fit', 'on',
    '--parallel', '1',
    '--cache-ram', "$cacheRamMiB",
    '--threads', $threadCount,
    '--jinja',                                      # necessario para o modelo chamar ferramentas
    '--log-file', $srvLog
)
$baseArgs += $tunedArgs
if ($model.Preset -like 'qwen4*') {   # qwen4 e qwen4h (Heretic)
    # Qwen4: tabela de n-gramas no SSD (lida aos pedacos); cache de contexto e MTP conforme o OTIMIZAR.
    $baseArgs += @('--load-mode', 'mmap', '--lazy-mode', 'on')   # sem -ot: com ele o --fit desiste (veja tune.ps1)
    if ($model.Tuned -and $model.Tuned.kvq8) { $baseArgs += @('--cache-type-k', 'q8_0', '--cache-type-v', 'q8_0') }
    $mtpN = 1
    if ($model.Preset -eq 'qwen4h') { $mtpN = 0 }   # Heretic: sem cabeca MTP no arquivo
    if ($model.Tuned -and ($null -ne $model.Tuned.mtp)) { $mtpN = [int]$model.Tuned.mtp }
    if ($mtpN -gt 0) { $baseArgs += @('--spec-type', 'draft-mtp', '--spec-draft-n-max', "$mtpN") }
} else {
    # Pontos de retorno da conversa: o padrao (32, de 63 MB no APEX) gasta 2 GB de RAM. Com 8, a conversa de 21 turnos
    # teve a mesma nota, tempo e releitura. No Qwen4 fica o padrao: nao foi medido.
    $baseArgs += @('--cache-type-k', 'q8_0', '--cache-type-v', 'q8_0', '--ctx-checkpoints', '8')
}
$baseArgs += (Get-AgSamplingArgs $model.Preset)
$baseArgs += (Get-AgLoraArgs $model)   # adaptador LoRA, se houver (o servidor roda na pasta do modelo)
# Visao (fotos e prints anexados as tarefas): o leitor de imagens fica na CPU (--no-mmproj-offload) e nao gasta
# a VRAM do modelo; cada imagem usa no maximo visaoMaxTokens tokens (foto grande nao estoura o contexto).
$mmprojFile = Get-AgMmproj $model $cfg
$imgTokens = Get-AgCfgValue $cfg 'visaoMaxTokens' '1536'
if ($mmprojFile) {
    $baseArgs += @('--mmproj', $mmprojFile.FullName, '--no-mmproj-offload')
    if ($imgTokens -match '^\d+$') { $baseArgs += @('--image-max-tokens', $imgTokens) }
}
if ("$($cfg.raciocinio)" -eq 'desligado') { $baseArgs += @('--reasoning', 'off') }
else {
    # Freio: as vezes o modelo pensa em circulos ate gastar a resposta inteira (medido: 8.192 tokens, 3 minutos, nada
    # respondido). No trabalho normal ele pensa ate uns 2.400. No teto, para de pensar e responde.
    $thinkMax = '4096'
    if ($model.Preset -like 'qwen4*') { $thinkMax = '12288' }   # resposta de ate 16.384 no Qwen4
    $baseArgs += @('--reasoning-budget', $thinkMax, '--reasoning-budget-message', ' Chega de pensar: vou agir agora.')
}

$tplPaths = Get-AgTemplatePaths $model
$tplState = Get-AgTemplateState $model
function Get-StartArgs {
    $startArgs = @($baseArgs)
    $freeMiB = $null
    try { $freeMiB = [int]((Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop).FreePhysicalMemory / 1024) } catch { }
    if ($freeMiB -and ($vramGb -gt 0)) {
        $startArgs[[array]::IndexOf($startArgs, '--cache-ram') + 1] = "$(Get-AgCacheRamMiB ($freeMiB / 1024) (Get-AgRamNeedGb $model $vramGb) $cacheRamMiB)"
    }
    if ($tplState -eq 'corrigido') { $startArgs += @('--chat-template-file', $tplPaths.Jinja) }
    if ($tunedLoadMode) {
        # Modo "RAM" so se houver memoria livre agora (NinjaTrader aberto pode estar usando); senao fica no mmap.
        if (($null -eq $freeMiB) -or ($freeMiB -ge $ramNeedMiB)) { $startArgs += @('--load-mode', $tunedLoadMode) }
    }
    return ,$startArgs
}

if ($Simular) {
    Write-Host "Modelo  : $($model.Dir)  ($($model.SizeGb) GB)"
    Write-Host "Comando : `"$serverExe`" $(ConvertTo-AgArgString (Get-StartArgs))"
    Write-Host "Pasta   : $($model.File.DirectoryName)"
    $ramTxt = $ramPick.Aviso
    if (-not $ramTxt) { $ramTxt = '{0:N1} GB livres, {1:N1} GB de VRAM: modelo mantido' -f $freeRamGb, $vramGb }
    Write-Host "RAM     : $ramTxt"
    $visaoTxt = 'desligada (modelo sem leitor de imagens ou "visao": "desligada" no config.json)'
    if ($mmprojFile) { $visaoTxt = "$($mmprojFile.Name) na CPU, ate $imgTokens tokens por imagem" }
    Write-Host "Visao   : $visaoTxt"
    Write-Host "Molde   : $tplState (corrigido = aceita as mensagens de sistema do OpenCode e do Claude Code)"
    Write-Host ("Agora   : pausa do pregao = {0}; pausado por voce = {1}" -f (Test-AgPregao $cfg (Get-Date)), (Test-Path $AgPauseFlag))
    exit 0
}

# ---------- preparo
# Uma janela de servidor por vez (duas brigariam pela mesma porta e pela placa de video).
$createdNew = $false
$serverMutex = New-Object System.Threading.Mutex($true, 'Local\AgenteHX-Servidor', [ref]$createdNew)
if (-not $createdNew) {
    if ($DonoPid) { exit 24 }
    Write-Host 'Ja tem uma janela do 1-LIGAR-SERVIDOR aberta. Use aquela (ou feche-a antes de abrir outra).' -ForegroundColor Yellow
    exit 1
}
if ($DonoPid -and (Get-Process -Name llama-server,llama-bench -ErrorAction SilentlyContinue)) { exit 24 }
# Sobra de uma janela antiga na porta do agente: sai antes da trava, que recusa qualquer llama-server carregado.
foreach ($leftover in (Get-AgLlamaProcs $port).Agent) {
    Stop-Process -Id $leftover.ProcessId -Force -ErrorAction SilentlyContinue
    # Wait-Process volta antes de o Windows terminar de soltar a memoria da placa; a trava ainda veria o processo.
    for ($w = 0; ($w -lt 60) -and (Get-Process -Id $leftover.ProcessId -ErrorAction SilentlyContinue); $w++) { Start-Sleep -Milliseconds 250 }
}
try { $hxGpuLease = Open-HxGpuLease $AgRoot 'legacy-developer' }
catch {
    if ($DonoPid) { exit 24 }
    Write-Host $_.Exception.Message -ForegroundColor Yellow
    exit 1
}
$srvProc = $null
try {
if (-not $DonoPid) { $host.UI.RawUI.WindowTitle = "Agente HX - servidor ($($model.Dir), porta $port)" }
$procs = Get-AgLlamaProcs $port
if ($DonoPid -and (@($procs.Agent).Count + @($procs.Other).Count)) { exit 24 }
if (@($procs.Other).Count -gt 0) {
    Write-Host 'ATENCAO: tem um modelo de chat aberto (atalhos de "1 - Texto"). Feche a janela dele:' -ForegroundColor Yellow
    Write-Host '         a placa de video aguenta um modelo por vez.' -ForegroundColor Yellow
}
try {
    $battery = Get-CimInstance -ClassName Win32_Battery -ErrorAction Stop | Select-Object -First 1
    if ($battery -and $battery.BatteryStatus -eq 1) { Write-Host 'ATENCAO: notebook na BATERIA - ligue o carregador para rodar por horas.' -ForegroundColor Yellow }
} catch { }
# Impede o Windows de suspender enquanto esta janela estiver aberta (a tela ainda pode apagar).
try {
    Add-Type -Namespace LlmHx -Name Energia -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);' -ErrorAction Stop
    [void][LlmHx.Energia]::SetThreadExecutionState([uint32]2147483649)   # ES_CONTINUOUS + ES_SYSTEM_REQUIRED
} catch {
    Write-Host 'Aviso: nao consegui impedir a suspensao automatica do Windows.' -ForegroundColor Yellow
}

$pausa = $cfg.pausaPregao
Write-Host ''
Write-Host "Modelo  : $($model.Dir)  ($($model.SizeGb) GB)  |  contexto $ctx tokens  |  porta $port" -ForegroundColor Cyan
if ($mmprojFile) { Write-Host 'Visao   : le imagens (fotos e prints anexados; o leitor fica na CPU)' -ForegroundColor Cyan }
if ($pausa -and $pausa.ativa) {
    Write-Host "Pregao  : desliga sozinho em $($pausa.dias), das $($pausa.inicio) as $($pausa.fim) (mude em 9 - Sistema\agente\config.json)" -ForegroundColor Cyan
}
Write-Host 'Feche esta janela para desligar o modelo e liberar a placa de video.' -ForegroundColor Yellow
Write-Host ''

function Write-Status([string]$Text, [string]$Color = 'Gray') {
    $line = '[{0:dd/MM HH:mm}] {1}' -f (Get-Date), $Text
    Write-Host $line -ForegroundColor $Color
    Add-Content -Path (Join-Path $AgLogs 'servidor-historico.txt') -Value $line
}

# ---------- vigia
$lastState = ''
$readyShown = $false
$crashTimes = New-Object System.Collections.ArrayList
$cooldownUntil = [datetime]::MinValue
    while (-not $DonoPid -or (-not $owner.HasExited -and -not $stopSignal.IsCompleted)) {
        $now = Get-Date
        $reason = ''
        if (Test-Path $AgPauseFlag) { $reason = 'pausado por voce (6-PAUSAR-OU-CONTINUAR)' }
        elseif (Test-AgPregao $cfg $now) { $reason = "pausa do pregao (volta as $($pausa.fim))" }
        elseif ($cfg.pausarSeNinjaTraderAberto -and (Get-Process -Name 'NinjaTrader' -ErrorAction SilentlyContinue)) { $reason = 'NinjaTrader aberto' }
        elseif ($now -lt $cooldownUntil) { $reason = ('o modelo caiu varias vezes; nova tentativa as {0:HH:mm}' -f $cooldownUntil) }

        # A trava da placa foi solta na pausa: pega de novo antes de religar (ou espera quem estiver usando).
        if (-not $reason -and -not $hxGpuLease) {
            try { $hxGpuLease = Open-HxGpuLease $AgRoot 'legacy-developer' } catch { $reason = $_.Exception.Message }
        }

        $isRunning = ($null -ne $srvProc) -and (-not $srvProc.HasExited)
        if (($null -ne $srvProc) -and $srvProc.HasExited) {
            # caiu sozinho (nao fomos nos que paramos)
            $exitCode = $null
            try { $exitCode = $srvProc.ExitCode } catch { }
            $exitTxt = "$exitCode"
            if ($exitCode -eq -1073741510) { $exitTxt = "$exitCode = fechado por Ctrl+C ou junto com a janela" }
            Write-Status ("o llama-server fechou sozinho (codigo {0}). Ultimas linhas do log:" -f $exitTxt) 'Red'
            foreach ($tailFile in @($srvLog, $errFile)) {
                if (Test-Path $tailFile) {
                    Get-Content $tailFile -Tail 8 | ForEach-Object {
                        Write-Host "   $_" -ForegroundColor DarkGray
                        Add-Content -Path (Join-Path $AgLogs 'servidor-historico.txt') -Value "      $_"
                    }
                }
            }
            [void]$crashTimes.Add($now)
            $recent = @($crashTimes | Where-Object { $_ -gt $now.AddMinutes(-15) })
            if ($recent.Count -ge 3) {
                $cooldownUntil = $now.AddMinutes(15)
                $crashTimes.Clear()
            }
            $srvProc = $null
            $isRunning = $false
            $lastState = ''
            continue
        }

        if ($reason) {
            if ($isRunning) {
                Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
                try { [void]$srvProc.WaitForExit(30000) } catch { }
                $srvProc = $null
            }
            Close-HxGpuLease $hxGpuLease   # pausado: imagem, voz ou chat podem usar a placa
            $hxGpuLease = $null
            $state = "DESLIGADO - $reason"
            $readyShown = $false
            if ($DonoPid) { [Console]::WriteLine("HX_WAIT $reason") }
        } else {
            if (-not $isRunning) {
                if ((Test-Path $srvLog) -and ((Get-Item $srvLog).Length -gt 0)) {
                    Move-Item -LiteralPath $srvLog -Destination ($srvLog -replace '\.log$', '.anterior.log') -Force -ErrorAction SilentlyContinue
                }
                $srvProc = Start-Process -FilePath $serverExe -ArgumentList (ConvertTo-AgArgString (Get-StartArgs)) -NoNewWindow -PassThru -WorkingDirectory $model.File.DirectoryName `
                    -RedirectStandardOutput $outFile -RedirectStandardError $errFile
                try { $null = $srvProc.Handle } catch { }
                if (($model.Preset -like 'qwen4*') -and -not (Set-AgTetoRam $srvProc $AgTetoQwen4MiB)) {
                    Write-Status 'nao consegui limitar a RAM do Qwen4: o PC pode ficar sem memoria (feche programas ou use o APEX)' 'Yellow'
                }
                $tetoMiB = $AgTetoQwen4MiB
                Set-HxGpuChild $hxGpuLease $srvProc.Id
                try { $srvProc.PriorityClass = [System.Diagnostics.ProcessPriorityClass]::BelowNormal } catch { }   # NinjaTrader na frente
                $readyShown = $false
            }
            if ($model.Preset -like 'qwen4*') {
                $livreMiB = 0
                try { $livreMiB = (Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop).FreePhysicalMemory / 1KB; $srvProc.Refresh() } catch { }
                $ninjaAberto = [bool](Get-Process -Name 'NinjaTrader' -ErrorAction SilentlyContinue)
                $novoTeto = Get-AgTetoQwen4 $ninjaAberto $livreMiB ($srvProc.WorkingSet64 / 1MB) $tetoMiB
                if (($novoTeto -ne $tetoMiB) -and (Set-AgTetoRam $srvProc $novoTeto)) {
                    Write-Status ('limite de RAM do Qwen4: {0} GB{1}' -f ($novoTeto / 1024), $(if ($ninjaAberto) { ' (NinjaTrader aberto)' }))
                    $tetoMiB = $novoTeto
                }
            }
            $state = 'LIGANDO (carregando o modelo...)'
            if (Test-AgServer $port) { $state = "LIGADO e pronto em http://127.0.0.1:$port" }
            if (($state -like 'LIGADO*') -and ($tplState -eq 'desconhecido')) {
                $tplCheck = Update-AgTemplateFromServer $model $port
                if ($tplCheck -eq 'corrigido') {
                    $tplState = 'corrigido'
                    Write-Status 'molde de conversa do modelo corrigido (OpenCode e Claude Code mandam mais de uma mensagem de sistema); religando uma vez...' 'Yellow'
                    Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
                    try { [void]$srvProc.WaitForExit(30000) } catch { }
                    $srvProc = $null
                    $lastState = ''
                    Start-Sleep -Seconds 2
                    continue
                }
                if ($tplCheck -eq 'sem-correcao') { $tplState = 'sem-correcao' }
            }
        }
        if ($DonoPid -and -not $readyShown -and ($state -like 'LIGADO*')) {
            [Console]::WriteLine('HX_READY')
            $readyShown = $true
        }
        if ($state -ne $lastState) {
            $stateColor = 'Gray'
            if ($state -like 'LIGADO*') { $stateColor = 'Green' } elseif ($state -like 'DESLIGADO*') { $stateColor = 'Yellow' }
            Write-Status "servidor $state" $stateColor
            $lastState = $state
        }
        $waitSec = 20
        if ($model.Preset -like 'qwen4*') { $waitSec = 5 }   # devolve a RAM logo que o NinjaTrader abre
        if ($state -like 'LIGANDO*') { $waitSec = 3 }
        if ($DonoPid) { [void]$stopSignal.Wait($waitSec * 1000) }
        else { Start-Sleep -Seconds $waitSec }
    }
} finally {
    try {
        if (($null -ne $srvProc) -and (-not $srvProc.HasExited)) {
            Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
            [void]$srvProc.WaitForExit(5000)
        }
    } finally {
        if (Get-Command Write-Status -ErrorAction SilentlyContinue) {
            try { Write-Status 'servidor DESLIGADO - janela do servidor encerrada' 'Yellow' } catch { }
        }
        Close-HxGpuLease $hxGpuLease
    }
}
