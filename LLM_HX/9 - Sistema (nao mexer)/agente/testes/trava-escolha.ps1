# Teste curto: trava da placa (dois processos) e escolha do modelo pela RAM. Nao toca em C:\LLM nem na GPU.
#   powershell -NoProfile -ExecutionPolicy Bypass -File trava-escolha.ps1
$ErrorActionPreference = 'Stop'
$kit = Split-Path $PSScriptRoot -Parent
$tmp = Join-Path $env:TEMP ('hxw-teste-' + $PID)
$env:LOCALAPPDATA = Join-Path $tmp 'local'
$env:LLMHX_ROOT = Join-Path $tmp 'raiz'
$lease = Join-Path (Split-Path $kit -Parent) 'gpu-lease.ps1'
function Assert($Ok, $What) { if (-not $Ok) { throw "FALHOU: $What" }; Write-Host "ok  $What" }
$holder = $null
try {
    . $lease
    . (Join-Path $kit 'agente-comum.ps1')
    # o teste nao depende do que esta carregado no PC
    $script:fakeServer = @()
    function Get-Process { $script:fakeServer }

    $ready = Join-Path $tmp 'pronto'
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $code = "function Get-Process { }; . '$lease'; `$h = Open-HxGpuLease 'x' 'legacy-voice'; Set-Content '$ready' ok; Start-Sleep 60"
    $holder = Start-Process powershell.exe -ArgumentList @('-NoProfile', '-EncodedCommand', [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))) -PassThru -WindowStyle Hidden
    for ($i = 0; ($i -lt 100) -and -not (Test-Path $ready); $i++) { Start-Sleep -Milliseconds 200 }
    $msg = ''
    try { $h = Open-HxGpuLease 'x' 'legacy-chat'; Close-HxGpuLease $h } catch { $msg = $_.Exception.Message }
    Assert ($msg -like '*ja esta em uso por a voz*') "segundo processo recusado: $msg"
    Stop-Process -Id $holder.Id -Force
    $holder.WaitForExit()
    $h = Open-HxGpuLease 'x' 'legacy-chat'
    Assert $h 'trava livre depois de matar o primeiro'
    Close-HxGpuLease $h
    $script:fakeServer = @('llama-server')
    $msg = ''
    try { $h = Open-HxGpuLease 'x' 'legacy-chat'; Close-HxGpuLease $h } catch { $msg = $_.Exception.Message }
    Assert ($msg -like '*ja esta carregado*') 'llama-server orfao: recusado'
    $script:fakeServer = @()
    $h = Open-HxGpuLease 'x' 'legacy-image'
    Assert $h 'trava livre depois de Close'
    Close-HxGpuLease $h

    $dirBig = Join-Path $env:LLMHX_ROOT 'models\qwen4-35b-a3b'
    New-Item -ItemType Directory -Force -Path $dirBig | Out-Null
    foreach ($f in @(@('m-00001-of-00002.gguf', 200MB), @('m-00002-of-00002.gguf', 100MB), @('mmproj-F16.gguf', 100MB))) {
        $s = [IO.File]::Create((Join-Path $dirBig $f[0])); $s.SetLength($f[1]); $s.Dispose()
    }
    $found = @(Get-AgModels)
    Assert (($found[0].SizeGb -eq 0.3) -and ($found[0].File.Name -eq 'm-00001-of-00002.gguf')) 'tamanho soma os shards (sem o mmproj)'
    Assert ($found[0].CargaGb -eq 0.1) 'Qwen4: conta o leitor de imagens, nao a tabela de n-gramas'

    $list = @(@{Dir='grande'; CargaGb=33}, @{Dir='apex'; CargaGb=17}, @{Dir='q36'; CargaGb=21} | ForEach-Object { [pscustomobject]$_ })
    $spares = @('nao-baixado', 'apex', 'q36')
    $r = Select-AgModeloPorRam $list $list[0] 30 8 $spares $true
    Assert (($r.Modelo.Dir -eq 'grande') -and -not $r.Aviso) 'cabe: mantem'
    $r = Select-AgModeloPorRam $list $list[0] 20 8 $spares $true
    Assert (($r.Modelo.Dir -eq 'apex') -and ($r.Aviso -like '*reserva apex*')) 'nao cabe: usa a 1a reserva que cabe'
    $r = Select-AgModeloPorRam $list $list[0] 5 8 $spares $true
    Assert (($r.Modelo.Dir -eq 'grande') -and ($r.Aviso -like '*Nenhuma reserva*')) 'nada cabe: mantem e avisa'
    $r = Select-AgModeloPorRam $list $list[0] 20 8 $spares $false
    Assert (($r.Modelo.Dir -eq 'grande') -and ($r.Aviso -like '*mantido*')) 'escolha explicita: so avisa'
    $r = Select-AgModeloPorRam $list $list[0] 0 8 $spares $true
    Assert (($r.Modelo.Dir -eq 'grande') -and -not $r.Aviso) 'sem medida de RAM: nao mexe'
    Assert ((Get-AgRamNeedGb ([pscustomobject]@{ CargaGb = 29; Preset = 'qwen4h' }) 8) -eq 18) 'Qwen4 com limite de RAM: pede no maximo 18 GB livres'
    Assert ((Get-AgRamNeedGb ([pscustomobject]@{ CargaGb = 29; Preset = 'qwen' }) 8) -eq 24) 'outros modelos: a conta nao muda'
    Assert ((Get-AgTetoQwen4 $true 20000 8192 14336) -eq 8192) 'teto do Qwen4: NinjaTrader aberto volta a 8 GB'
    Assert ((Get-AgTetoQwen4 $false 20000 100 8192) -eq 14336) 'teto do Qwen4: RAM sobrando sobe a 14 GB e para ai'
    Assert ((Get-AgTetoQwen4 $false 5632 8192 8192) -eq 10240) 'teto do Qwen4: sobe so com o que passa de 3 GB livres'
    Assert ((Get-AgTetoQwen4 $false 3072 10240 10240) -eq 10240) 'teto do Qwen4: no ponto de equilibrio nao oscila'
    Assert ((Get-AgTetoQwen4 $false 2500 10240 10240) -eq 9216) 'teto do Qwen4: RAM caindo, desce'
    Assert ((Get-AgTetoQwen4 $false 500 8192 8192) -eq 8192) 'teto do Qwen4: nunca abaixo de 8 GB'
    Assert ((Get-AgTetoQwen4 $false 0 8192 14336) -eq 8192) 'teto do Qwen4: sem medida volta a 8 GB'
    Assert ((Get-AgCacheRamMiB 30 10 3400) -eq 3400) 'cache: RAM sobrando usa o limite do config'
    Assert ((Get-AgCacheRamMiB 13.5 10 3400) -eq 1024) 'cache: encolhe para deixar 2,5 GB livres'
    Assert ((Get-AgCacheRamMiB 9 10 3400) -eq 256) 'cache: minimo'
    Assert ((Get-AgCacheRamMiB 0 10 3400) -eq 3400) 'cache: sem medida usa o config'

    $alvo = Start-Process powershell.exe -ArgumentList '-NoProfile', '-Command', '$b = New-Object byte[] 600MB; while ($true) { for ($i = 0; $i -lt $b.Length; $i += 40960) { $b[$i] = 1 }; Start-Sleep -Milliseconds 100 }' -PassThru -WindowStyle Hidden
    try {
        Assert (Set-AgTetoRam $alvo 250) 'teto de RAM: aceito pelo Windows'
        Start-Sleep 8
        $alvo.Refresh()
        Assert ((-not $alvo.HasExited) -and ($alvo.WorkingSet64 -le 251MB) -and ($alvo.PagedMemorySize64 -gt 600MB)) 'teto de RAM: processo usa 600 MB, segue vivo e fica em 250 MB'
        Assert (-not (Set-AgTetoRam ([pscustomobject]@{ Handle = [IntPtr]::Zero }) 250)) 'teto de RAM: falha devolve falso'
    } finally { Stop-Process -Id $alvo.Id -Force -ErrorAction SilentlyContinue }
    Write-Host 'TUDO OK'
} finally {
    if ($holder -and -not $holder.HasExited) { Stop-Process -Id $holder.Id -Force }
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
