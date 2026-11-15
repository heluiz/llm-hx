# Creates only a new HX disposable lab; no network adapter or host folder sharing.
param([Parameter(Mandatory=$true)][ValidatePattern('^hx-lab-[a-f0-9]{8}$')][string]$Instance,[ValidateSet('Create','Verify')][string]$Action='Create')
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'console.ps1')
$folder=Join-Path 'C:\LLM\Cyberlab\machines' $Instance
$resultPath=Join-Path $folder 'hyperv-result.json'
$record=@{instance=$Instance;status='preparing';at=(Get-Date).ToUniversalTime().ToString('o');policy=@{memoryMiB=2048;processors=2;networkAdapters=0;samplesAllowed=$false}}
function Save-Result { $record.updatedAt=(Get-Date).ToUniversalTime().ToString('o');[IO.File]::WriteAllText($resultPath,($record|ConvertTo-Json -Depth 9),(New-Object Text.UTF8Encoding($false))) }
$vm=$null;$pipe=$null
$canSave=$false
try {
    $current=Get-Item -LiteralPath $folder
    while($current){if($current.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Linked lab directory refused'};$current=$current.Parent}
    if(Test-Path -LiteralPath $resultPath){
        if($Action -ne 'Verify'){throw 'Lab already attempted; use Verify for the owned VM'}
        $prior=Get-Content -LiteralPath $resultPath -Raw | ConvertFrom-Json
        Copy-Item -LiteralPath $resultPath -Destination ($resultPath+'.before-'+(Get-Date -Format 'yyyyMMddHHmmss')+'.json')
        foreach($property in $prior.PSObject.Properties){$record[$property.Name]=$property.Value}
        [void]$record.Remove('error')
    }
    $prepared=Get-Content -LiteralPath (Join-Path $folder 'prepared.json') -Raw | ConvertFrom-Json
    if($prepared.instance -ne $Instance){throw 'Lab manifest mismatch'}
    foreach($file in @(@{name='base.vhdx';hash=$prepared.vhd.sha256},@{name='seed.iso';hash=$prepared.seed.sha256})){
        $path=Join-Path $folder $file.name;$info=Get-Item -LiteralPath $path
        if($info.Attributes -band [IO.FileAttributes]::ReparsePoint -or (Get-FileHash -LiteralPath $path).Hash -ine $file.hash){throw 'Lab integrity mismatch'}
    }
    Import-Module Hyper-V -ErrorAction Stop
    $existing=Get-VM -Name $Instance -ErrorAction SilentlyContinue
    if($Action -eq 'Create' -and $existing){throw 'VM name already exists; no overwrite'}
    if($Action -eq 'Verify'){
        if(-not $existing -or $existing.Id.ToString() -ne $record.vmId -or $existing.Notes -ne ('HX Cyberlab owned disposable instance '+$Instance) -or -not $existing.ConfigurationLocation.StartsWith($folder+'\',[StringComparison]::OrdinalIgnoreCase) -or $existing.State -ne 'Off' -or @(Get-VMNetworkAdapter -VM $existing).Count -ne 0){throw 'Owned offline VM identity mismatch'}
        $vm=$existing
    }
    if((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1024 -lt 8192){throw 'Reserve at least 8 GiB RAM before creating lab'}
    $canSave=$true;Save-Result
    if($Action -eq 'Create'){
    $disk=Join-Path $folder 'work.vhdx'
    New-VHD -Path $disk -ParentPath (Join-Path $folder 'base.vhdx') -Differencing | Out-Null
    $vm=New-VM -Name $Instance -Generation 2 -MemoryStartupBytes 2GB -VHDPath $disk -Path (Join-Path $folder 'hyperv')
    $record.vmId=$vm.Id.ToString();Save-Result
    Set-VM -VM $vm -AutomaticCheckpointsEnabled $false -CheckpointType Standard -AutomaticStartAction Nothing -AutomaticStopAction TurnOff -Notes ('HX Cyberlab owned disposable instance '+$Instance)
    Set-VMProcessor -VM $vm -Count 2 -Maximum 50
    Set-VMMemory -VM $vm -DynamicMemoryEnabled $false -StartupBytes 2GB
    Get-VMNetworkAdapter -VM $vm | Remove-VMNetworkAdapter
    if(@(Get-VMNetworkAdapter -VM $vm).Count -ne 0){throw 'Lab networking was not removed'}
    Get-VMIntegrationService -VM $vm | Where-Object {$_.Enabled} | Disable-VMIntegrationService
    Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate MicrosoftUEFICertificateAuthority
    Add-VMDvdDrive -VM $vm -Path (Join-Path $folder 'seed.iso') | Out-Null
    Set-VMFirmware -VM $vm -FirstBootDevice (@(Get-VMHardDiskDrive -VM $vm)[0])
    Set-VMComPort -VM $vm -Number 1 -Path ('\\.\pipe\'+$Instance)
    }
    $record.status='booting';Save-Result
    $record.evidence=Invoke-HxLabConsole $vm 'ready' $Instance $folder
    Set-VMMemory -VM $vm -StartupBytes 2GB
    $snapshot=$null
    if($record.snapshotId){$snapshot=Get-VMSnapshot -VM $vm | Where-Object {$_.Id.ToString() -eq $record.snapshotId}}
    if(-not $snapshot){$snapshot=Checkpoint-VM -VM $vm -SnapshotName 'HX-baseline-offline' -Passthru}
    $record.snapshotId=$snapshot.Id.ToString();$record.status='checking-restore';Save-Result
    $written=Invoke-HxLabConsole $vm 'write-probe' $Instance $folder
    if($written.status -ne 'written'){throw 'Guest disk probe not written'}
    Restore-VMSnapshot -VMSnapshot $snapshot -Confirm:$false
    $restored=Invoke-HxLabConsole $vm 'verify-restore' $Instance $folder
    if($restored.status -ne 'verified'){throw 'Guest disk probe survived restore'}
    $verified=Get-VM -Id $vm.Id
    if($verified.MemoryStartup -ne 2GB -or @(Get-VMNetworkAdapter -VM $verified).Count -ne 0){throw 'VM resource policy mismatch'}
    $record.restoreTest=$true;$record.state=$verified.State.ToString();$record.status='ready';Save-Result
} catch {
    $record.status='error';$record.error=$_.Exception.Message
    if($canSave){Save-Result}
} finally {
    if($pipe){$pipe.Dispose()}
    if($vm){try{if((Get-VM -Id $vm.Id).State -eq 'Running'){Stop-VM -VM $vm -TurnOff -Confirm:$false}}catch{}}
}
