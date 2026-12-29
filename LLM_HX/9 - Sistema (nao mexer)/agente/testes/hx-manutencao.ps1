# Teste curto das acoes de manutencao da ponte. So usa uma pasta temporaria.
#   powershell -NoProfile -ExecutionPolicy Bypass -File hx-manutencao.ps1
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'hx-manutencao.ps1')
function Assert($Ok, $What) { if (-not $Ok) { throw "FALHOU: $What" }; Write-Host "ok  $What" }
$tmp = Join-Path $env:TEMP ('hxm-teste-' + $PID)
try {
    Assert (-not (Get-HxReport $tmp).ok) 'sem historico: avisa e nao quebra'
    $h = Join-Path $tmp 'historico\20260101-000000'
    New-Item -ItemType Directory -Force -Path $h, (Join-Path $tmp 'scripts') | Out-Null
    Set-Content (Join-Path $h 'resumo.json') -Encoding UTF8 -Value @'
{"data":"2026-01-01 00:00","livre_gb":10,"indice":{"arquivos":5,"incompletas":["C:\\Users\\fulano\\x"]},
 "vhdx_gb":{"C:\\Users\\fulano\\WSL\\Lab\\ext4.vhdx":3,"C:\\Users\\fulano\\AppData\\Local\\Docker\\wsl\\disk\\docker_data.vhdx":2,"C:\\Users\\fulano\\AppData\\Local\\Temp\\A\\swap.vhdx":1},
 "modelos_gb":{"C:\\LLM\\models\\m\\m.gguf":4,"C:\\Users\\fulano\\segredo.gguf":1.5},
 "pastas_gb":{"C:\\":100,"C:\\LLM":50,"C:\\Users":40,"C:\\Users\\fulano":40},
 "docker":{"Images":"1GB"},"backups":{"a.bundle":7},"backups_git_validos":1,"campo_novo":"C:\\Users\\fulano\\y"}
'@
    Set-Content (Join-Path $h 'relatorio.md') -Encoding UTF8 -Value "# R`n- +1 GB C:\Users\fulano\Docs`n- +2 GB C:/users/fulano/z`n- +3 GB C:\LLM"
    $r = Get-HxReport $tmp
    $out = ConvertTo-Json $r -Depth 10 -Compress
    Assert ($r.ok) 'le o ultimo relatorio'
    Assert ($out -notmatch 'fulano|segredo') 'nenhum caminho pessoal sai'
    Assert ($r.resumo.wsl[0].nome -eq 'Lab' -and $r.resumo.docker_discos[0].nome -eq 'docker_data.vhdx') 'WSL e Docker por nome'
    Assert ($r.resumo.pastas_topo.Count -eq 3) 'so pastas de topo'
    Assert ($r.relatorio -match 'C:\\LLM' -and $r.relatorio -notmatch 'GB C:\\Users') 'relatorio filtrado'
    Set-Content (Join-Path $tmp 'scripts\hx_manager.py') -Encoding ASCII -Value 'raise SystemExit(3)'
    $p = Start-HxManager $tmp $tmp
    Assert ($p -and $p.WaitForExit(30000) -and $p.ExitCode -eq 3) 'roda so o script fixo e devolve o codigo'
    # o despacho da propria ponte (funcoes tiradas do hx-host.ps1, sem WSL)
    $ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path (Split-Path $PSScriptRoot -Parent) 'hx-host.ps1'), [ref]$null, [ref]$null)
    foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and @('Invoke-Job', 'Update-Manut') -contains $n.Name }, $true)) { Invoke-Expression $f.Extent.Text }
    $script:sent = @()
    function Complete-Job($JobId, $Result) { $script:sent += , @($JobId, $Result) }
    $HxAudit = $tmp; $Manut = $null; $RunRoot = $tmp  # o Start-HxManager real, com o script falso
    Invoke-Job ([pscustomobject]@{ id = 'a'; type = 'manut.gerar'; params = @{ argv = 'x' } })
    Invoke-Job ([pscustomobject]@{ id = 'b'; type = 'manut.gerar'; params = @{} })
    Assert ($sent.Count -eq 1 -and $sent[0][0] -eq 'b' -and -not $sent[0][1].ok) 'uma geracao por vez'
    [void]$Manut.Proc.WaitForExit(30000); Update-Manut
    Assert ($sent[1][0] -eq 'a' -and $sent[1][1].error -match 'codigo 3' -and -not $script:Manut) 'falha devolvida e trava liberada'
    Write-Host 'TUDO OK'
} finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
