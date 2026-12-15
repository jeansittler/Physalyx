$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\packaging\installer\stage_ftdi.ps1"

function Assert-Stage($Expected, $ExpectedCalls, $Native, $Admin, $Installed, $Codes,
                      [bool]$ConfirmWrites = $true, [bool]$RescanReady = $true) {
    $calls = [Collections.Generic.List[string]]::new()
    $reads = [Collections.Generic.List[int]]::new()
    $store = [Collections.Generic.List[object]]::new()
    foreach ($item in $Installed) { $store.Add($item) }
    $inventory = { $reads.Add(1); $store }
    $add = {
        param($name)
        $calls.Add($name)
        $code = $Codes[$calls.Count - 1]
        if ($code -eq 0 -and $ConfirmWrites) {
            if ($name -eq 'ftdibus.inf') { $store.Add($bus) } else { $store.Add($port) }
        }
        $code
    }
    $result = Invoke-FtdiStaging -NativeAmd64 $Native -Administrator $Admin `
        -Inventory $inventory -AddDriver $add -Log {} -RefreshDevices { $RescanReady }
    if ($result -ne $Expected -or ($calls -join ',') -ne $ExpectedCalls) {
        throw "Expected $Expected ($ExpectedCalls); got $result ($($calls -join ','))."
    }
    if ($Expected -eq 0) {
        $expectedReads = if ($ExpectedCalls) { 2 } else { 1 }
        if ($reads.Count -ne $expectedReads) { throw "Unexpected inventory count: $($reads.Count)." }
    }
}

$bus = [pscustomobject]@{
    Version = '2.12.36.20'
    Inf = "[FtdiHw.NTamd64]`n%Model%=Install,USB\VID_0403&PID_6001"
}
$port = [pscustomobject]@{
    Version = '2.12.36.21'
    Inf = "[FtdiHw.NTamd64.10.0]`n%Model%=Install,FTDIBUS\COMPORT&VID_0403&PID_6001"
}
$otherArch = [pscustomobject]@{
    Version = '2.12.36.21'
    Inf = "[FtdiHw.NTarm64]`n%Model%=Install,USB\VID_0403&PID_6001"
}
$fixture = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
$published = New-Item -ItemType Directory -Path (Join-Path $fixture published) -Force
try {
    $metadata = "[Version]`nClassGUID={36fc9e60-c465-11cf-8056-444553540000}`nDriverVer=10/28/2024,2.12.36.20`n"
    $storeInf = Join-Path $fixture ftdibus.inf
    [IO.File]::WriteAllText($storeInf, $metadata + $bus.Inf)
    foreach ($name in 'oem1.inf','oem2.inf') {
        [IO.File]::WriteAllText((Join-Path $published.FullName $name), $metadata + $bus.Inf)
    }
    [IO.File]::WriteAllText((Join-Path $published.FullName 'unrelated.inf'), '[Version]')
    $candidates = @(Get-FtdiStoreCandidates $published.FullName {
        param($path)
        if ($path -like '*unrelated.inf') { throw 'Unrelated INF reached SetupAPI.' }
        if ($path -like '*oem1.inf') { $storeInf }
    })
    if ($candidates.Count -ne 1 -or $candidates[0].Version -ne '2.12.36.20' -or
        -not (Test-FtdiModel $candidates[0].Inf 'USB\VID_0403&PID_6001')) {
        throw 'Only the compatible INF registered in the driver store should qualify.'
    }
} finally {
    [IO.Directory]::Delete($fixture, $true)
}
Assert-Stage 0 '' $true $true @($bus, $port) @()
Assert-Stage 0 'ftdiport.inf' $true $true @($bus) @(0)
Assert-Stage 0 'ftdibus.inf,ftdiport.inf' $true $true @($otherArch) @(0, 0)
# No connected device is needed. The simulated inventory is only the driver store.
Assert-Stage 0 'ftdibus.inf,ftdiport.inf' $true $true @() @(0, 0)
Assert-Stage 10 '' $false $true @() @()
Assert-Stage 11 '' $true $false @() @()
Assert-Stage 13 'ftdibus.inf' $true $true @() @(5)
Assert-Stage 14 'ftdibus.inf,ftdiport.inf' $true $true @() @(0, 5)
Assert-Stage 3010 'ftdibus.inf,ftdiport.inf' $true $true @() @(3010, 0)
Assert-Stage 17 'ftdibus.inf,ftdiport.inf' $true $true @() @(0, 0) $false
Assert-Stage 16 '' $true $true @($bus, $port) @() $true $false
foreach ($fast in @({ throw 'SetupAPI unavailable' }, { $bus }, { $otherArch; $port })) {
    $reads = [Collections.Generic.List[int]]::new()
    $result = Invoke-FtdiStaging -NativeAmd64 $true -Administrator $true -Log {} `
        -Inventory { Get-FtdiInventory -Fast $fast -Fallback { $reads.Add(1); $bus; $port } -Log {} } `
        -AddDriver { throw 'Existing drivers must not be changed.' }
    if ($result -ne 0 -or $reads.Count -ne 1) { throw 'DISM fallback must preserve both drivers.' }
}
$result = Invoke-FtdiStaging -NativeAmd64 $true -Administrator $true -Log {} `
    -Inventory { Get-FtdiInventory -Fast { $bus; $port } -Fallback { throw 'Unexpected DISM' } -Log {} } `
    -AddDriver { throw 'Existing drivers must not be changed.' }
if ($result -ne 0) { throw 'A complete inventory must skip DISM and driver writes.' }
$result = Invoke-FtdiStaging -NativeAmd64 $true -Administrator $true -Log {} `
    -Inventory { Get-FtdiInventory -Fast { $bus } -Fallback { throw 'DISM unavailable' } -Log {} } `
    -AddDriver { throw 'An inventory error must not trigger an add.' }
if ($result -ne 12) { throw 'Failure of both inventories must not report success.' }
if ((Invoke-FtdiStaging -NativeAmd64 $true -Administrator $true -Log {} `
     -Inventory { throw 'DISM unavailable' } -AddDriver { throw 'must not run' }) -ne 12) {
    throw 'Inventory failure did not stop the operation.'
}

function Assert-FtdiActivation($Expected, $Frames, $Attempts) {
    $probeCount = [Collections.Generic.List[int]]::new()
    $called = [Collections.Generic.List[string]]::new()
    $timeout = if ($Expected -eq 0) { 2 } else { 0.1 }
    $code = Complete-FtdiDevices -TimeoutSeconds $timeout -PollMilliseconds 5 -Log {} -Probe {
        $i = [Math]::Min($probeCount.Count, $Frames.Count - 1)
        $probeCount.Add($i)
        $Frames[$i]
    } -Associate { param($instance) $called.Add($instance); 0 }
    if ($code -ne $Expected -or ($called -join ',') -ne $Attempts) {
        throw "Unexpected activation result: $code ($($called -join ','))."
    }
}
$missingBus = [pscustomobject]@{ Id='bus-a'; Layer='bus'; Problem=28 }
$activeBus = [pscustomobject]@{ Id='bus-a'; Layer='bus'; Problem=0 }
$missingChild = [pscustomobject]@{ Id='port-a'; Layer='port'; Parent='bus-a'; Problem=28; PortReady=$false }
$activeChild = [pscustomobject]@{ Id='port-a'; Layer='port'; Parent='bus-a'; Problem=0; PortReady=$true }
Assert-FtdiActivation 0 @(@($missingBus), @($activeBus), @($activeBus,$missingChild), @($activeBus,$activeChild)) 'bus-a,port-a'
Assert-FtdiActivation 16 @(,@($missingBus)) 'bus-a'
Assert-FtdiActivation 0 @(,@($activeBus,$activeChild)) ''
Assert-FtdiActivation 18 @(,@()) ''
Assert-FtdiActivation 16 @(,@([pscustomobject]@{Id='bus-a'; Layer='bus'; Problem=43})) ''
