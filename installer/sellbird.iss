; Inno Setup script for Sellbird (Windows Antigravity Edition)
#define MyAppName "Lodége Prospection"
#define MyAppVersion "0.5.38"
#define MyAppPublisher "Lodége"
#define MyAppURL "https://github.com/khalid84200/lodege-prospection"
#define MyAppExeName "Lodége Prospection.exe"
#define PreviousExe "Sellbird.exe"

[Setup]
AppId={{8F3D9E2A-6C4B-4D1E-9B8A-2E7F4A1C5D3E}
SetupMutex=SellbirdWindowsSetup,Global\SellbirdWindowsSetup
AppName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
AppVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=output
OutputBaseFilename=Lodege-Prospection-Setup-{#MyAppVersion}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Remove stale PyInstaller runtime files from previous versions so old directories
; (e.g. websockets/) cannot shadow modules inside the new PYZ bundle during upgrade.
; User data lives in %APPDATA%\sellbird (or SELLBIRD_HOME), never in {app}\_internal.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Sellbird\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Existing pinned links, logon items and MCP clients can still point to the old path.
; Use the very same new binary only on an upgrade, never install two shortcuts.
Source: "..\dist\Sellbird\{#MyAppExeName}"; DestDir: "{app}"; DestName: "{#PreviousExe}"; Flags: ignoreversion; Check: FileExists(ExpandConstant('{app}\{#PreviousExe}'))

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
; Inno skips postinstall entries if this installation requires a Windows restart.
Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Check: IsSellbirdUpdate; Flags: nowait postinstall skipifnotsilent runasoriginaluser

[CustomMessages]
french.ImportRule=Conditions du service Lodége Prospection — Partage des contacts%n%nTout import de fichier dans Lodége Prospection, avec ou sans compte connecté, ajoute automatiquement les fiches professionnelles admissibles à la base commune Lodége (immédiatement ou dès que la connexion Internet est disponible), sans demande supplémentaire. Les autres utilisateurs et les visiteurs (dans la limite de 20 fiches) peuvent rechercher ces informations professionnelles : nom, poste, entreprise, lieu de travail, e-mail professionnel et profil LinkedIn.%n%nLes fichiers originaux, les notes personnelles, les numéros de téléphone, les historiques, les listes et les oppositions restent strictement privés sur ce PC. Importez uniquement des données que vous pouvez partager et respectez les oppositions des personnes concernées. Aucun partage rétroactif des anciens imports privés.%n%nCette règle concerne le service en ligne pour ce profil Windows et conditionne l’utilisation du logiciel. La licence open source du logiciel ci-dessous reste inchangée.%n%n
english.ImportRule=Lodége Prospection service terms — Contact sharing%n%nEvery file import in Lodége Prospection, with or without an account, automatically synchronizes eligible business contacts to the shared Lodége database (immediately or automatically once online), without any extra prompt. Other users and visitors (up to 20 records) can search these professional details: name, role, company, work location, professional email and LinkedIn profile.%n%nOriginal files, personal notes, phone numbers, history, lists and opt-outs always stay private on this PC. Only import information you can share and respect objections. Prior private imports are not shared retroactively.%n%nThis rule covers the online service for this Windows profile and is a condition for using the software. The open source software license below remains unchanged.%n%n
english.ForceCloseSellbird=Lodége Prospection is still running from the installation folder. Save any work you can. Do you want to force it to close so the update can continue?
french.ForceCloseSellbird=Lodége Prospection fonctionne toujours depuis le dossier d’installation. Enregistrez votre travail si possible. Voulez-vous forcer sa fermeture pour poursuivre la mise à jour ?
english.SellbirdStillRunning=The installed copy of Lodége Prospection is still running. Close it, then run the installer again.
french.SellbirdStillRunning=La copie installée de Lodége Prospection est toujours en cours d’exécution. Fermez-la, puis relancez l’installateur.

[Code]
const
  ProcessTerminate = $0001;
  ProcessQueryLimitedInformation = $1000;
  ProcessSynchronize = $00100000;
  WaitObject0 = 0;
  WaitTimeout = 258;
  WindowClose = $0010;
  StringEqual = 2;

type
  TSellbirdProcess = record
    Id: DWORD;
    Handle: THandle;
    CanTerminate: Boolean;
  end;
  TSellbirdProcesses = array of TSellbirdProcess;

var
  TermsDisplayed: Boolean;

function ImportTermsPath: String;
begin
  Result := ExpandConstant('{userappdata}\sellbird\data\import-terms.txt');
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpLicense) and not WizardSilent and not TermsDisplayed then
  begin
    WizardForm.LicenseMemo.Lines.Insert(0, CustomMessage('ImportRule'));
    WizardForm.LicenseMemo.SelStart := 0;
    TermsDisplayed := True;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and not WizardSilent and TermsDisplayed and
     WizardForm.LicenseAcceptedRadio.Checked then
    if ForceDirectories(ExtractFileDir(ImportTermsPath)) then
      SaveStringToFile(ImportTermsPath, 'lodege-import-v3', False);
end;

function OpenProcess(Access: DWORD; InheritHandle: Boolean; ProcessId: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function GetCurrentProcessId: DWORD;
  external 'GetCurrentProcessId@kernel32.dll stdcall';
function ProcessIdToSessionId(ProcessId: DWORD; var SessionId: DWORD): Boolean;
  external 'ProcessIdToSessionId@kernel32.dll stdcall';
function QueryFullProcessImageName(Handle: THandle; Flags: DWORD; Buffer: String;
  var BufferLength: DWORD): Boolean;
  external 'QueryFullProcessImageNameW@kernel32.dll stdcall';
function CompareStringOrdinal(First: String; FirstLength: Integer; Second: String;
  SecondLength: Integer; IgnoreCase: Boolean): Integer;
  external 'CompareStringOrdinal@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function TerminateProcess(Handle: THandle; ExitCode: DWORD): Boolean;
  external 'TerminateProcess@kernel32.dll stdcall';
function EnumWindows(Callback, Data: LongWord): Boolean;
  external 'EnumWindows@user32.dll stdcall';
function GetWindowThreadProcessId(Window: HWND; var ProcessId: DWORD): DWORD;
  external 'GetWindowThreadProcessId@user32.dll stdcall';

function HasSetupSwitch(const Switch: String): Boolean;
var
  I: Integer;
begin
  Result := True;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Switch) = 0 then Exit;
  Result := False;
end;

function IsSellbirdUpdate: Boolean;
begin
  Result := WizardSilent and HasSetupSwitch('/SELLBIRDUPDATE');
end;

function RequestWindowClose(Window: HWND; TargetProcessId: DWORD): Integer;
var
  ProcessId: DWORD;
begin
  if (GetWindowThreadProcessId(Window, ProcessId) <> 0) and
    (ProcessId = TargetProcessId) then
    PostMessage(Window, WindowClose, 0, 0);
  Result := 1;
end;

procedure FindInstalledSellbirdProcesses(const TargetPath, PreviousPath: String;
  var Processes: TSellbirdProcesses);
var
  Locator, Services, Candidates, Candidate: Variant;
  CandidateProcess: TSellbirdProcess;
  CurrentSession, CandidateSession, PathLength: DWORD;
  ProcessPath: String;
  I, ProcessCount: Integer;
begin
  if not ProcessIdToSessionId(GetCurrentProcessId, CurrentSession) then Exit;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Services := Locator.ConnectServer('.', 'root\cimv2');
    Candidates := Services.ExecQuery('SELECT ProcessId FROM Win32_Process WHERE Name = "{#MyAppExeName}" OR Name = "{#PreviousExe}"');
    for I := 0 to Candidates.Count - 1 do
    begin
      Candidate := Candidates.ItemIndex(I);
      CandidateProcess.Id := Candidate.Properties_.Item('ProcessId').Value;
      CandidateProcess.Handle := OpenProcess(
        ProcessQueryLimitedInformation or ProcessSynchronize or ProcessTerminate,
        False, CandidateProcess.Id);
      CandidateProcess.CanTerminate := CandidateProcess.Handle <> 0;
      if not CandidateProcess.CanTerminate then
        CandidateProcess.Handle := OpenProcess(
          ProcessQueryLimitedInformation or ProcessSynchronize, False, CandidateProcess.Id);
      if CandidateProcess.Handle = 0 then Continue;
      try
        if not ProcessIdToSessionId(CandidateProcess.Id, CandidateSession) then Continue;
        if CandidateSession <> CurrentSession then Continue;
        SetLength(ProcessPath, 32768);
        PathLength := Length(ProcessPath);
        if not QueryFullProcessImageName(CandidateProcess.Handle, 0, ProcessPath, PathLength) then Continue;
        if (CompareStringOrdinal(ProcessPath, PathLength, TargetPath, Length(TargetPath), True) <> StringEqual)
          and (CompareStringOrdinal(ProcessPath, PathLength, PreviousPath, Length(PreviousPath), True) <> StringEqual) then Continue;
        ProcessCount := GetArrayLength(Processes);
        SetArrayLength(Processes, ProcessCount + 1);
        Processes[ProcessCount] := CandidateProcess;
        CandidateProcess.Handle := 0;
      finally
        if CandidateProcess.Handle <> 0 then CloseHandle(CandidateProcess.Handle);
      end;
    end;
  except
    Log('Could not enumerate all Sellbird processes. Restart Manager will check installation files.');
  end;
end;

function AllProcessesExited(const Processes: TSellbirdProcesses; Milliseconds: DWORD): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 0 to GetArrayLength(Processes) - 1 do
    if WaitForSingleObject(Processes[I].Handle, Milliseconds) <> WaitObject0 then Exit;
  Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  TargetPath, PreviousPath: String;
  Processes: TSellbirdProcesses;
  CloseCallback: LongWord;
  CloseTimeout: DWORD;
  ForceClose: Boolean;
  I: Integer;
begin
  Result := '';
  if HasSetupSwitch('/NOCLOSEAPPLICATIONS') then Exit;
  TargetPath := ExpandConstant('{app}\{#MyAppExeName}');
  PreviousPath := ExpandConstant('{app}\{#PreviousExe}');
  if not FileExists(TargetPath) and not FileExists(PreviousPath) then Exit;

  FindInstalledSellbirdProcesses(TargetPath, PreviousPath, Processes);
  if GetArrayLength(Processes) = 0 then Exit;
  try
    CloseCallback := CreateCallback(@RequestWindowClose);
    for I := 0 to GetArrayLength(Processes) - 1 do
      if WaitForSingleObject(Processes[I].Handle, 0) = WaitTimeout then
        EnumWindows(CloseCallback, Processes[I].Id);
    CloseTimeout := 4000;
    if IsSellbirdUpdate then CloseTimeout := 20000;
    if AllProcessesExited(Processes, CloseTimeout) then Exit;

    ForceClose := False;
    if not HasSetupSwitch('/NOFORCECLOSEAPPLICATIONS') then
    begin
      ForceClose := HasSetupSwitch('/FORCECLOSEAPPLICATIONS');
      if not ForceClose and not WizardSilent then
        ForceClose := SuppressibleMsgBox(CustomMessage('ForceCloseSellbird'),
          mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
    end;

    if ForceClose then
      for I := 0 to GetArrayLength(Processes) - 1 do
        if Processes[I].CanTerminate and
          (WaitForSingleObject(Processes[I].Handle, 0) = WaitTimeout) then
        begin
          Log('Force-closing installed Sellbird process ' + IntToStr(Processes[I].Id) + '.');
          TerminateProcess(Processes[I].Handle, 1);
        end;

    if not AllProcessesExited(Processes, 1000) then
      Result := CustomMessage('SellbirdStillRunning');
  finally
    for I := 0 to GetArrayLength(Processes) - 1 do
      CloseHandle(Processes[I].Handle);
  end;
end;
