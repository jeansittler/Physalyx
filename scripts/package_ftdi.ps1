# Package only: callers must have validated the bundle and the test results.
param(
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Iscc,
    [Parameter(Mandatory)][string]$FtdiArchive,
    [Parameter(Mandatory)][string]$Bundle,
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][hashtable]$SigningArguments
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = Split-Path -Parent $PSScriptRoot
$sign = Join-Path $PSScriptRoot 'sign_release.ps1'
$signTool = $SigningArguments.SignTool
$output = Join-Path $root 'artifacts\ftdi-validation'
$installerName = "Physalyx-Setup-FTDI-Validation-Auto-$Version.exe"
$final = Join-Path $output $installerName
if (Test-Path -LiteralPath $final) { throw "Refusing to overwrite $final" }
& $sign @SigningArguments -CheckOnly
& $sign @SigningArguments -FilePath (Join-Path $Bundle 'Physalyx.exe') -VerifyOnly
$work = Join-Path $output ('packaging-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work -Force | Out-Null
$stage = Join-Path $work 'stage'

function Invoke-ExternalInno([string]$Name, [string]$Script, [string[]]$Defines, [string]$Executable) {
    $runtimeDir = Join-Path $work "$Name-runtime"
    New-Item -ItemType Directory -Path $runtimeDir | Out-Null
    $arguments = @($Defines) + "/DExternalSignedUninstallerDir=$runtimeDir" + $Script
    $firstLog = Join-Path $work "$Name-prepare.log"
    $previous = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $Iscc @arguments *> $firstLog
        $firstExit = $LASTEXITCODE
    } finally { $ErrorActionPreference = $previous }
    $runtime = @(Get-ChildItem -LiteralPath $runtimeDir -File -Filter 'uninst-*.e32')
    if ($firstExit -ne 2 -or $runtime.Count -ne 1 -or
        !(Select-String -LiteralPath $firstLog -SimpleMatch $runtime[0].Name -Quiet)) {
        throw "Unexpected Inno preparation result ($firstExit): $firstLog"
    }
    & $sign @SigningArguments -FilePath $runtime[0].FullName
    $signedHash = (Get-FileHash -LiteralPath $runtime[0].FullName).Hash
    $finalLog = Join-Path $work "$Name-compile.log"
    try {
        $ErrorActionPreference = 'Continue'
        & $Iscc @arguments *> $finalLog
        $secondExit = $LASTEXITCODE
    } finally { $ErrorActionPreference = $previous }
    if ($secondExit -ne 0) { throw "Inno compilation failed ($secondExit): $finalLog" }
    if ((Get-FileHash -LiteralPath $runtime[0].FullName).Hash -ne $signedHash) {
        throw 'Signed Inno runtime changed during packaging.'
    }
    & $sign @SigningArguments -FilePath $Executable
}

Push-Location $root
try {
    & $Python -m scripts.prepare_ftdi_payload --archive $FtdiArchive --output $stage --sign-tool $signTool
    if ($LASTEXITCODE -ne 0) { throw 'FTDI payload validation failed.' }
    $repair = Join-Path $stage 'Physalyx-Ftdi-Repair.exe'
    Invoke-ExternalInno 'repair' 'packaging/installer/ftdi-repair.iss' @("/DFtdiStage=$stage") $repair
    $repairHash = (Get-FileHash -LiteralPath $repair -Algorithm SHA256).Hash
    $outer = Join-Path $work $installerName
    Invoke-ExternalInno 'installer' 'packaging/installer/Physalix.iss' @(
        "/DAppVersion=$Version", "/DSourceDir=$Bundle", "/DArtifactDir=$work",
        "/DFtdiRepairFile=$repair", "/DFtdiRepairHash=$repairHash", "/DFtdiStage=$stage"
    ) $outer
    if ((Get-FileHash -LiteralPath $repair -Algorithm SHA256).Hash -ne $repairHash) {
        throw 'The signed FTDI assistant changed after its registry hash was computed.'
    }
    $digest = (Get-FileHash -LiteralPath $outer -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::Move($outer, $final)
    "$digest  $installerName" | Set-Content -LiteralPath "$final.sha256" -Encoding ascii
    Write-Host "Embedded assistant HKLM SHA-256: $repairHash"
    Get-Item -LiteralPath $final | Select-Object FullName, Length
    Write-Host "Installer SHA-256: $digest"
} finally { Pop-Location }
