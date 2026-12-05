param([string]$Armcc = 'D:/32/ARM/ARMCC/Bin/armcc.exe')

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
$assemblyFile = Join-Path ([IO.Path]::GetTempPath()) ("u0_r1_abi_{0}.s" -f [Guid]::NewGuid())
$includes = @(
    'CM7/ApplicationV3/Runtime',
    'CM7/ApplicationV3/Core',
    'Common/Inc',
    'CM7/Platform',
    'Middlewares/Third_Party/FreeRTOS/Source/include',
    'Middlewares/Third_Party/FreeRTOS/Source/portable/RVDS/ARM_CM7/r0p1',
    'Drivers/CMSIS/Include',
    'Drivers/CMSIS/Device/ST/STM32H7xx/Include'
) | ForEach-Object { "-I$_" }
$versionLog = & $Armcc --vsn 2>&1
if ($LASTEXITCODE -ne 0) { throw ($versionLog -join [Environment]::NewLine) }
$compilerVersion = $versionLog | ForEach-Object { $_.ToString() } | Where-Object { $_.StartsWith('Component:') }
if (!$compilerVersion) { throw 'Cannot read ARMCC version' }

Push-Location $root
try {
    $probe = 'Tests/Ethernet/RtpJpegAudit/R1/mailbox_abi_probe.c'
    $compileLog = & $Armcc --cpu=Cortex-M7 --c99 -DCORE_CM7 -DSTM32H747xx @includes -S $probe -o $assemblyFile 2>&1
    if ($LASTEXITCODE -ne 0 -or $compileLog) {
        throw ($compileLog -join [Environment]::NewLine)
    }
    $listing = Get-Content -LiteralPath $assemblyFile -Raw
    $block = [regex]::Match($listing, '(?m)^g_r1_probe_sizes\r?\n(?:[ \t]+DCD[ \t]+0x[0-9A-Fa-f]+\r?\n){5}')
    if (!$block.Success) { throw 'Expected five ABI size words in the listing' }
    $sizes = [regex]::Matches($block.Value, '0x([0-9A-Fa-f]+)') | ForEach-Object {
        [Convert]::ToInt32($_.Groups[1].Value, 16)
    }
    [ordered]@{
        status = 'PASS'
        compiler = $compilerVersion.ToString() -replace '^Component: ', ''
        cpu = 'Cortex-M7'
        compile_only = $true
        assertions = 12
        errors = 0
        warnings = 0
        AppMessage_t = $sizes[0]
        CameraFrame_t = $sizes[1]
        AppV3ServiceCommand_t = $sizes[2]
        candidate_envelope = $sizes[3]
        candidate_config = $sizes[4]
    } | ConvertTo-Json
} finally {
    Pop-Location
    if (Test-Path -LiteralPath $assemblyFile) {
        Remove-Item -LiteralPath $assemblyFile
    }
}
