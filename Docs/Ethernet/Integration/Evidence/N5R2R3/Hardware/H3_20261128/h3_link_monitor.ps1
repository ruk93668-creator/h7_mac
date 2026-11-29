param([int]$CaptureId,[string]$LogFile)
'Time,Status,LinkSpeed' | Set-Content -LiteralPath $LogFile -Encoding ASCII
$last=''
while(Get-Process -Id $CaptureId -ErrorAction SilentlyContinue) {
    try {
        $adapter=Get-NetAdapter -InterfaceIndex 10 -ErrorAction Stop
        $value="$($adapter.Status),$($adapter.LinkSpeed)"
    } catch {
        $value='Unavailable,'
    }
    if($value -ne $last) {
        "$(Get-Date -Format o),$value" | Add-Content -LiteralPath $LogFile -Encoding ASCII
        $last=$value
    }
    Start-Sleep -Milliseconds 400
}
