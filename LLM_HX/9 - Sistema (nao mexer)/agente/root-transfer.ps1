# Binary stdin transport: the Linux agent never owns or writes privileged staging.
function Copy-AgWslRoot {
    param([Parameter(Mandatory=$true)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$')][string]$DistroName,
          [Parameter(Mandatory=$true)][string]$Source,
          [Parameter(Mandatory=$true)][ValidateSet('/opt/agente-hx-novo','/opt/agente-hx-staging')][string]$Destination,
          [switch]$Contents,[switch]$Reset,[ValidatePattern('^$|^[a-fA-F0-9]{64}$')][string]$Stamp='')
    $item=Get-Item -LiteralPath $Source -ErrorAction Stop
    if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Linked transfer source refused'}
    if($Contents -and -not $item.PSIsContainer){throw 'Directory contents required'}
    $archive=[IO.Path]::GetTempFileName();$process=$null;$stream=$null
    try {
        $parent=if($Contents){$item.FullName}else{Split-Path -Parent $item.FullName}
        $name=if($Contents){'.'}else{$item.Name}
        & "$env:SystemRoot\System32\tar.exe" -cf $archive -C $parent -- $name
        if($LASTEXITCODE -ne 0){throw 'Could not prepare trusted transfer'}
        $hash=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
        $command=@'
set -eu
umask 077
destination='__DESTINATION__'
temporary=$(mktemp -d /opt/.hx-transfer.XXXXXX)
trap 'rm -rf -- "$temporary"' EXIT
cat > "$temporary/archive.tar"
printf '%s  %s\n' '__HASH__' "$temporary/archive.tar" | sha256sum -c - >/dev/null
__RESET__
test ! -L "$destination"
if [ ! -d "$destination" ]; then mkdir -m 700 "$destination"; fi
test "$(stat -c '%u:%a' "$destination")" = '0:700'
tar -xf "$temporary/archive.tar" -C "$destination" --no-same-owner --no-same-permissions
__STAMP__
'@
        $command=$command.Replace('__DESTINATION__',$Destination).Replace('__HASH__',$hash).Replace('__RESET__',$(if($Reset){'rm -rf -- "$destination"'}else{':'})).Replace('__STAMP__',$(if($Stamp){"printf '%s\n' '$Stamp' > `"`$destination/.versao-kit`""}else{':'}))
        $info=New-Object Diagnostics.ProcessStartInfo
        $info.FileName='wsl.exe';$info.Arguments=ConvertTo-AgArgString @('-d',$DistroName,'-u','root','--cd','~','--exec','sh','-c',$command)
        $info.UseShellExecute=$false;$info.CreateNoWindow=$true;$info.RedirectStandardInput=$true;$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
        $process=New-Object Diagnostics.Process;$process.StartInfo=$info;[void]$process.Start()
        $stdout=$process.StandardOutput.ReadToEndAsync();$stderr=$process.StandardError.ReadToEndAsync()
        $stream=[IO.File]::OpenRead($archive);$copy=$stream.CopyToAsync($process.StandardInput.BaseStream)
        if(-not $copy.Wait(180000)){throw 'Transfer timed out'}
        [void]$copy.GetAwaiter().GetResult();$process.StandardInput.Close()
        if(-not $process.WaitForExit(60000) -or $process.ExitCode -ne 0){throw 'Root-controlled transfer failed'}
    } finally {
        if($stream){$stream.Dispose()}
        if($process){try{if(-not $process.HasExited){$process.Kill()}}finally{$process.Dispose()}}
        [IO.File]::Delete($archive)
    }
}
