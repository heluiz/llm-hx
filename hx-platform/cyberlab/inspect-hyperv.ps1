# Read-only inventory. Does not start, create, change or delete virtual machines.
param([Parameter(Mandatory=$true)][string]$OutputFile)
$ErrorActionPreference='Stop'
$result=@{at=(Get-Date).ToUniversalTime().ToString('o');available=$false;machines=@();switches=@()}
try {
    Import-Module Hyper-V -ErrorAction Stop
    $result.machines=@(Get-VM -ErrorAction Stop | ForEach-Object {
        @{id=$_.Id.ToString();name=$_.Name;state=$_.State.ToString();generation=$_.Generation;memoryStartupBytes=$_.MemoryStartup;checkpointType=$_.CheckpointType.ToString();checkpoints=@(Get-VMSnapshot -VM $_ | ForEach-Object { @{id=$_.Id.ToString();name=$_.Name;type=$_.SnapshotType.ToString()} });network=@(Get-VMNetworkAdapter -VM $_ | ForEach-Object { @{name=$_.Name;switchId=$_.SwitchId.ToString();switchName=$_.SwitchName} })}
    })
    $result.switches=@(Get-VMSwitch | ForEach-Object { @{id=$_.Id.ToString();name=$_.Name;type=$_.SwitchType.ToString()} })
    $result.available=$true
} catch {$result.error=$_.Exception.Message}
$directory=Split-Path -Parent ([IO.Path]::GetFullPath($OutputFile))
$allowed=Join-Path $env:LOCALAPPDATA 'LLM-HX\controls'
if(-not $directory.StartsWith($allowed+'\',[StringComparison]::OrdinalIgnoreCase) -or (Split-Path -Leaf $OutputFile) -ne 'hyperv.json'){throw 'Inventory destination outside private controls'}
[void][IO.Directory]::CreateDirectory($directory)
[IO.File]::WriteAllText($OutputFile,($result|ConvertTo-Json -Depth 8),(New-Object Text.UTF8Encoding($false)))
