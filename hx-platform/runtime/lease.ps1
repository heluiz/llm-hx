# Serialize runtime metadata with a kernel mutex. Never stop an unverified process.
param(
    [Parameter(Mandatory=$true)][string]$Root,
    [Parameter(Mandatory=$true)][ValidateSet('Acquire','Attach','Release','Recover','Inspect')][string]$Action,
    [int]$OwnerPid,
    [string]$LeaseId,
    [string]$DetailsBase64,
    [int]$TargetPid
)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
. (Join-Path $PSScriptRoot 'workloads.ps1')
function Send($value) { $value | ConvertTo-Json -Depth 7 -Compress }
function Identity([int]$ProcessNumber) {
    $process=Get-Process -Id $ProcessNumber -ErrorAction SilentlyContinue
    if (-not $process) { return $null }
    # Reading Handle pins this exact process, even if its PID is later reused.
    $null=$process.Handle
    return @{ process=$process; pid=$ProcessNumber; ticks=$process.StartTime.ToUniversalTime().Ticks.ToString(); startedMs=[math]::Floor(($process.StartTime.ToUniversalTime()-[datetime]'1970-01-01').TotalMilliseconds); executable=$process.Path }
}
if ($Action -eq 'Inspect') {
    try { $identity=Identity $TargetPid; if($identity){Send @{ok=$true;alive=$true;startedMs=$identity.startedMs}}else{Send @{ok=$true;alive=$false}} }
    catch { Send @{ok=$false;code='EIDENTITY';message='Identidade do processo indisponivel'} }
    exit
}
$mutex=$null;$held=$false
try {
    if($OwnerPid -le 0){throw 'Owner missing'}
    $self=Get-CimInstance Win32_Process -Filter "ProcessId=$PID"
    if($self.ParentProcessId -ne $OwnerPid){throw 'Owner mismatch'}
    $owner=Identity $OwnerPid
    if(-not $owner -or -not $owner.executable){throw 'Owner identity missing'}
    $fullRoot=[IO.Path]::GetFullPath($Root)
    $hash=[Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($fullRoot.ToLowerInvariant()))
    $mutexName='Local\LLMHX-Lease-'+([BitConverter]::ToString($hash).Replace('-',''))
    $mutex=New-Object Threading.Mutex($false,$mutexName)
    try {$held=$mutex.WaitOne(5000)}catch [Threading.AbandonedMutexException] {$held=$true}
    if(-not $held){Send @{ok=$false;code='EBUSY';message='Controle de recursos ocupado'};exit}
    $path=Join-Path $fullRoot '.hx-supervisor.lock'
    $current=$null
    if(Test-Path -LiteralPath $path){
        $item=Get-Item -LiteralPath $path
        if($item.Length -gt 16384 -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Invalid lease file'}
        $current=[IO.File]::ReadAllText($path) | ConvertFrom-Json
    }
    function Save-Lease($value) {
        $temporary=$path+'.'+[guid]::NewGuid().ToString('N')+'.tmp'
        [IO.File]::WriteAllText($temporary,($value|ConvertTo-Json -Depth 7 -Compress),(New-Object Text.UTF8Encoding($false)))
        if([IO.File]::Exists($path)){[IO.File]::Replace($temporary,$path,[System.Management.Automation.Language.NullString]::Value)}else{[IO.File]::Move($temporary,$path)}
    }
    function Archive-Lease($value,[string]$reason) {
        $archive=Join-Path $fullRoot 'HX-state\recovery'
        [void][IO.Directory]::CreateDirectory($archive)
        $destination=Join-Path $archive ((Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfff')+'-'+[guid]::NewGuid().ToString('N')+'.json')
        [IO.File]::Move($path,$destination)
        [IO.File]::WriteAllText($destination+'.result.json',(@{reason=$reason;at=(Get-Date).ToUniversalTime().ToString('o')}|ConvertTo-Json -Compress))
    }
    if($Action -eq 'Release' -or $Action -eq 'Attach') {
        if(-not $current){if($Action -eq 'Release'){Send @{ok=$true};exit};throw 'Lease missing'}
        if($current.schemaVersion -ne 2 -or $current.leaseId -ne $LeaseId -or $current.owner.pid -ne $OwnerPid -or $current.owner.ticks -ne $owner.ticks){throw 'Lease identity mismatch'}
        if($Action -eq 'Release'){[IO.File]::Delete($path);Send @{ok=$true};exit}
        $child=Identity $TargetPid
        $expected=Join-Path $fullRoot 'llama.cpp\llama-server.exe'
        if(-not $child -or $child.executable -ine $expected){throw 'Child executable mismatch'}
        $childInfo=Get-CimInstance Win32_Process -Filter "ProcessId=$TargetPid"
        if($childInfo.ParentProcessId -ne $OwnerPid){throw 'Child owner mismatch'}
        $current | Add-Member -NotePropertyName child -NotePropertyValue @{pid=$TargetPid;ticks=$child.ticks;executable=$expected} -Force
        Save-Lease $current
        Send @{ok=$true};exit
    }
    $recovered=$false
    if($current){
        # Old/ambiguous metadata requires review; a PID alone is not proof.
        if($current.schemaVersion -ne 2 -or -not $current.owner.ticks){throw 'Legacy lease cannot be verified'}
        $previous=Identity ([int]$current.owner.pid)
        if($previous -and $previous.ticks -eq $current.owner.ticks){
            if($Action -eq 'Recover'){Send @{ok=$true;active=$true;recovered=$false};exit}
            Send @{ok=$false;code='EBUSY';message='Outra sessao local esta ativa'};exit
        }
        if($current.child){
            $child=Identity ([int]$current.child.pid)
            if($child -and $child.ticks -eq $current.child.ticks){
                $expected=Join-Path $fullRoot 'llama.cpp\llama-server.exe'
                $childInfo=Get-CimInstance Win32_Process -Filter "ProcessId=$($current.child.pid)"
                if($child.executable -ine $expected -or $current.child.executable -ine $expected -or $childInfo.ParentProcessId -ne $current.owner.pid){throw 'Orphan identity cannot be verified'}
                $child.process.Kill()
                if(-not $child.process.WaitForExit(5000)){throw 'Owned process did not stop'}
            }
        }
        # An unregistered child could have appeared between spawn and Attach.
        # Do not recover while ANY other inference process remains.
        $others=@(Get-Process -Name llama-server,llama-bench -ErrorAction SilentlyContinue)
        if($others.Count){throw 'Unverified inference process remains'}
        if(@(Get-HxExternalGpuWorkloads $fullRoot).Count){throw 'Image or voice application remains; close it before recovery'}
        Archive-Lease $current 'owner-exited'
        $recovered=$true
    }
    $external=@(Get-HxExternalGpuWorkloads $fullRoot)
    if($Action -eq 'Recover'){Send @{ok=$true;active=($external.Count -gt 0);externalWorkloads=$external.Count;recovered=$recovered};exit}
    if($external.Count){Send @{ok=$false;code='EBUSY';message='ComfyUI ou Voicebox esta aberto. Feche-o antes de iniciar outra carga GPU.'};exit}
    if($LeaseId -notmatch '^[a-f0-9]{32}$'){throw 'Invalid lease id'}
    $details=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($DetailsBase64)) | ConvertFrom-Json
    Save-Lease @{schemaVersion=2;leaseId=$LeaseId;owner=@{pid=$OwnerPid;ticks=$owner.ticks};pid=$OwnerPid;purpose=$details.purpose;runId=$details.runId;chatId=$details.chatId;createdAt=(Get-Date).ToUniversalTime().ToString('o')}
    Send @{ok=$true;recovered=$recovered}
} catch { Send @{ok=$false;code='ERECOVERY';detail=$_.Exception.Message;message='Estado de execucao ambiguo. Recuperacao manual necessaria; nenhum processo sem identidade foi encerrado.'} }
finally {if($held){$mutex.ReleaseMutex()};if($mutex){$mutex.Dispose()}}
