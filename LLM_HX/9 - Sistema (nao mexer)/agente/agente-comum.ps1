# LLM-HX Agente - funcoes comuns. Os outros scripts carregam este com:  . (Join-Path $PSScriptRoot 'agente-comum.ps1')
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII (5.1 le .ps1 sem BOM como ANSI).
# Obs.: variaveis do PowerShell NAO diferenciam maiusculas/minusculas - use nomes distintos.

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$env:WSL_UTF8 = '1'      # faz o wsl.exe responder em UTF-8 (sem isso vem UTF-16 e a leitura quebra)
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }   # e o PowerShell le essa saida como UTF-8

$AgKit = $PSScriptRoot                                   # ...\9 - Sistema (nao mexer)\agente
$AgRoot = 'C:\LLM'
if ($env:LLMHX_ROOT) { $AgRoot = $env:LLMHX_ROOT }       # apenas para testes
$AgLogs = Join-Path $AgKit 'logs'
New-Item -ItemType Directory -Force -Path $AgLogs | Out-Null
$AgPauseFlag = Join-Path $AgKit 'PAUSADO.flag'
$AgWslUser = 'agente'
$AgWslKit  = '/opt/agente-hx'
$AgWslProj = '/home/agente/projetos'

function Say([string]$Msg, [string]$Color = 'Cyan') {
    Write-Host ''
    Write-Host ">>> $Msg" -ForegroundColor $Color
}

function Get-AgConfig {
    $cfgPath = Join-Path $AgKit 'config.json'
    if (-not (Test-Path $cfgPath)) { throw "Nao achei o arquivo de configuracao: $cfgPath" }
    try {
        $cfgObj = Get-Content -Path $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        throw "O config.json tem erro de digitacao (virgula ou aspas faltando?): $($_.Exception.Message)"
    }
    return $cfgObj
}

# Roda o wsl.exe e devolve codigo + texto. Nao lanca erro (stderr de programa nativo no PS 5.1 viraria excecao).
function Invoke-Wsl([string[]]$WslArgs) {
    $ErrorActionPreference = 'Continue'
    $outLines = & wsl.exe @WslArgs 2>&1
    $exitCode = $LASTEXITCODE
    $joined = (@($outLines) | ForEach-Object { "$_" }) -join "`n"
    $joined = $joined -replace "`0", ''
    return [pscustomobject]@{ Code = $exitCode; Text = $joined }
}

# Impressao digital dos scripts do kit (pasta wsl): diz se a copia dentro da distro esta em dia.
function Get-AgKitHash {
    $wslDir = Join-Path $AgKit 'wsl'
    $sb = New-Object System.Text.StringBuilder
    Get-ChildItem -LiteralPath $wslDir -Recurse -File | Sort-Object -Property FullName | ForEach-Object {
        $relPath = $_.FullName.Substring($wslDir.Length).TrimStart('\') -replace '\\', '/'
        $fileHash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        [void]$sb.Append("$relPath $fileHash`n")
    }
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    $digest = $hasher.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($sb.ToString()))
    return (($digest | ForEach-Object { $_.ToString('x2') }) -join '')
}
# Valor do config.json com padrao (chaves novas podem nao existir no config.json de quem ja instalou).
function Get-AgCfgValue($CfgObj, [string]$Name, [string]$Default) {
    $cfgValue = $CfgObj.$Name
    if (($null -eq $cfgValue) -or ("$cfgValue" -eq '')) { return $Default }
    return "$cfgValue"
}
# Carimbo dos extras (plugins/MCPs): arquivos de wsl\extras + versoes pedidas. Mudou = reinstala.
function Get-AgExtrasStamp($CfgObj) {
    $extrasDir = Join-Path (Join-Path $AgKit 'wsl') 'extras'
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append(("node={0} rea={1}`n" -f (Get-AgCfgValue $CfgObj 'versaoNode' '24'), (Get-AgCfgValue $CfgObj 'versaoRea' '6.5.0')))
    if (Test-Path -LiteralPath $extrasDir) {
        Get-ChildItem -LiteralPath $extrasDir -Recurse -File | Sort-Object -Property FullName | ForEach-Object {
            $relPath = $_.FullName.Substring($extrasDir.Length).TrimStart('\') -replace '\\', '/'
            [void]$sb.Append("$relPath $((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)`n")
        }
    }
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    $digest = $hasher.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($sb.ToString()))
    return (($digest | ForEach-Object { $_.ToString('x2') }) -join '')
}
function Test-AgScriptsAtualizados([string]$DistroName) {
    $stamp = Invoke-Wsl @('-d', $DistroName, '--cd', '~', '-e', 'cat', "$AgWslKit/.versao-kit")
    if ($stamp.Code -ne 0) { return $false }
    return ("$($stamp.Text)".Trim() -eq (Get-AgKitHash))
}
function Test-AgDistro([string]$DistroName) {
    $listing = Invoke-Wsl @('--list', '--quiet')
    if ($listing.Code -ne 0) { return $false }
    $names = @($listing.Text -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    return ($names -contains $DistroName)
}

# Caminho do Windows para a pasta de projetos dentro da distro (\\wsl.localhost\... ou \\wsl$\...).
function Get-AgUncProjetos([string]$DistroName) {
    foreach ($prefix in @('\\wsl.localhost\', '\\wsl$\')) {
        $candidate = $prefix + $DistroName + '\home\' + $AgWslUser + '\projetos'
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    return ('\\wsl.localhost\' + $DistroName + '\home\' + $AgWslUser + '\projetos')
}

# Modelos de C:\LLM\models: arquivo principal = maior .gguf que nao seja mmproj nem cabeca MTP (mesma regra do run-model.ps1).
function Get-AgModelInfo([string]$DirName) {
    $preset = 'qwen'
    $nota = ''
    $modificado = ($DirName -match 'heretic|abliterated|uncensored|apex')
    if ($DirName -match 'gpt-oss') {
        $preset = 'gptoss'
        if ($modificado) { $nota = 'GPT-OSS destravado (merge experimental): menos previsivel e erra mais nas ferramentas' }
        else { $nota = 'GPT-OSS oficial (OpenAI): MoE rapido, bom para alternar' }
    }
    elseif ($DirName -eq 'nemotron-3.5-lightning-30b-a3b') {
        $preset = 'nemotron'
        $nota = 'NVIDIA Nemotron 3.5 Lightning: modelo de texto com raciocinio e chamadas de ferramenta'
    }
    elseif ($DirName -match '^qwen4') {
        $preset = 'qwen4'
        if ($modificado) { $preset = 'qwen4h'; $nota = 'Qwen 4 sem censura (Heretic): menos recusas; reserva do oficial, fez 3/3 nas tarefas grandes' }
        else { $nota = 'Qwen 4 oficial (dez/2026): PADRAO do agente; fez 3/3 nas tarefas grandes' }
    }
    elseif ($DirName -match 'coder') {
        $preset = 'coder'
        if ($modificado) { $nota = 'especialista em codigo, versao destravada (abliterated): erra mais nas ferramentas que a oficial' }
        else { $nota = 'especialista em codigo da Qwen (oficial): chama ferramentas bem' }
    }
    elseif ($DirName -eq 'qwen36-35b-a3b') { $nota = 'Qwen 3.6 oficial (2026): reserva do Qwen4; chama ferramentas sem erro' }
    elseif ($DirName -match '^gemma') { $preset = 'gemma'; $nota = 'o mais rapido, porem o menos capaz em tarefas longas' }
    elseif ($DirName -match 'qwen36') { $nota = 'versao modificada (abliterated): erra mais nas ferramentas que a oficial' }
    elseif ($DirName -match 'apex') { $nota = 'versao modificada (abliterated), mais leve na RAM; pode se repetir em respostas longas' }
    return [pscustomobject]@{ Preset = $preset; Nota = $nota }
}

# Modelos que o projeto sabe baixar (lidos do plano do setup.ps1), com a nota de cada um.
# Serve para o menu do servidor mostrar tambem os que ainda nao foram baixados.
function Get-AgCatalogo {
    $setupPath = Join-Path (Split-Path $AgKit -Parent) 'setup.ps1'
    $catalogo = @()
    if (Test-Path -LiteralPath $setupPath) {
        foreach ($line in (Get-Content -LiteralPath $setupPath)) {
            if ($line -match "Dir\s*=\s*'([^']+)'") {
                $dir = $Matches[1]
                $catalogo += [pscustomobject]@{ Dir = $dir; Nota = (Get-AgModelInfo $dir).Nota }
            }
        }
    }
    return $catalogo
}

function Get-AgModels {
    $modelsRoot = Join-Path $AgRoot 'models'
    $found = @()
    if (-not (Test-Path $modelsRoot)) { return $found }
    foreach ($modelFolder in (Get-ChildItem -Path $modelsRoot -Directory | Sort-Object Name)) {
        $mainFile = Get-ChildItem -Path $modelFolder.FullName -Filter '*.gguf' -File |
            Where-Object { ($_.Name -notmatch 'mmproj') -and ($_.Name -notmatch '^mtp') } |
            Sort-Object Length -Descending | Select-Object -First 1
        if (-not $mainFile) { continue }
        # Modelo dividido (-00001-of-00002): o tamanho e a soma de todos os arquivos.
        $totalBytes = $mainFile.Length
        if ($mainFile.Name -match '^(.+)-\d{5}-of-\d{5}\.gguf$') {
            $shardName = '^' + [regex]::Escape($Matches[1]) + '-\d{5}-of-\d{5}\.gguf$'
            $totalBytes = (Get-ChildItem -Path $modelFolder.FullName -Filter '*.gguf' -File |
                Where-Object { $_.Name -match $shardName } | Measure-Object Length -Sum).Sum
        }
        $tunedObj = $null
        $tunedPath = Join-Path (Join-Path $AgRoot 'tuned') "$($modelFolder.Name).json"
        if (Test-Path $tunedPath) {
            try { $tunedObj = Get-Content -Path $tunedPath -Raw | ConvertFrom-Json } catch { $tunedObj = $null }
        }
        $meta = Get-AgModelInfo $modelFolder.Name
        # Qwen4: a tabela de n-gramas (10,7 GB) fica no SSD, fora da RAM. O leitor de imagens fica na RAM.
        $eyes = Get-ChildItem -Path $modelFolder.FullName -Filter 'mmproj*.gguf' -File | Select-Object -First 1
        $loadGb = $totalBytes / 1GB
        if ($meta.Preset -like 'qwen4*') { $loadGb = [math]::Max(0, $loadGb - 10.7) }
        if ($eyes) { $loadGb += $eyes.Length / 1GB }
        $found += [pscustomobject]@{
            Dir = $modelFolder.Name; File = $mainFile; SizeGb = [math]::Round($totalBytes / 1GB, 1)
            CargaGb = [math]::Round($loadGb, 1)
            Preset = $meta.Preset; Nota = $meta.Nota; Tuned = $tunedObj
        }
    }
    return $found
}

# RAM que o modelo ocupa sem o cache de conversas. O +3 GB (contexto e folga) vem de medida: o APEX ocupou
# 9 a 10,5 GB, e a conta da 9,8.
# Qwen4: com o limite de 8 GB (Set-AgTetoRam) bastam 18 GB livres; os 10 a mais sao da distro com os servicos ligados e folga.
function Get-AgRamNeedGb($Model, [double]$VramGb) {
    $needGb = [math]::Max(0, $Model.CargaGb - $VramGb) + 3
    if ($Model.Preset -like 'qwen4*') { $needGb = [math]::Min($needGb, 18) }
    return $needGb
}

# Cache de conversas (--cache-ram): cresce ate o limite do config.json, mas deixa 2,5 GB livres para o Windows.
function Get-AgCacheRamMiB([double]$FreeGb, [double]$NeedGb, [int]$MaxMiB) {
    if (($FreeGb -le 0) -or ($MaxMiB -le 0)) { return $MaxMiB }
    return [int][math]::Min($MaxMiB, [math]::Max(256, ($FreeGb - $NeedGb - 2.5) * 1024))
}

# Limite rigido de RAM no processo do modelo. O arquivo e lido por mapeamento: o que passa do limite volta ao cache
# do Windows (memoria disponivel) e e relido do SSD. Sem isso o Qwen4 chega a 19 GB e deixa o PC com 0,1 GB livre.
# Medido (tokens/s), 8 e 10 GB: oficial 26 e 24 a 29; Heretic 31 e 33. Devolve $true se o Windows aceitou.
$AgTetoQwen4MiB = 8192
# Com o NinjaTrader fechado o limite sobe ate 14 GB (medido: 37 a 39 tokens/s, contra 21 a 22 com 8 GB), em passos
# de 1 GB e so com a RAM que sobra acima de 3 GB livres. NinjaTrader aberto ou sem medida: volta a 8 GB.
function Get-AgTetoQwen4([bool]$NinjaAberto, [double]$LivreMiB, [double]$ModeloMiB, [int]$AtualMiB) {
    if ($NinjaAberto -or ($LivreMiB -le 0)) { return $AgTetoQwen4MiB }
    $sobra = $ModeloMiB + $LivreMiB - 3072
    if ($sobra -ge $AtualMiB) { $sobra = [math]::Max($AtualMiB, $sobra - 512) }   # folga para nao ficar subindo e descendo
    return [int][math]::Min(14336, [math]::Max($AgTetoQwen4MiB, [math]::Floor($sobra / 1024) * 1024))
}
function Set-AgTetoRam($Proc, [int]$MiB) {
    try {
        Add-Type -Namespace LlmHx -Name Memoria -ErrorAction Stop -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool SetProcessWorkingSetSizeEx(System.IntPtr h, System.IntPtr min, System.IntPtr max, uint flags);'
        return [LlmHx.Memoria]::SetProcessWorkingSetSizeEx($Proc.Handle, [IntPtr][int64]200MB, [IntPtr][int64]($MiB * 1MB), [uint32]6)   # 6 = maximo rigido, minimo flexivel
    } catch { return $false }
}

# Modelo que nao cabe na RAM fica lento e deixa o PC sem memoria. Decide so com o que recebe (testavel).
# Sem medida (0), nao mexe.
function Select-AgModeloPorRam($Models, $Escolhido, [double]$RamGb, [double]$VramGb, [string[]]$Reservas, [bool]$PodeTrocar) {
    $result = [pscustomobject]@{ Modelo = $Escolhido; Aviso = '' }
    $needGb = Get-AgRamNeedGb $Escolhido $VramGb
    if (($RamGb -le 0) -or ($VramGb -le 0) -or ($needGb -le $RamGb)) { return $result }
    $lack = 'Falta RAM para {0}: precisa de {1:N1} GB livres e ha {2:N1} GB.' -f $Escolhido.Dir, $needGb, $RamGb
    if (-not $PodeTrocar) {
        $result.Aviso = "$lack Modelo mantido (vai ficar lento)."
        return $result
    }
    foreach ($name in $Reservas) {
        $spare = $Models | Where-Object { $_.Dir -eq $name } | Select-Object -First 1
        if ($spare -and ((Get-AgRamNeedGb $spare $VramGb) -le $RamGb)) {
            $result.Modelo = $spare
            $result.Aviso = "$lack Usando a reserva $($spare.Dir)."
            return $result
        }
    }
    $result.Aviso = "$lack Nenhuma reserva cabe: mantido $($Escolhido.Dir) (vai ficar lento)."
    return $result
}

# ---------- molde de conversa (chat template) corrigido
# Os moldes do Qwen 3.5 em diante recusam uma 2a mensagem de sistema ("System message must be at the
# beginning") e o OpenCode e o Claude Code mandam mais de uma: o servidor respondia erro 500 e o agente
# ficava repetindo o pedido. A correcao poe cada mensagem extra no lugar em que ela chegou, como um bloco
# de sistema; o comeco da conversa nao muda, entao o servidor continua reaproveitando o que ja leu.
$AgTemplates = Join-Path $AgKit 'templates'
function Get-AgCount([string]$Text, [string]$Part) {
    if (-not $Part) { return 0 }
    return [int](($Text.Length - $Text.Replace($Part, '').Length) / $Part.Length)
}
function Get-AgTemplateFix([string]$TemplateText) {
    # Devolve o molde corrigido, ou $null se ele nao tem a regra (ou tem um formato que nao conheco).
    $ruleFrom = "{{- raise_exception('System message must be at the beginning.') }}"
    $ruleTo = "{{- '<|im_start|>system\n' + content + '<|im_end|>\n' }}"
    $roleFrom = '{%- if message.role == "system" %}'
    $roleTo = '{%- if message.role == "system" or message.role == "developer" %}'
    $itemFrom = "{{- raise_exception('Unexpected item type in content.') }}"
    $itemTo = "{{- '' }}"
    $mustHave = '{%- set content = render_content(message.content, true)|trim %}'
    if ((-not $TemplateText) -or (-not $TemplateText.Contains($ruleFrom)) -or (-not $TemplateText.Contains($mustHave))) { return $null }
    $fixedText = $TemplateText.Replace($ruleFrom, $ruleTo)
    if ((Get-AgCount $fixedText $roleFrom) -eq 1) { $fixedText = $fixedText.Replace($roleFrom, $roleTo) }
    $fixedText = $fixedText.Replace($itemFrom, $itemTo)
    return "{# Agente HX: molde corrigido - aceita mensagens de sistema no meio da conversa (OpenCode, Claude Code) #}`n" + $fixedText
}
function Get-AgTemplatePaths($ModelObj) {
    return [pscustomobject]@{
        Jinja = (Join-Path $AgTemplates "$($ModelObj.Dir).jinja")
        Origem = (Join-Path $AgTemplates "$($ModelObj.Dir).origem.txt")
        Chave = ('{0}|{1}' -f $ModelObj.File.Name, $ModelObj.File.Length)
    }
}
function Get-AgTemplateState($ModelObj) {
    # corrigido = usar o .jinja; sem-correcao = o molde do modelo ja serve; desconhecido = conferir no servidor
    $tplPaths = Get-AgTemplatePaths $ModelObj
    if (-not (Test-Path -LiteralPath $tplPaths.Origem)) { return 'desconhecido' }
    $originLine = "$(Get-Content -LiteralPath $tplPaths.Origem -TotalCount 1)".Trim()
    if ($originLine -eq "$($tplPaths.Chave)|sem-correcao") { return 'sem-correcao' }
    if (($originLine -eq "$($tplPaths.Chave)|corrigido") -and (Test-Path -LiteralPath $tplPaths.Jinja)) { return 'corrigido' }
    return 'desconhecido'
}
function Update-AgTemplateFromServer($ModelObj, [int]$PortNum) {
    # Le o molde que o servidor carregou do .gguf (/props) e grava a versao corrigida, se precisar.
    $tplPaths = Get-AgTemplatePaths $ModelObj
    $propsObj = $null
    try { $propsObj = Invoke-RestMethod -Uri "http://127.0.0.1:$PortNum/props" -TimeoutSec 15 } catch { return 'erro' }
    $tplText = "$($propsObj.chat_template)"
    if (-not $tplText) { return 'erro' }
    New-Item -ItemType Directory -Force -Path $AgTemplates | Out-Null
    $fixedText = Get-AgTemplateFix $tplText
    if ($null -eq $fixedText) {
        Set-Content -LiteralPath $tplPaths.Origem -Value "$($tplPaths.Chave)|sem-correcao" -Encoding ASCII
        return 'sem-correcao'
    }
    [System.IO.File]::WriteAllText($tplPaths.Jinja, $fixedText, (New-Object System.Text.UTF8Encoding($false)))
    Set-Content -LiteralPath $tplPaths.Origem -Value "$($tplPaths.Chave)|corrigido" -Encoding ASCII
    return 'corrigido'
}
function Get-AgSamplingArgs([string]$PresetName) {
    if ($PresetName -eq 'gemma') { return @('--temp', '1.0', '--top-p', '0.95', '--top-k', '64', '--min-p', '0') }
    if ($PresetName -eq 'coder') { return @('--temp', '0.7', '--top-p', '0.8', '--top-k', '20', '--repeat-penalty', '1.05') }
    if ($PresetName -eq 'gptoss') { return @('--temp', '1.0', '--top-p', '1.0', '--top-k', '0') }
    if ($PresetName -eq 'nemotron') { return @('--temp', '1.0', '--top-p', '0.95', '--top-k', '0', '--min-p', '0') }
    if ($PresetName -eq 'qwen4') { return @('--temp', '1.0', '--top-p', '0.95', '--top-k', '20', '--min-p', '0') }
    if ($PresetName -eq 'qwen4h') { return @('--temp', '0.7', '--top-p', '0.85', '--top-k', '20', '--min-p', '0.05') }
    return @('--temp', '0.6', '--top-p', '0.95', '--top-k', '20', '--min-p', '0')
}

# Leitor de imagens (mmproj) do modelo para o servidor do agente. Padrao: ligado quando a pasta do modelo tem
# o arquivo (le fotos e prints dos anexos); "visao": "desligada" no config.json desliga (economiza ~1 GB de RAM).
function Get-AgMmproj($ModelObj, $CfgObj) {
    if ((Get-AgCfgValue $CfgObj 'visao' 'auto') -eq 'desligada') { return $null }
    return (Get-ChildItem -LiteralPath $ModelObj.File.DirectoryName -Filter '*mmproj*.gguf' -File -ErrorAction SilentlyContinue |
        Sort-Object Name | Select-Object -First 1)
}

# Adaptador LoRA opcional na pasta do modelo (Qwen4 Heretic V2, 1.3 MB). Vai so o nome do arquivo: o servidor
# roda dentro da pasta do modelo, porque o formato ARQUIVO:ESCALA nao aceita o "C:" de um caminho completo.
function Get-AgLoraArgs($ModelObj) {
    $loraFile = Get-ChildItem -LiteralPath $ModelObj.File.DirectoryName -Filter '*-V2-DenseOnly.gguf' -File -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($loraFile) { return @('--lora-scaled', "$($loraFile.Name):1.5") }
    return @()
}

# Monta a linha de argumentos com aspas onde precisa (Start-Process do PS 5.1 nao poe aspas sozinho).
function ConvertTo-AgArgString([string[]]$ArgList) {
    $quoted = foreach ($item in $ArgList) {
        if ($item -match '[\s"]') { '"' + ($item -replace '"', '\"') + '"' } else { $item }
    }
    return ($quoted -join ' ')
}

# Pausa do pregao: dias "seg,ter,qua,qui,sex" e horario "09:00"-"13:30" (pode virar a meia-noite).
function Test-AgPregao($CfgObj, [datetime]$When) {
    $pausa = $CfgObj.pausaPregao
    if (-not $pausa) { return $false }
    if (-not $pausa.ativa) { return $false }
    $dayMap = @{ 'dom' = 0; 'seg' = 1; 'ter' = 2; 'qua' = 3; 'qui' = 4; 'sex' = 5; 'sab' = 6 }
    $plain = ("$($pausa.dias)".ToLower().Normalize([Text.NormalizationForm]::FormD) -replace '\p{Mn}', '')
    $dayList = @()
    foreach ($token in ($plain -split '[,; ]+')) {
        if ($token.Length -ge 3) {
            $key = $token.Substring(0, 3)
            if ($dayMap.ContainsKey($key)) { $dayList += $dayMap[$key] }
        }
    }
    $startTs = [timespan]::Parse("$($pausa.inicio)")
    $endTs   = [timespan]::Parse("$($pausa.fim)")
    $nowTs   = $When.TimeOfDay
    $dow     = [int]$When.DayOfWeek
    if ($startTs -le $endTs) {
        return (($dayList -contains $dow) -and ($nowTs -ge $startTs) -and ($nowTs -lt $endTs))
    }
    if (($dayList -contains $dow) -and ($nowTs -ge $startTs)) { return $true }
    $yesterday = ($dow + 6) % 7
    return (($dayList -contains $yesterday) -and ($nowTs -lt $endTs))
}

# Por que o servidor do agente esta desligado de proposito agora ('' = por nada): PAUSADO.flag, pausa do pregao ou
# NinjaTrader aberto (as mesmas regras do vigia do agente-servidor). Le o config.json de novo a cada chamada. A
# ponte manda isto para a plataforma, que espera o modelo voltar em vez de dar o pedido por falho.
function Get-AgPauseReason {
    try {
        $fresh = Get-AgConfig
        if (Test-Path $AgPauseFlag) { return 'pausado por voce (6-PAUSAR-OU-CONTINUAR)' }
        if (Test-AgPregao $fresh (Get-Date)) { return "pausa do pregao (volta as $($fresh.pausaPregao.fim))" }
        if ($fresh.pausarSeNinjaTraderAberto -and (Get-Process -Name 'NinjaTrader' -ErrorAction SilentlyContinue)) {
            return 'NinjaTrader aberto'
        }
    } catch { }
    return ''
}

function Test-AgServer([int]$PortNumber) {
    try {
        $resp = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri ("http://127.0.0.1:{0}/health" -f $PortNumber)
        return ($resp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

# llama-server.exe rodando: os do agente (na porta do agente) e os outros (chat aberto pelos atalhos 1-4).
function Get-AgLlamaProcs([int]$PortNumber) {
    $agentProcs = @()
    $otherProcs = @()
    try {
        $all = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction Stop)
        foreach ($proc in $all) {
            if ("$($proc.CommandLine)" -match "--port\s+$PortNumber\b") { $agentProcs += $proc } else { $otherProcs += $proc }
        }
    } catch { }
    return [pscustomobject]@{ Agent = $agentProcs; Other = $otherProcs }
}

# Ferramentas do agente no config.json (chaves novas podem faltar no config.json de quem ja instalou):
#   "dcp": true/false            plugin DCP no OpenCode (poda o contexto); desligado: no modelo local vaza lembrete dele na resposta
#   "serena" e "buscaWeb":       "conversa" (so no chat), "sempre" (chat e agente sozinho) ou "nunca"
# Devolve os argumentos para o agente-loop.sh (Modo 'loop') ou agente-conversar.sh (Modo 'conversa').
function ConvertTo-AgLiga([string]$ModeValue, [string]$Modo) {
    $modeText = "$ModeValue".Trim().ToLower()
    if (@('sempre', 'true', 'sim', '1') -contains $modeText) { return '1' }
    if (($modeText -eq 'conversa') -and ($Modo -eq 'conversa')) { return '1' }
    return '0'
}
function Get-AgFerramentasArgs($CfgObj, [string]$Modo) {
    $dcpValue = '0'
    if (@('true', 'sim', 'sempre', '1') -contains (Get-AgCfgValue $CfgObj 'dcp' 'False').Trim().ToLower()) { $dcpValue = '1' }
    return @('--dcp', $dcpValue,
             '--serena', (ConvertTo-AgLiga (Get-AgCfgValue $CfgObj 'serena' 'conversa') $Modo),
             '--web', (ConvertTo-AgLiga (Get-AgCfgValue $CfgObj 'buscaWeb' 'conversa') $Modo))
}

# ---------- pasta do PC liberada para uma conversa (4-CONVERSAR)
# Diz se a pasta pode ser liberada: Motivo '' = pode. Ocultar = subpastas que ficam escondidas do agente.
# Ficam de fora o Windows, os programas, senhas (AppData, .ssh, .dsh...) e o proprio kit, porque scripts dele
# rodam no Windows: um agente que os alterasse sairia do isolamento.
function Test-AgPastaPc([string]$Pasta, [string]$Perfil, [string[]]$Bloqueadas, [string[]]$Escondidas) {
    $full = $Pasta.Trim().Trim('"').Replace('/', '\').TrimEnd('\')
    $result = [pscustomobject]@{ Pasta = $full; Motivo = ''; Ocultar = @() }
    if ($full -notmatch '^[A-Za-z]:\\[^\\]') { $result.Motivo = 'escolha uma pasta dentro de um disco (nao o disco inteiro)'; return $result }
    if ($full -match '[,;*?<>|]' -or $full -match '\\\.{1,2}(\\|$)') { $result.Motivo = 'o caminho tem caracteres que o WSL nao aceita'; return $result }
    $low = $full.ToLower() + '\'
    $home0 = $Perfil.TrimEnd('\').ToLower() + '\'
    if ($home0.StartsWith($low)) { $result.Motivo = 'essa pasta contem suas senhas e configuracoes; escolha uma subpasta (Documentos, Downloads...)'; return $result }
    if ($low.StartsWith($home0) -and $low.Substring($home0.Length).StartsWith('.')) { $result.Motivo = 'pasta de configuracao ou de senhas'; return $result }
    foreach ($item in @($Bloqueadas) + @($Escondidas)) {
        if (-not $item) { continue }
        $other = $item.TrimEnd('\').ToLower() + '\'
        if ($low.StartsWith($other)) { $result.Motivo = "area protegida ($item)"; return $result }
        if ($other.StartsWith($low)) {
            if (@($Bloqueadas) -contains $item) { $result.Motivo = "contem uma area protegida ($item)"; return $result }
            $result.Ocultar += $item.TrimEnd('\').Substring($full.Length + 1)
        }
    }
    return $result
}
function ConvertTo-AgB64([string]$Text) { return [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($Text)) }

# ---------- NinjaTrader 8 para o agente (nt8-compilar)
# DLLs do NinjaTrader que o Custom usa ao compilar: as do NinjaTrader.Custom.csproj que o proprio NinjaTrader
# gera, mais as dependencias do System.Text.Json. Vao para ref/, junto com as DLLs de terceiros da pasta Custom.
$AgNt8BinDlls = @('NinjaTrader.Core.dll', 'NinjaTrader.Gui.dll', 'SharpDX.dll', 'SharpDX.Direct2D1.dll',
    'Infralution.Localization.Wpf.dll', 'InfragisticsWPF.DataPresenter.dll', 'System.Data.SQLite.dll',
    'System.Text.Json.dll', 'System.Text.Encodings.Web.dll', 'System.Memory.dll', 'System.Buffers.dll',
    'System.Runtime.CompilerServices.Unsafe.dll', 'System.Numerics.Vectors.dll',
    'System.Threading.Tasks.Extensions.dll', 'Microsoft.Bcl.AsyncInterfaces.dll')

function Get-AgNt8Pastas {
    $customDir = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'NinjaTrader 8\bin\Custom'
    $binCandidates = @()
    if ($env:ProgramFiles) { $binCandidates += (Join-Path $env:ProgramFiles 'NinjaTrader 8\bin') }
    if (${env:ProgramFiles(x86)}) { $binCandidates += (Join-Path ${env:ProgramFiles(x86)} 'NinjaTrader 8\bin') }
    $binDir = $null
    foreach ($candidate in $binCandidates) {
        if (Test-Path -LiteralPath (Join-Path $candidate 'NinjaTrader.Core.dll')) { $binDir = $candidate; break }
    }
    if ((-not $binDir) -or (-not (Test-Path -LiteralPath $customDir))) { return $null }
    return [pscustomobject]@{ Custom = (Get-Item -LiteralPath $customDir).FullName.TrimEnd('\'); Bin = $binDir }
}

# Copia o seu Custom do NinjaTrader 8 (.cs e DLLs de terceiros) e as DLLs do NinjaTrader que ele usa para dentro
# da distro, onde o nt8-compilar compila NinjaScript. So copia quando algo mudou (carimbo: nome, tamanho e data).
# Nao faz nada sem o NinjaTrader 8 instalado ou com "copiaNinjaTrader": false no config.json.
# Usa a passagem privada /opt/agente-hx-staging: chame depois dos extras (eles apagam a passagem no fim).
function Sync-AgNt8($CfgObj, [string]$DistroName) {
    if ("$(Get-AgCfgValue $CfgObj 'copiaNinjaTrader' 'True')".Trim().ToLower() -eq 'false') { return }
    $ntDirs = Get-AgNt8Pastas
    if (-not $ntDirs) { return }
    $customRoot = $ntDirs.Custom
    $skipDirs = @('bin', 'obj', '.vs', '.git')
    $csFiles = @(Get-ChildItem -LiteralPath $customRoot -Recurse -File -Filter '*.cs' -ErrorAction SilentlyContinue | Where-Object {
        $relDir = $_.DirectoryName.Substring($customRoot.Length).Trim('\')
        $keepFile = $true
        if ($relDir) { foreach ($segment in $relDir.Split('\')) { if ($skipDirs -contains $segment.ToLower()) { $keepFile = $false } } }
        $keepFile
    })
    $vendorDlls = @(Get-ChildItem -LiteralPath $customRoot -File -Filter '*.dll' -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne 'NinjaTrader.Custom.dll' })
    $binFiles = @($AgNt8BinDlls | ForEach-Object { Join-Path $ntDirs.Bin $_ } | Where-Object { Test-Path -LiteralPath $_ } | ForEach-Object { Get-Item -LiteralPath $_ })
    if (($csFiles.Count -eq 0) -or ($binFiles.Count -eq 0)) { return }

    $sbNt8 = New-Object System.Text.StringBuilder
    foreach ($fileItem in @($csFiles + $vendorDlls + $binFiles)) {
        [void]$sbNt8.Append(('{0}|{1}|{2}' -f $fileItem.FullName.ToLower(), $fileItem.Length, $fileItem.LastWriteTimeUtc.Ticks) + "`n")
    }
    $hasherNt8 = [System.Security.Cryptography.SHA256]::Create()
    $stampNt8 = (($hasherNt8.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($sbNt8.ToString())) | ForEach-Object { $_.ToString('x2') }) -join '')
    $stampDistro = Invoke-Wsl @('-d', $DistroName, '--cd', '~', '-e', 'cat', '/opt/agente-hx-extras/nt8/.carimbo')
    if (($stampDistro.Code -eq 0) -and ("$($stampDistro.Text)".Trim() -eq $stampNt8)) { return }

    Say ('NinjaTrader 8: copiando o seu Custom ({0} arquivos .cs) para o agente compilar NinjaScript...' -f $csFiles.Count)
    $copyRoot = Join-Path ([IO.Path]::GetTempPath()) ('agente-hx-nt8-' + [guid]::NewGuid().ToString('N'))
    $nt8Dir = Join-Path $copyRoot 'nt8'
    try {
        New-Item -ItemType Directory -Force -Path (Join-Path $nt8Dir 'custom') | Out-Null
        New-Item -ItemType Directory -Force -Path (Join-Path $nt8Dir 'ref') | Out-Null
        foreach ($csItem in $csFiles) {
            $destPath = Join-Path (Join-Path $nt8Dir 'custom') ($csItem.FullName.Substring($customRoot.Length).TrimStart('\'))
            $destParent = Split-Path -Parent $destPath
            if (-not (Test-Path -LiteralPath $destParent)) { New-Item -ItemType Directory -Force -Path $destParent | Out-Null }
            Copy-Item -LiteralPath $csItem.FullName -Destination $destPath -Force
        }
        foreach ($dllItem in @($vendorDlls + $binFiles)) {
            Copy-Item -LiteralPath $dllItem.FullName -Destination (Join-Path (Join-Path $nt8Dir 'ref') $dllItem.Name) -Force
        }
        $prepNt8 = Invoke-Wsl @('-d', $DistroName, '-u', 'root', '--cd', '~', '-e', 'sh', '-c', 'umask 077; rm -rf /opt/agente-hx-staging && mkdir -m 700 /opt/agente-hx-staging')
        if ($prepNt8.Code -ne 0) { throw 'nao consegui preparar a passagem privada' }
        Copy-AgWslRoot -DistroName $DistroName -Source $nt8Dir -Destination '/opt/agente-hx-staging'
        $instNt8 = Invoke-Wsl @('-d', $DistroName, '-u', 'root', '--cd', '~', '-e', 'bash', "$AgWslKit/extras/nt8-copia.sh", '--carimbo', $stampNt8)
        $lastNt8 = "$(@($instNt8.Text -split "`n") | Select-Object -Last 1)".Trim()
        if ($instNt8.Code -eq 0) { Write-Host "   $lastNt8" -ForegroundColor Green }
        else { Write-Host "   nao consegui instalar a copia do NinjaTrader: $lastNt8" -ForegroundColor Yellow }
    } catch {
        Write-Host "   a copia do NinjaTrader nao foi feita agora ($($_.Exception.Message)); o resto segue normal." -ForegroundColor Yellow
    } finally {
        [void](Invoke-Wsl @('-d', $DistroName, '-u', 'root', '--cd', '~', '-e', 'rm', '-rf', '/opt/agente-hx-staging'))
        Remove-Item -LiteralPath $copyRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
