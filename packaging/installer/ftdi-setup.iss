var
  FtdiConsent: TWizardPage;
  AcceptFtdi, RefuseFtdi: TNewRadioButton;
  FtdiExitCode: Integer;
  FtdiAccepted: Boolean;

procedure UpdateFtdiNext(Sender: TObject);
begin
  if AcceptFtdi.Checked then WizardForm.NextButton.Caption := 'J''accepte'
  else WizardForm.NextButton.Caption := SetupMessage(msgButtonNext);
end;

procedure InitializeWizard;
var
  Terms: TNewMemo;
  Lines: TArrayOfString;
  Notice: String;
  Index: Integer;
begin
  FtdiExitCode := 20;
  if WizardSilent or not IsX64OS or not IsAdminInstallMode then
  begin
    Log('FTDI : prechargement ignore (execution silencieuse, architecture ou droits).');
    exit;
  end;
  try
    ExtractTemporaryFile('ftdi-licence.txt');
    if not LoadStringsFromFile(ExpandConstant('{tmp}\ftdi-licence.txt'), Lines) then
      exit;
    for Index := 0 to GetArrayLength(Lines) - 1 do
      Notice := Notice + Lines[Index] + #13#10;
    if Trim(Notice) = '' then exit;
#ifndef FtdiStandalone
    ExtractTemporaryFile('physalyx-gpl.txt');
    if not LoadStringsFromFile(ExpandConstant('{tmp}\physalyx-gpl.txt'), Lines) then exit;
    Notice := 'Pilote USB FTDI (composants FTDI authentiques)' + #13#10 + Notice + #13#10 +
      'Licence de Physalyx (GPL)' + #13#10;
    for Index := 0 to GetArrayLength(Lines) - 1 do
      Notice := Notice + Lines[Index] + #13#10;
#endif
    FtdiConsent := CreateCustomPage(wpSelectDir, 'Conditions de licence',
      'Pour installer le pilote USB, lisez les conditions FTDI puis cliquez sur « J''accepte ».');
    Terms := TNewMemo.Create(FtdiConsent);
    Terms.Parent := FtdiConsent.Surface;
    Terms.Width := FtdiConsent.SurfaceWidth;
    Terms.Height := FtdiConsent.SurfaceHeight - ScaleY(58);
    Terms.ScrollBars := ssVertical;
    Terms.ReadOnly := True;
    Terms.Text := Notice;
    AcceptFtdi := TNewRadioButton.Create(FtdiConsent);
    AcceptFtdi.Parent := FtdiConsent.Surface;
    AcceptFtdi.Top := Terms.Height + ScaleY(8);
    AcceptFtdi.Width := FtdiConsent.SurfaceWidth;
    AcceptFtdi.Caption := 'Installer le pilote de communication USB (FTDI).';
    RefuseFtdi := TNewRadioButton.Create(FtdiConsent);
    RefuseFtdi.Parent := FtdiConsent.Surface;
    RefuseFtdi.Top := AcceptFtdi.Top + ScaleY(24);
    RefuseFtdi.Width := FtdiConsent.SurfaceWidth;
    RefuseFtdi.Caption := 'Continuer sans installer le pilote USB.';
    AcceptFtdi.Checked := True;
    AcceptFtdi.OnClick := @UpdateFtdiNext;
    RefuseFtdi.OnClick := @UpdateFtdiNext;
  except
    Log('FTDI : conditions indisponibles, composant ignore. ' + GetExceptionMessage);
  end;
end;

#ifdef FtdiStandalone
function GetCustomSetupExitCode: Integer;
begin
  Result := FtdiExitCode;
end;
#endif

procedure CurPageChanged(CurPageID: Integer);
begin
  if FtdiConsent <> nil then
    if CurPageID = FtdiConsent.ID then
    begin
      FtdiAccepted := False;
      if AcceptFtdi <> nil then UpdateFtdiNext(nil);
    end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if FtdiConsent <> nil then
    if CurPageID = FtdiConsent.ID then
    begin
      Result := (AcceptFtdi <> nil) and (RefuseFtdi <> nil);
      if Result then FtdiAccepted := AcceptFtdi.Checked and not RefuseFtdi.Checked;
    end;
end;

function ShouldStageFtdi: Boolean;
begin
  Result := FtdiAccepted;
end;

function CheckFtdiFile(const Path, Expected: String): Boolean;
begin
  Result := FileExists(Path);
  if Result then Result := CompareText(GetSHA256OfFile(Path), Expected) = 0;
  if not Result then Log('FTDI : integrite invalide : ' + Path);
end;

#include AddBackslash(FtdiStage) + "ftdi-verify.iss"

type
  TFtdiStartupInfo = record
    Size: Cardinal;
    Reserved, Desktop, Title: THandle;
    X, Y, XSize, YSize, XChars, YChars, Fill, Flags: Cardinal;
    ShowWindow, ReservedSize: Word;
    ReservedData, StdIn, StdOut, StdErr: THandle;
  end;
  TFtdiProcessInfo = record
    Process, Thread: THandle;
    ProcessId, ThreadId: Cardinal;
  end;

function FtdiCreateProcess(const Application, CommandLine: String;
  ProcessAttributes, ThreadAttributes: THandle; InheritHandles: Boolean;
  Flags: Cardinal; const Environment, CurrentDirectory: String;
  var Startup: TFtdiStartupInfo; var Process: TFtdiProcessInfo): Boolean;
  external 'CreateProcessW@kernel32.dll stdcall';
function FtdiWait(Process: THandle; Milliseconds: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function FtdiExit(Process: THandle; var ExitCode: Integer): Boolean;
  external 'GetExitCodeProcess@kernel32.dll stdcall';
function FtdiClose(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function FtdiOpenRead(const Path: String; Access, Share: Cardinal;
  Security: THandle; Creation, Flags: Cardinal; Template: THandle): THandle;
  external 'CreateFileW@kernel32.dll stdcall';

function RunFtdiPowerShell(const Arguments, Directory: String; var ExitCode: Integer): Boolean;
var
  Startup: TFtdiStartupInfo;
  Process: TFtdiProcessInfo;
  SystemDirectory, WindowsDirectory, ProgramPath, Environment, CommandLine: String;
begin
  Result := False;
  WindowsDirectory := ExpandConstant('{win}');
  SystemDirectory := WindowsDirectory + '\System32';
  { CreateProcessW is called by the 32-bit Inno bootstrapper. Sysnative selects x64 PowerShell. }
  ProgramPath := ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe');
  { No user module paths, profiles, executable lookup paths, or CLR startup variables. }
  Environment := 'ComSpec=' + SystemDirectory + '\cmd.exe' + #0 +
    'PATH=' + SystemDirectory + ';' + WindowsDirectory + #0 +
    'PATHEXT=.EXE' + #0 +
    'PSModulePath=' + SystemDirectory + '\WindowsPowerShell\v1.0\Modules' + #0 +
    'SystemRoot=' + WindowsDirectory + #0 +
    'TEMP=' + Directory + #0 + 'TMP=' + Directory + #0 +
    'windir=' + WindowsDirectory + #0#0;
  CommandLine := '"' + ProgramPath + '" ' + Arguments;
  Startup.Size := SizeOf(Startup);
  { CREATE_UNICODE_ENVIRONMENT | CREATE_NO_WINDOW }
  if not FtdiCreateProcess(ProgramPath, CommandLine, 0, 0, False, $08000400,
    Environment, ExpandConstant('{sysnative}'), Startup, Process) then exit;
  FtdiClose(Process.Thread);
  try
    Result := (FtdiWait(Process.Process, $FFFFFFFF) = 0) and FtdiExit(Process.Process, ExitCode);
  finally
    FtdiClose(Process.Process);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Directory, DriverLog, ArgLine, MessageText: String;
  ResultCode, Index: Integer;
  ScriptHandle: THandle;
  Lines: TArrayOfString;
begin
  if CurStep <> ssPostInstall then exit;
  if not ShouldStageFtdi then
  begin
    Log('FTDI : preparation ignoree, consentement absent ou composant indisponible.');
    exit;
  end;
  Log('FTDI : debut de la phase.');
  WizardForm.StatusLabel.Caption := 'Vérification des fichiers du pilote USB…';
  WizardForm.StatusLabel.Update;
  try
    Directory := ExpandConstant('{tmp}\PhysalyxFTDI');
    ScriptHandle := FtdiOpenRead(Directory + '\stage_ftdi.ps1', $80000000, 1, 0, 3, $00200000, 0);
    if ScriptHandle = THandle(-1) then RaiseException('Impossible de verrouiller le script FTDI.');
    try
      Log('FTDI : debut du controle d''integrite.');
      if not VerifyFtdiPayload(Directory) then
        RaiseException('Le contrôle d''intégrité du pilote a échoué.');
      Log('FTDI : integrite verifiee. Demarrage de PowerShell.');
      WizardForm.StatusLabel.Caption := 'Windows vérifie les pilotes USB et configure le port COM si nécessaire…';
      WizardForm.StatusLabel.Update;
      DriverLog := Directory + '\stage.log';
      ArgLine := '-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "' +
        Directory + '\stage_ftdi.ps1" -LogPath "' + DriverLog + '"';
      if not RunFtdiPowerShell(ArgLine, Directory, ResultCode) then
        RaiseException('Impossible de lancer la préparation du pilote FTDI.');
      Log('FTDI : fin du processus PowerShell.');
    finally
      FtdiClose(ScriptHandle);
    end;
    if LoadStringsFromFile(DriverLog, Lines) then
      for Index := 0 to GetArrayLength(Lines) - 1 do Log('FTDI : ' + Lines[Index]);
    Log('FTDI : résultat ' + IntToStr(ResultCode));
    FtdiExitCode := ResultCode;
#ifdef FtdiStandalone
    { Replugging is advice, not a package failure. The app will refresh its ports. }
    if ResultCode = 18 then FtdiExitCode := 0;
#endif
    case ResultCode of
      0, 18:
        begin
          if ResultCode = 0 then WizardForm.StatusLabel.Caption := 'Communication USB opérationnelle.'
          else WizardForm.StatusLabel.Caption := 'Communication USB prête pour un futur branchement.';
          exit;
        end;
      16: MessageText := 'Windows n''a pas pu configurer le spectrophotomètre connecté.';
      17: MessageText := 'Les deux composants du pilote USB n''ont pas pu être confirmés dans Windows.';
      3010: MessageText := 'Windows signale qu''un redémarrage peut être nécessaire. Aucun redémarrage automatique.';
      14: MessageText := 'Préparation du pilote FTDI incomplète. Consultez le journal d''installation.';
      15: MessageText := 'Les permissions du dossier ou des fichiers FTDI ne permettent pas une préparation sûre.';
    else
      MessageText := 'Le pilote FTDI n''a pas pu être préparé. Consultez le journal d''installation.';
    end;
    if ResultCode <> 3010 then
      MessageText := MessageText + #13#10 + 'Si le diagnostic USB le propose, utilisez « Installer le pilote FTDI » dans Physalyx.';
    MsgBox(MessageText, mbInformation, MB_OK);
  except
    FtdiExitCode := 13;
    Log('FTDI : ' + GetExceptionMessage);
    MsgBox(GetExceptionMessage + #13#10 +
      'Si le diagnostic USB le propose, utilisez « Installer le pilote FTDI » dans Physalyx.', mbInformation, MB_OK);
  end;
end;
