param([Parameter(Mandatory=$true)][ValidateSet('Seal','Open')][string]$Action)
$ErrorActionPreference='Stop'
[Console]::InputEncoding=New-Object Text.UTF8Encoding($false)
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$bytes=$null;$plain=$null
try {
    Add-Type -AssemblyName System.Security
    $raw=[Console]::In.ReadToEnd();if($raw.Length -gt 32768){throw 'Input refused'}
    $inputValue=$raw|ConvertFrom-Json;$entropy=[Convert]::FromBase64String($inputValue.entropy)
    if($entropy.Length -ne 32){throw 'Context refused'}
    if($Action -eq 'Seal'){
        $bytes=[Text.Encoding]::UTF8.GetBytes([string]$inputValue.secret)
        $sealed=[Security.Cryptography.ProtectedData]::Protect($bytes,$entropy,[Security.Cryptography.DataProtectionScope]::CurrentUser)
        @{value=[Convert]::ToBase64String($sealed)}|ConvertTo-Json -Compress
    }else{
        $bytes=[Convert]::FromBase64String($inputValue.sealed)
        $plain=[Security.Cryptography.ProtectedData]::Unprotect($bytes,$entropy,[Security.Cryptography.DataProtectionScope]::CurrentUser)
        @{value=[Text.Encoding]::UTF8.GetString($plain)}|ConvertTo-Json -Compress
    }
}catch{[Console]::Error.WriteLine('Credential protection failed');exit 1}
finally{if($bytes){[Array]::Clear($bytes,0,$bytes.Length)};if($plain){[Array]::Clear($plain,0,$plain.Length)}}
