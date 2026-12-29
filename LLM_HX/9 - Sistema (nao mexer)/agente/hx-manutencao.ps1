# LLM-HX - acoes de manutencao da ponte (HX System Manager). Usado pelo hx-host.ps1.
# Nada aqui recebe parametro vindo da distro. So sai o que esta listado; nenhum caminho dentro de Users.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
$HxAudit = 'C:\HX-System-Audit'
$HxUsersPath = '(?i)[\\/]Users[\\/]'

function Get-HxProps($Obj) { if ($Obj) { @($Obj.PSObject.Properties) } }

function Get-HxReport([string]$Base = $HxAudit) {
    $dir = Get-ChildItem -LiteralPath (Join-Path $Base 'historico') -Directory -ErrorAction SilentlyContinue |
        Where-Object { (Test-Path (Join-Path $_.FullName 'resumo.json')) -and (Test-Path (Join-Path $_.FullName 'relatorio.md')) } |
        Sort-Object Name | Select-Object -Last 1
    if (-not $dir) { return @{ ok = $false; error = 'ainda nao ha relatorio; gere um novo' } }
    $json = Join-Path $dir.FullName 'resumo.json'
    $md = Join-Path $dir.FullName 'relatorio.md'
    if ((Get-Item -LiteralPath $json).Length -gt 2MB -or (Get-Item -LiteralPath $md).Length -gt 1MB) { return @{ ok = $false; error = 'relatorio grande demais' } }
    try { $r = Get-Content -LiteralPath $json -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop }
    catch { return @{ ok = $false; error = 'resumo.json ilegivel' } }  # a excecao traria o caminho
    $wsl = @(); $docker = @(); $models = @(); $others = 0.0
    foreach ($p in Get-HxProps $r.vhdx_gb) {
        if ($p.Name -match '\\Docker\\wsl\\') { $docker += @{ nome = Split-Path $p.Name -Leaf; gb = $p.Value } }
        elseif ($p.Name -match '\\WSL\\([^\\{]+)\\ext4\.vhdx$') { $wsl += @{ nome = $Matches[1]; gb = $p.Value } }
        elseif ($p.Name -match '\\LLM\\Agente\\') { $wsl += @{ nome = 'AgenteHX'; gb = $p.Value } }
        elseif ($p.Name -match '\\AppData\\Local\\wsl\\') { $wsl += @{ nome = 'outra distro'; gb = $p.Value } }
    }
    foreach ($p in Get-HxProps $r.modelos_gb) {
        if ($p.Name -match $HxUsersPath) { $others += $p.Value; continue }
        $name = Split-Path $p.Name -Leaf
        if ($p.Name -match '\\models--([^\\]+)\\') { $name = "$($Matches[1])/$name" }
        $models += @{ nome = $name; gb = $p.Value }
    }
    if ($others) { $models += @{ nome = 'outros (pasta pessoal)'; gb = [math]::Round($others, 2) } }
    $top = @(Get-HxProps $r.pastas_gb | Where-Object { $_.Name -match '^[A-Za-z]:\\[^\\]*$' } |
        Sort-Object Value -Descending | Select-Object -First 30 | ForEach-Object { @{ pasta = $_.Name; gb = $_.Value } })
    $backups = @(Get-HxProps $r.backups | Select-Object -First 40 | ForEach-Object { @{ nome = $_.Name; bytes = $_.Value } })
    $dk = @{}; foreach ($p in Get-HxProps $r.docker) { $dk[$p.Name] = "$($p.Value)" }
    $text = (@(Get-Content -LiteralPath $md -Encoding UTF8) | Where-Object { $_ -notmatch $HxUsersPath }) -join "`n"
    if ($text.Length -gt 8000) { $text = $text.Substring(0, 8000) + "`n(cortado)" }
    $resumo = @{ data = "$($r.data)"; livre_gb = $r.livre_gb; ram_livre_gb = $r.ram_livre_gb; downloads_soltos = $r.downloads_soltos
                 duplicatas_grupos = $r.duplicatas_grupos; duplicatas_gb = $r.duplicatas_gb; arquivos = $r.indice.arquivos
                 pastas_incompletas = @($r.indice.incompletas | Where-Object { $_ }).Count
                 pastas_topo = $top; wsl = $wsl; docker_discos = $docker; docker = $dk; modelos = @($models | Select-Object -First 40)
                 backups = $backups; backups_git_validos = $r.backups_git_validos }
    return @{ ok = $true; resumo = $resumo; relatorio = $text }
}

# Roda so o hx_manager.py, caminho fixo. Saida fica no Windows (tem caminhos pessoais).
function Start-HxManager([string]$LogDir, [string]$Base = $HxAudit) {
    $py = Get-Command 'python.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $script = Join-Path $Base 'scripts\hx_manager.py'
    if (-not $py -or -not (Test-Path -LiteralPath $script)) { return $null }
    $proc = Start-Process -FilePath $py.Source -ArgumentList "`"$script`"" -WorkingDirectory $LogDir -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir 'hx_manager.txt') -RedirectStandardError (Join-Path $LogDir 'hx_manager.err.txt')
    $null = $proc.Handle  # sem isso o PowerShell 5.1 perde o ExitCode
    return $proc
}
