param([Parameter(Mandatory=$true)][ValidatePattern('^hx-lab-[a-f0-9]{8}$')][string]$Instance)
$ErrorActionPreference='Stop'
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
$admin=New-Object Security.Principal.WindowsPrincipal($identity)
if(-not $admin.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){
    $arguments=@('-NoProfile','-NonInteractive','-File',('"'+$PSCommandPath+'"'),'-Instance',$Instance)
    $elevated=Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -PassThru
    $elevated.WaitForExit()
    if($elevated.ExitCode -ne 0){throw 'Owned VM console not opened'}
    exit
}
$folder=Join-Path 'C:\LLM\Cyberlab\machines' $Instance
$result=Get-Content -LiteralPath (Join-Path $folder 'hyperv-result.json') -Raw | ConvertFrom-Json
if($result.status -ne 'ready' -or $result.instance -ne $Instance -or -not $result.restoreTest){throw 'Lab verification incomplete'}
$vm=Get-VM -Id ([guid]$result.vmId)
if($vm.Name -ne $Instance -or $vm.Notes -ne ('HX Cyberlab owned disposable instance '+$Instance) -or -not $vm.ConfigurationLocation.StartsWith($folder+'\',[StringComparison]::OrdinalIgnoreCase) -or @(Get-VMNetworkAdapter -VM $vm).Count -ne 0 -or $vm.MemoryStartup -ne 2GB){throw 'Live VM identity or isolation mismatch'}
Start-Process -FilePath "$env:SystemRoot\System32\vmconnect.exe" -ArgumentList @('localhost',$Instance) -WindowStyle Normal | Out-Null
