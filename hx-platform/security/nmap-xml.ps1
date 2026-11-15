$ErrorActionPreference='Stop'
[Console]::InputEncoding=New-Object Text.UTF8Encoding($false)
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$raw=[Console]::In.ReadToEnd()
if($raw.Length -gt 1048576 -or $raw -match '<!ENTITY'){throw 'Unsafe XML'}
# Nmap emits a bare DOCTYPE; prohibit external/internal DTD content and resolvers.
$raw=$raw -replace '<!DOCTYPE nmaprun>',''
$settings=New-Object Xml.XmlReaderSettings
$settings.DtdProcessing=[Xml.DtdProcessing]::Prohibit
$settings.XmlResolver=$null
$reader=[Xml.XmlReader]::Create((New-Object IO.StringReader($raw)),$settings)
$document=New-Object Xml.XmlDocument
$document.XmlResolver=$null
try{$document.Load($reader)}finally{$reader.Dispose()}
if($document.DocumentElement.Name -ne 'nmaprun'){throw 'Unexpected XML root'}
$hosts=@($document.SelectNodes('/nmaprun/host'))
if($hosts.Count -gt 8){throw 'Excessive hosts'}
$assets=@(foreach($hostNode in $hosts){
    $addresses=@($hostNode.SelectNodes('address[@addrtype="ipv4"]'))
    if($addresses.Count -ne 1){throw 'Missing IPv4'}
    $ports=@($hostNode.SelectNodes('ports/port'))
    if($ports.Count -gt 16){throw 'Excessive ports'}
    @{address=$addresses[0].GetAttribute('addr');state=$hostNode.status.state;ports=@(foreach($port in $ports){
        if($port.protocol -ne 'tcp'){throw 'Unexpected protocol'}
        @{port=[int]$port.portid;state=$port.state.state;service=$port.service.name;method=$port.service.method;product=([string]$port.service.product).Substring(0,[math]::Min(256,([string]$port.service.product).Length));version=([string]$port.service.version).Substring(0,[math]::Min(128,([string]$port.service.version).Length));cpe=@($port.SelectNodes('service/cpe') | Select-Object -First 8 | ForEach-Object {$_.InnerText.Substring(0,[math]::Min(256,$_.InnerText.Length))})}
    })}
})
@{engine='nmap-tcp-connect';version=$document.DocumentElement.GetAttribute('version');assets=$assets;finished=$document.nmaprun.runstats.finished.exit} | ConvertTo-Json -Depth 8 -Compress
