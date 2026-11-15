param([Parameter(Mandatory=$true)][string]$Directory)
$ErrorActionPreference='Stop'
$directoryItem=Get-Item -LiteralPath $Directory
if (-not $directoryItem.PSIsContainer -or ($directoryItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid control directory' }
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
$access=New-Object Security.AccessControl.DirectorySecurity
$access.SetOwner($sid)
$access.SetAccessRuleProtection($true,$false)
$rule=New-Object Security.AccessControl.FileSystemAccessRule($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
$access.AddAccessRule($rule)
[IO.Directory]::SetAccessControl($directoryItem.FullName,$access)
$path=Join-Path $directoryItem.FullName 'control-key.txt'
if(Test-Path -LiteralPath $path){
    $item=Get-Item -LiteralPath $path
    if($item.PSIsContainer -or $item.Length -gt 512 -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Invalid control key file'}
}else{[IO.File]::WriteAllText($path,'')}
$fileAccess=New-Object Security.AccessControl.FileSecurity
$fileAccess.SetOwner($sid)
$fileAccess.SetAccessRuleProtection($true,$false)
$fileAccess.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($sid,'FullControl','Allow')))
[IO.File]::SetAccessControl($path,$fileAccess)
$bytes=New-Object byte[] 32
$random=[Security.Cryptography.RandomNumberGenerator]::Create()
try{$random.GetBytes($bytes)}finally{$random.Dispose()}
$key=[BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
[IO.File]::WriteAllText($path,$key,(New-Object Text.UTF8Encoding($false)))
@{key=$key}|ConvertTo-Json -Compress
