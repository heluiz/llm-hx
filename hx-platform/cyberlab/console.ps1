function Read-HxLabEvidence([string]$Log) {
    if($Log -match 'HX_LAB_EVIDENCE[ \t]*(\{[^\r\n]+)[\r\n]+HX_LAB_READY[\r\n]+'){
        $value=$Matches[1] | ConvertFrom-Json
        if($value.status -eq 'ready' -and @($value.interfaces).Count -eq 1 -and $value.interfaces[0] -eq 'lo' -and $value.checks.integrity -and $value.checks.sqlParameters){return $value}
        throw 'Guest self-check did not pass'
    }
    return $null
}
function Test-HxLabMarker([string]$Log,[ValidateSet('HX_PROBE_WRITTEN','HX_RESTORE_VERIFIED')][string]$Marker){return [regex]::IsMatch($Log,'(?:^|[\r\n])'+[regex]::Escape($Marker)+'[\r\n]')}
function Invoke-HxLabConsole($VM,[ValidateSet('ready','write-probe','verify-restore')][string]$Mode,[string]$Instance,[string]$Folder) {
    if(@(Get-VMNetworkAdapter -VM $VM).Count -ne 0){throw 'VM must have zero network adapters'}
    Set-VMMemory -VM $VM -StartupBytes 2GB
    $digest=[Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes('c:\llm'))
    $control=Join-Path $env:LOCALAPPDATA ('LLM-HX\controls\'+([BitConverter]::ToString($digest).Replace('-','').ToLowerInvariant()))
    $credentials=Get-Content -LiteralPath (Join-Path $control ('cyberlab\'+$Instance+'.credentials.json')) -Raw | ConvertFrom-Json
    if($credentials.instance -ne $Instance -or $credentials.username -ne 'hxlab'){throw 'Lab credentials mismatch'}
    $commands=@{
        ready='sudo python3 /opt/hx-lab/selfcheck.py';
        'write-probe'='sudo python3 -c "import os; from pathlib import Path; Path(''/var/lib/hx-cyberlab/restore-probe'').write_text(''changed-after-baseline''); os.sync(); print(''HX_PROBE_WRITTEN'')"';
        'verify-restore'='sudo python3 -c "from pathlib import Path; assert not Path(''/var/lib/hx-cyberlab/restore-probe'').exists(); print(''HX_RESTORE_VERIFIED'')"'
    }
    $pipe=$null
    try {
        Start-VM -VM $VM | Out-Null
        $pipe=New-Object IO.Pipes.NamedPipeClientStream('.',$Instance,[IO.Pipes.PipeDirection]::InOut)
        $pipe.Connect(30000)
        $buffer=New-Object byte[] 4096;$log='';$deadline=[datetime]::UtcNow.AddMinutes(4)
        $read=$pipe.ReadAsync($buffer,0,$buffer.Length)
        $sentUser=$false;$sentPassword=$false;$sentCheck=$false;$proofStart=0
        while([datetime]::UtcNow -lt $deadline){
            if(-not $read.Wait(500)){continue}
            $count=$read.Result;if($count -le 0){break}
            $log += [Text.Encoding]::UTF8.GetString($buffer,0,$count)
            if($log.Length -gt 131072){$log=$log.Substring($log.Length-131072)}
            [IO.File]::WriteAllText((Join-Path $Folder ('boot-'+$Mode+'.log')),$log.Replace($credentials.password,'[redacted]'))
            $command=$null
            if(-not $sentUser -and $log -match 'hx-lab login:'){$command="hxlab`n";$sentUser=$true}
            elseif($sentUser -and -not $sentPassword -and $log -match 'Password:'){$command=$credentials.password+"`n";$sentPassword=$true}
            elseif($sentPassword -and -not $sentCheck -and $log -match 'hxlab@hx-lab[^\r\n]*\$'){$command='sudo systemctl mask systemd-networkd-wait-online.service >/dev/null 2>&1; '+$commands[$Mode]+"`n";$sentCheck=$true;$proofStart=$log.Length}
            if($command){$bytes=[Text.Encoding]::UTF8.GetBytes($command);$pipe.Write($bytes,0,$bytes.Length);$pipe.Flush();$command=$null}
            $proof=$log.Substring([math]::Min($proofStart,$log.Length))
            if($sentCheck -and $Mode -eq 'ready'){$evidence=Read-HxLabEvidence $proof;if($evidence){return $evidence}}
            elseif($sentCheck -and $Mode -eq 'write-probe' -and (Test-HxLabMarker $proof 'HX_PROBE_WRITTEN')){return @{status='written'}}
            elseif($sentCheck -and $Mode -eq 'verify-restore' -and (Test-HxLabMarker $proof 'HX_RESTORE_VERIFIED')){return @{status='verified'}}
            $read=$pipe.ReadAsync($buffer,0,$buffer.Length)
        }
        throw ('Guest check timed out: '+$Mode)
    } finally {
        if($pipe){$pipe.Dispose()}
        if((Get-VM -Id $VM.Id).State -eq 'Running'){Stop-VM -VM $VM -TurnOff -Confirm:$false}
    }
}
