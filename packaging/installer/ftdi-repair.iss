#ifndef FtdiStage
  #error A qualified FTDI stage is required
#endif
#ifndef ExternalSignedUninstallerDir
  #error The FTDI assistant requires an externally signed Inno runtime
#endif
#if Ver < EncodeVer(6,5,0)
  #error Inno Setup 6.5 or later is required for FTDI
#endif

[Setup]
AppName=Pilote USB FTDI pour Physalyx
AppVersion=2.12.36.20
CreateAppDir=no
Uninstallable=no
PrivilegesRequired=admin
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.17763
SignedUninstaller=yes
SignedUninstallerDir={#ExternalSignedUninstallerDir}
OutputDir={#FtdiStage}
OutputBaseFilename=Physalyx-Ftdi-Repair
SetupLogging=yes
SetupMutex=Physalyx-Ftdi-Repair
DisableReadyPage=yes
CloseApplications=no
RestartApplications=no

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Files]
Source: "{#FtdiStage}\ftdi-licence.txt"; Flags: dontcopy
Source: "{#FtdiStage}\payload\*"; DestDir: "{tmp}\PhysalyxFTDI"; Flags: recursesubdirs deleteafterinstall; Check: ShouldStageFtdi

[Code]
#define FtdiStandalone
#include "ftdi-setup.iss"
