param(
    [Parameter(Mandatory=$true)][ValidateSet('open-plan','open-folder','open-panel')][string]$Action,
    [Parameter(Mandatory=$true)][string]$Target
)
$ErrorActionPreference='Stop'
if($Target.Contains('"')){throw 'Invalid target'}
if($Action -eq 'open-panel'){
    if($Target -notmatch '^http://127\.0\.0\.1:[0-9]{4,5}/#windows-key=[a-f0-9]{64}$'){throw 'Invalid panel target'}
    $executable=Join-Path $env:SystemRoot 'System32\rundll32.exe'
    $arguments='url.dll,FileProtocolHandler "'+$Target+'"'
}else{
    if(-not [IO.Path]::IsPathRooted($Target)){throw 'Invalid document target'}
    if($Action -eq 'open-plan'){$executable=Join-Path $env:SystemRoot 'System32\notepad.exe'}else{$executable=Join-Path $env:SystemRoot 'explorer.exe'}
    $arguments='"'+$Target+'"'
}
# The panel is hidden; explicitly show only the application requested by the operator.
Start-Process -FilePath $executable -ArgumentList $arguments -WindowStyle Normal
