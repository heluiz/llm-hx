# LLM-HX - liga o Claude Code e o Codex (no Windows) ao servidor MCP da plataforma, para que eles usem
# os agentes locais como ferramentas (hx_create_tasks, hx_wait, hx_task_result, hx_review_task...).
# Usa so os mecanismos oficiais de cada CLI: "claude mcp add" e o config.toml do Codex.
# Compativel com Windows PowerShell 5.1. Mantenha este arquivo so com ASCII.
param([int] $Port = 8077)
. (Join-Path $PSScriptRoot 'agente-comum.ps1')
$cfg = Get-AgConfig
$distro = "$($cfg.distro)"
$url = "http://127.0.0.1:$Port/mcp"

$tok = Invoke-Wsl @('-d', $distro, '-u', 'hx', '--cd', '~', '-e', 'cat', '/var/lib/hx/api-token')
if ($tok.Code -ne 0 -or -not $tok.Text.Trim()) { throw 'Nao achei o token da plataforma. Abra o LLM-HX (atalho 1) uma vez antes.' }
$token = $tok.Text.Trim()

Write-Host ''
Write-Host '=== LLM-HX: conectar orquestradores ao MCP ===' -ForegroundColor Cyan

# ---------- Claude Code
$claude = Get-Command 'claude.exe', 'claude.cmd' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($claude) {
    $ErrorActionPreference = 'Continue'
    & $claude.Source mcp remove --scope user hx 2>$null | Out-Null
    & $claude.Source mcp add --scope user --transport http hx $url --header "Authorization: Bearer $token"
    $ccExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($ccExit -eq 0) { Say 'Claude Code: servidor "hx" registrado para o seu usuario (todas as pastas).' 'Green' }
    else { Write-Host 'Claude Code: nao consegui registrar (veja a mensagem acima).' -ForegroundColor Yellow }
} else {
    Write-Host 'Claude Code nao encontrado no Windows (pule se nao usa).' -ForegroundColor DarkGray
}

# ---------- Codex
$codexDir = Join-Path $env:USERPROFILE '.codex'
$codexCfg = Join-Path $codexDir 'config.toml'
if (Test-Path -LiteralPath $codexDir) {
    $content = ''
    if (Test-Path -LiteralPath $codexCfg) {
        $content = [IO.File]::ReadAllText($codexCfg)
        Copy-Item -LiteralPath $codexCfg -Destination ($codexCfg + '.antes-llm-hx') -Force
    }
    # remove um bloco [mcp_servers.hx] antigo e grava o novo (o token fica numa variavel de ambiente)
    $content = [regex]::Replace($content, '(?ms)^\[mcp_servers\.hx\]\s*.*?(?=^\[|\z)', '')
    $block = "`r`n[mcp_servers.hx]`r`nurl = `"$url`"`r`nbearer_token_env_var = `"HX_MCP_TOKEN`"`r`ntool_timeout_sec = 300`r`n"
    [IO.File]::WriteAllText($codexCfg, ($content.TrimEnd() + "`r`n" + $block), (New-Object System.Text.UTF8Encoding $false))
    [Environment]::SetEnvironmentVariable('HX_MCP_TOKEN', $token, 'User')
    Say 'Codex: [mcp_servers.hx] gravado em .codex\config.toml (copia do anterior: config.toml.antes-llm-hx).' 'Green'
    Say 'Codex: variavel HX_MCP_TOKEN criada no seu usuario (abra um terminal novo para valer).' 'Green'
} else {
    Write-Host 'Codex nao encontrado (pasta .codex inexistente; pule se nao usa).' -ForegroundColor DarkGray
}

Write-Host ''
Write-Host 'Pronto. Num terminal novo, rode "claude" ou "codex" e peca, por exemplo:' -ForegroundColor Cyan
Write-Host '  "Use as ferramentas hx_* para criar o projeto X e delegar as tarefas aos agentes locais."' -ForegroundColor Cyan
