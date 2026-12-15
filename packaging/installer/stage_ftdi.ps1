# Executed only by the optional installer after consent and payload verification.
param([string]$LogPath)
$ErrorActionPreference = 'Stop'

function Initialize-FtdiHost {
    # This process is dedicated to FTDI. Do this before any module-backed command.
    $global:PSModuleAutoLoadingPreference = 'None'
    $system = [Environment]::SystemDirectory
    $windows = [IO.Path]::GetDirectoryName($system)
    foreach ($name in [Environment]::GetEnvironmentVariables('Process').Keys) {
        # Do not change any Windows or PowerShell policy override.
        if ($name -notin @('SystemRoot', 'windir', 'PSExecutionPolicyPreference', '__PSLockdownPolicy')) {
            [Environment]::SetEnvironmentVariable($name, $null, 'Process')
        }
    }
    $env:SystemRoot = $windows
    $env:windir = $windows
    $env:Path = "$system;$windows"
    $env:PATHEXT = '.EXE'
    $env:ComSpec = [IO.Path]::Combine($system, 'cmd.exe')
    $env:PSModulePath = [IO.Path]::Combine($system, 'WindowsPowerShell\v1.0\Modules')
    $env:TEMP = $PSScriptRoot
    $env:TMP = $PSScriptRoot
    [Environment]::CurrentDirectory = $system
    return $system
}

function Assert-ProtectedFtdiPath([IO.FileSystemInfo]$Item) {
    if ($Item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Point de reanalyse refuse : $($Item.FullName)"
    }
    $trusted = @('S-1-5-18', 'S-1-5-32-544',
        'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    $acl = $Item.GetAccessControl()
    $sid = [Security.Principal.SecurityIdentifier]
    if ($acl.GetOwner($sid).Value -notin $trusted) {
        throw "Proprietaire non approuve : $($Item.FullName)"
    }
    foreach ($ace in $acl.GetAccessRules($true, $true, $sid)) {
        if ($ace.AccessControlType -eq 'Allow' -and
            -not ($ace.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -and
            $ace.IdentityReference.Value -notin $trusted -and
            ($ace.FileSystemRights -band 0xD0156)) {
            throw "Droits de modification trop larges : $($Item.FullName)"
        }
    }
}

function Assert-ProtectedFtdiTree([IO.DirectoryInfo]$Root) {
    Assert-ProtectedFtdiPath $Root
    foreach ($entry in $Root.EnumerateFileSystemInfos()) {
        if ($entry -is [IO.DirectoryInfo]) { Assert-ProtectedFtdiTree $entry }
        else { Assert-ProtectedFtdiPath $entry }
    }
}

function Import-FtdiSystemModule([string]$Name) {
    # Check the directory and every manifest dependency before import.
    $root = [IO.DirectoryInfo]::new([IO.Path]::Combine($env:PSModulePath, $Name))
    Assert-ProtectedFtdiTree $root
    Import-Module ([IO.Path]::Combine($root.FullName, "$Name.psd1")) -Global -ErrorAction Stop
}

function Test-FtdiModel([string]$Inf, [string]$HardwareId) {
    $section = ''
    $model = ',\s*' + [regex]::Escape($HardwareId) + '(?:\s*[,;]|\s*$)'
    foreach ($line in ($Inf -split '\r?\n')) {
        if ($line -match '^\s*\[([^\]]+)\]') { $section = $Matches[1] }
        elseif ($section -match '\.NTamd64(?:\.|$)' -and
                $line -notmatch '^\s*;' -and $line -match $model) { return $true }
    }
    return $false
}

function Get-FtdiStoreCandidates([string]$InfDirectory, [scriptblock]$ResolveStoreInf) {
    foreach ($path in [IO.Directory]::EnumerateFiles($InfDirectory, '*.inf')) {
        $published = [IO.File]::ReadAllText($path)
        if ($published.IndexOf('PID_6001', [StringComparison]::OrdinalIgnoreCase) -lt 0 -or
            -not ((Test-FtdiModel $published 'USB\VID_0403&PID_6001') -or
                  (Test-FtdiModel $published 'FTDIBUS\COMPORT&VID_0403&PID_6001'))) { continue }
        # A published INF alone does not prove that the package is in the store.
        $storeInf = & $ResolveStoreInf $path
        if (-not $storeInf) { continue }
        $inf = [IO.File]::ReadAllText($storeInf)
        if ($inf -notmatch '(?im)^\s*ClassGUID\s*=\s*\{(?:36fc9e60-c465-11cf-8056-444553540000|4d36e978-e325-11ce-bfc1-08002be10318)\}\s*(?:;[^\r\n]*)?$') { continue }
        $version = [regex]::Match($inf, '(?im)^\s*DriverVer\s*=\s*[^,\r\n]+,\s*([^;\s]+)').Groups[1].Value
        [pscustomobject]@{ Version = $version; Inf = $inf }
    }
}

function Get-FtdiInventory([scriptblock]$Fast, [scriptblock]$Fallback, [scriptblock]$Log) {
    try {
        $candidates = @(& $Fast)
        $hasBus = $candidates | Where-Object { Test-FtdiModel $_.Inf 'USB\VID_0403&PID_6001' }
        $hasPort = $candidates | Where-Object { Test-FtdiModel $_.Inf 'FTDIBUS\COMPORT&VID_0403&PID_6001' }
        if ($hasBus -and $hasPort) { return $candidates }
        & $Log 'Inventaire rapide incomplet : confirmation par DISM.'
    } catch {
        & $Log "Inventaire rapide indisponible : $_. Confirmation par DISM."
    }
    return @(& $Fallback)
}

function Get-FtdiDismInventory {
    Import-FtdiSystemModule Microsoft.PowerShell.Utility
    Import-FtdiSystemModule Dism
    foreach ($driver in (Dism\Get-WindowsDriver -Online -All)) {
        if ($driver.ClassName -notin @('USB','Ports')) { continue }
        [pscustomobject]@{
            Version = $driver.Version
            Inf = [IO.File]::ReadAllText($driver.OriginalFileName)
        }
    }
}

function Complete-FtdiDevices {
    param([scriptblock]$Probe, [scriptblock]$Associate, [scriptblock]$Log,
          [double]$TimeoutSeconds = 15, [int]$PollMilliseconds = 350, [scriptblock]$Scan = {})
    $clock = [Diagnostics.Stopwatch]::StartNew()
    & $Log 'Premiere interrogation Plug and Play.'
    $nodes = @(& $Probe)
    & $Log "Premiere interrogation terminee : $($nodes.Count) noeud(s) FTDI."
    $roots = @($nodes | Where-Object Layer -eq 'bus')
    if (-not $roots.Count) { & $Log 'FTDI : precharge, aucun appareil connecte.'; return 18 }
    $attempted = @{}
    $rescanned = @{}
    do {
        $ready = 0
        $changed = $false
        foreach ($root in $roots) {
            $bus = $nodes | Where-Object Id -eq $root.Id | Select-Object -First 1
            if (-not $bus) { continue }
            if ($null -ne $bus.Problem -and $bus.Problem -notin @(0,28)) {
                & $Log "$($bus.Id) : autre erreur Windows $($bus.Problem), aucune modification."
                return 16
            }
            $relevant = @($bus)
            if ($null -ne $bus.Problem -and $bus.Problem -eq 0) {
                $relevant += @($nodes | Where-Object { $_.Layer -eq 'port' -and $_.Parent -eq $bus.Id })
                if ($relevant.Count -eq 1 -and $attempted.ContainsKey($bus.Id) -and
                    -not $rescanned.ContainsKey($bus.Id)) {
                    $rescanned[$bus.Id] = $true
                    & $Scan $bus.Id
                    $changed = $true
                }
            }
            $rootReady = $false
            foreach ($node in $relevant) {
                if ($node.Layer -eq 'port' -and $node.PortReady -and $node.Problem -eq 0) {
                    $rootReady = $true
                } elseif ($null -ne $node.Problem -and $node.Problem -eq 28 -and -not $attempted.ContainsKey($node.Id)) {
                    $attempted[$node.Id] = $true
                    & $Log "Association ciblee code 28 : $($node.Id)"
                    $status = & $Associate $node.Id
                    $changed = $true
                    & $Log "DiInstallDevice : $status"
                    if ($status -eq 3010) { return 3010 }
                    # Windows may have changed the node concurrently; poll before declaring failure.
                }
            }
            if ($rootReady) { $ready++ }
        }
        if ($ready -ge $roots.Count) { & $Log 'FTDI : ports COM verifies pour les appareils connectes.'; return 0 }
        if ($clock.Elapsed.TotalSeconds -ge $TimeoutSeconds) { break }
        if (-not $changed) {
            $remaining = $TimeoutSeconds * 1000 - $clock.Elapsed.TotalMilliseconds
            [Threading.Thread]::Sleep([int][Math]::Max(0, [Math]::Min($PollMilliseconds, $remaining)))
        }
        $nodes = @(& $Probe)
    } while ($true)
    foreach ($node in $nodes) {
        & $Log "Etat final FTDI : $($node.Id), code $($node.Problem), COM actif $($node.PortReady)."
    }
    return 16
}

function Initialize-FtdiNativeApi {
    if ('PhysalyxFtdi.Device' -as [type]) { return }
    # Module autoload is disabled by the hardened installer host.
    Import-FtdiSystemModule Microsoft.PowerShell.Utility
    Microsoft.PowerShell.Utility\Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
namespace PhysalyxFtdi {
  public static class Device {
    [StructLayout(LayoutKind.Sequential)]
    struct Info { public int Size; public Guid Class; public uint Node; public IntPtr Reserved; }
    [DllImport("cfgmgr32.dll", CharSet=CharSet.Unicode)]
    static extern uint CM_Locate_DevNodeW(out uint node, string id, uint flags);
    [DllImport("cfgmgr32.dll")]
    static extern uint CM_Get_DevNode_Status(out uint status, out uint problem, uint node, uint flags);
    [DllImport("setupapi.dll", SetLastError=true)]
    static extern IntPtr SetupDiCreateDeviceInfoList(IntPtr guid, IntPtr window);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool SetupDiOpenDeviceInfoW(IntPtr set, string id, IntPtr window, uint flags, ref Info info);
    [DllImport("setupapi.dll")]
    static extern bool SetupDiDestroyDeviceInfoList(IntPtr set);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool SetupGetInfDriverStoreLocationW(string inf, IntPtr platform, IntPtr locale,
        StringBuilder path, uint capacity, out uint required);
    [DllImport("newdev.dll", SetLastError=true)]
    static extern bool DiInstallDevice(IntPtr window, IntPtr set, ref Info info, IntPtr driver, uint flags, out bool reboot);
    public static string StoreInf(string publishedInf) {
      uint required;
      var path = new StringBuilder(260);
      if (!SetupGetInfDriverStoreLocationW(publishedInf, IntPtr.Zero, IntPtr.Zero,
          path, (uint)path.Capacity, out required)) {
        int error = Marshal.GetLastWin32Error();
        if (error == 2 || error == 3 || error == 1168) return null;
        if (error != 122) throw new System.ComponentModel.Win32Exception(error, publishedInf);
        path.EnsureCapacity((int)required);
        if (!SetupGetInfDriverStoreLocationW(publishedInf, IntPtr.Zero, IntPtr.Zero,
            path, (uint)path.Capacity, out required))
          throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error(), publishedInf);
      }
      return path.ToString();
    }
    public static int Associate(string id) {
      IntPtr set = SetupDiCreateDeviceInfoList(IntPtr.Zero, IntPtr.Zero);
      if (set == new IntPtr(-1)) return Marshal.GetLastWin32Error();
      try {
        Info info = new Info { Size = Marshal.SizeOf(typeof(Info)) };
        if (!SetupDiOpenDeviceInfoW(set, id, IntPtr.Zero, 0, ref info)) return Marshal.GetLastWin32Error();
        uint node, status, problem;
        if (CM_Locate_DevNodeW(out node, id, 0) != 0 || node != info.Node ||
            CM_Get_DevNode_Status(out status, out problem, node, 0) != 0 ||
            (status & 0x400) == 0 || problem != 28) return 1168;
        bool reboot;
        if (!DiInstallDevice(IntPtr.Zero, set, ref info, IntPtr.Zero, 0, out reboot))
          return Marshal.GetLastWin32Error();
        return reboot ? 3010 : 0;
      } finally { SetupDiDestroyDeviceInfoList(set); }
    }
  }
}
'@
}

function Invoke-FtdiStaging {
    param(
        [bool]$NativeAmd64, [bool]$Administrator,
        [scriptblock]$Inventory, [scriptblock]$AddDriver, [scriptblock]$Log,
        [scriptblock]$RefreshDevices = { $true }
    )
    if (-not $NativeAmd64) { & $Log 'Architecture native incompatible.'; return 10 }
    if (-not $Administrator) { & $Log 'Droits administrateur requis.'; return 11 }

    $ids = [ordered]@{
        'ftdibus.inf' = 'USB\VID_0403&PID_6001'
        'ftdiport.inf' = 'FTDIBUS\COMPORT&VID_0403&PID_6001'
    }
    & $Log 'Inventaire initial du magasin.'
    try { $installed = @(& $Inventory) }
    catch { & $Log "Inventaire indisponible : $_"; return 12 }
    $restart = $false
    $completed = 0
    $changed = $false
    foreach ($inf in $ids.Keys) {
        $compatible = $null
        foreach ($candidate in $installed) {
            if (Test-FtdiModel $candidate.Inf $ids[$inf]) { $compatible = $candidate; break }
        }
        if ($compatible) {
            & $Log "$inf : paquet compatible deja dans le magasin ($($compatible.Version))."
        } else {
            & $Log "Prechargement : $inf."
            try { $result = & $AddDriver $inf }
            catch { & $Log "$inf : execution impossible : $_"; $result = -1 }
            & $Log "$inf : code PnPUtil $result."
            if ($result -eq 3010) { $restart = $true }
            elseif ($result -ne 0) {
                & $Log "Interruption apres $completed couche(s) disponible(s). Redemarrage signale : $restart."
                if ($completed -gt 0) { return 14 }
                return 13
            }
            $changed = $true
        }
        $completed++
    }
    if ($restart) { return 3010 }
    if ($changed) {
        & $Log 'Verification du magasin apres prechargement.'
        try { $installed = @(& $Inventory) }
        catch { & $Log "Verification finale indisponible : $_"; return 17 }
        foreach ($inf in $ids.Keys) {
            $found = $false
            foreach ($candidate in $installed) {
                if (Test-FtdiModel $candidate.Inf $ids[$inf]) { $found = $true; break }
            }
            & $Log "$inf : presence dans le magasin confirmee = $found."
            if (-not $found) { return 17 }
        }
    }
    & $Log 'Verification des peripheriques presents.'
    try { $state = & $RefreshDevices; if ($state -is [int]) { return $state }; if (-not $state) { return 16 } }
    catch { & $Log "Configuration ciblee indisponible : $_"; return 16 }
    return 0
}

if ($MyInvocation.InvocationName -ne '.') {
    $stageClock = [Diagnostics.Stopwatch]::StartNew()
    $system = Initialize-FtdiHost
    $log = {
        param($message)
        [IO.File]::AppendAllText($LogPath, ('{0} [{1} +{2} ms]' -f
            $message, [DateTimeOffset]::Now.ToString('HH:mm:ss.fff'), $stageClock.ElapsedMilliseconds) + "`r`n",
            [Text.Encoding]::UTF8)
    }
    # The elevated Inno setup creates an ACL-protected temporary directory.
    # Check it and the exact payload again before using any privileged dependency.
    try {
        Assert-ProtectedFtdiPath ([IO.DirectoryInfo]::new([IO.Path]::GetDirectoryName($PSScriptRoot)))
        Assert-ProtectedFtdiTree ([IO.DirectoryInfo]::new($PSScriptRoot))
        Assert-ProtectedFtdiPath ([IO.FileInfo]::new([IO.Path]::Combine($system, 'pnputil.exe')))
    } catch { exit 15 }
    & $log 'Hote initialise, permissions verifiees.'
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    $admin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    $architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture
    $result = Invoke-FtdiStaging -NativeAmd64 ($architecture -eq 'X64') -Administrator $admin -Log $log `
        -Inventory {
            Get-FtdiInventory -Log $log -Fallback { Get-FtdiDismInventory } -Fast {
                Initialize-FtdiNativeApi
                & $log 'API Windows disponible, lecture des INF publies.'
                Get-FtdiStoreCandidates ([IO.Path]::Combine($env:windir, 'INF')) {
                    param($path)
                    [PhysalyxFtdi.Device]::StoreInf($path)
                }
            }
        } -AddDriver {
            param($inf)
            # Windows PowerShell 5.1 can wrap native stderr as ErrorRecord.
            $ErrorActionPreference = 'Continue'
            & ([IO.Path]::Combine($system, 'pnputil.exe')) '/add-driver' ([IO.Path]::Combine($PSScriptRoot, $inf)) 2>&1 |
                ForEach-Object { & $log ([string]$_) }
            return $LASTEXITCODE
        } -RefreshDevices {
            # /install applies to all matching devices; select a specific code-28 node instead.
            Import-FtdiSystemModule CimCmdlets
            Import-FtdiSystemModule PnpDevice
            & $log 'Modules de detection charges.'
            Complete-FtdiDevices -Log $log -Scan {
                param($id)
                $ErrorActionPreference = 'Continue'
                & $log "Debut de la redetection ciblee : $id"
                & ([IO.Path]::Combine($system, 'pnputil.exe')) '/scan-devices' '/instanceid' $id 2>&1 |
                    ForEach-Object { & $log ([string]$_) }
                & $log "Redetection ciblee $id : $LASTEXITCODE"
            } -Associate {
                param($id)
                Initialize-FtdiNativeApi
                [PhysalyxFtdi.Device]::Associate($id)
            } -Probe {
                $ports = [IO.Ports.SerialPort]::GetPortNames()
                foreach ($device in (PnpDevice\Get-PnpDevice -PresentOnly)) {
                    if ($device.InstanceId -match '^USB\\VID_0403&PID_6001\\') { $layer = 'bus' }
                    elseif ($device.InstanceId -match '^FTDIBUS\\(?:VID_0403\+PID_6001\+|COMPORT&VID_0403&PID_6001\\)') { $layer = 'port' }
                    else { continue }
                    $properties = @(PnpDevice\Get-PnpDeviceProperty -InstanceId $device.InstanceId -KeyName @(
                        'DEVPKEY_Device_ProblemCode', 'DEVPKEY_Device_Parent') -ErrorAction SilentlyContinue)
                    $problem = ($properties | Where-Object KeyName -eq 'DEVPKEY_Device_ProblemCode').Data
                    $parent = ($properties | Where-Object KeyName -eq 'DEVPKEY_Device_Parent').Data
                    $portReady = $device.FriendlyName -match '\((COM\d+)\)\s*$' -and $Matches[1] -in $ports
                    [pscustomobject]@{ Id=$device.InstanceId; Layer=$layer; Parent=$parent; Problem=$problem; PortReady=$portReady }
                }
            }
        }
    & $log "Fin de la preparation FTDI : $result."
    exit $result
}
