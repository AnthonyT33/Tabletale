; Inno Setup 6.3 or later. Build with tools\build_installer.py, which passes
; AppVersion and PythonDir (the unpacked standalone Python) on the command line.

#ifndef AppVersion
  #error AppVersion is not defined. Build with tools\build_installer.py.
#endif
#ifndef PythonDir
  #error PythonDir is not defined. Build with tools\build_installer.py.
#endif

[Setup]
AppName=Tabletale
; Fixed forever: upgrades and the uninstaller find an existing install by this id.
AppId={{8F3C2A61-5D4E-4B7A-9C12-3E6F0A7B9D24}
AppVersion={#AppVersion}
AppPublisher=Tabletale contributors
DefaultDirName={autopf}\Tabletale
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=Tabletale-Setup-{#AppVersion}
UninstallDisplayName=Tabletale
SetupIconFile=..\app\assets\icon\tabletale.ico
UninstallDisplayIcon={app}\app\assets\icon\tabletale.ico

[Files]
Source: "{#PythonDir}\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs
Source: "..\app\*"; DestDir: "{app}\app"; Flags: recursesubdirs createallsubdirs; Excludes: "__pycache__,*.pyc"
Source: "..\core\*"; DestDir: "{app}\core"; Flags: recursesubdirs createallsubdirs; Excludes: "__pycache__,*.pyc"
Source: "..\config.toml"; DestDir: "{app}"
Source: "..\summary_prompt.md"; DestDir: "{app}"
Source: "..\pyproject.toml"; DestDir: "{app}"
Source: "..\uv.lock"; DestDir: "{app}"
Source: "..\LICENSE"; DestDir: "{app}"
Source: "..\README.md"; DestDir: "{app}"

; An upgrade replaces these folders whole so no stale module survives. The
; virtual environment and the package cache are never listed here.
[InstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\core"
Type: filesandordirs; Name: "{app}\python"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Icons]
Name: "{autoprograms}\Tabletale"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m core.bootstrap"; WorkingDir: "{app}"; IconFilename: "{app}\app\assets\icon\tabletale.ico"; AppUserModelID: "Tabletale.App"
Name: "{autodesktop}\Tabletale"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m core.bootstrap"; WorkingDir: "{app}"; IconFilename: "{app}\app\assets\icon\tabletale.ico"; AppUserModelID: "Tabletale.App"; Tasks: desktopicon; Check: not FromApp

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m core.bootstrap"; WorkingDir: "{app}"; Description: "Launch Tabletale"; Flags: postinstall nowait skipifsilent
Filename: "{app}\python\pythonw.exe"; Parameters: "-m core.bootstrap"; WorkingDir: "{app}"; Flags: nowait skipifnotsilent; Check: FromApp

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; The local AI is a download, not the user's work, so a silent uninstall removes it too.
Type: filesandordirs; Name: "{localappdata}\Tabletale\local-ai"
Type: dirifempty; Name: "{localappdata}\Tabletale"

[Code]
{ True when the app started this install to update itself (it passes /FROMAPP=1). }
function FromApp: Boolean;
begin
  Result := ExpandConstant('{param:FROMAPP|0}') = '1';
end;

{ The running app holds this mutex. An update started from the app launches Setup before the app has
  finished closing, so that install waits here for up to 30 seconds. A hand-started install checks once so
  it does not look dead. AppMutex is not used: it checks only once. }
function InitializeSetup: Boolean;
var
  Waits: Integer;
begin
  Waits := 0;
  if FromApp then
    while CheckForMutexes('TabletaleAppRunning') and (Waits < 60) do
    begin
      Sleep(500);
      Waits := Waits + 1;
    end;
  Result := not CheckForMutexes('TabletaleAppRunning');
  if not Result then
    MsgBox('Tabletale is still open, so the update can''t be installed. ' +
      'Close every Tabletale window, then run the update again.', mbError, MB_OK);
end;

{ A folder is only deleted when it has a drive and its last component is Tabletale. }
function IsTabletaleFolder(const Path: String): Boolean;
var
  Drive: String;
begin
  Drive := ExtractFileDrive(Path);
  Result := (Drive <> '') and (Copy(Path, Length(Drive) + 1, 1) = '\') and
    (CompareText(ExtractFileName(RemoveBackslash(Path)), 'Tabletale') = 0);
end;

procedure DeleteTabletaleFolder(const Path: String);
begin
  if IsTabletaleFolder(Path) and DirExists(Path) then
    DelTree(Path, True, True, True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataFolder, SettingsFolder: String;
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;
  DataFolder := ExpandConstant('{%USERPROFILE}\Documents\Tabletale');
  SettingsFolder := ExpandConstant('{%APPDATA|{%USERPROFILE}\AppData\Roaming}\Tabletale');
  { A silent uninstall always keeps the data. }
  if UninstallSilent then
    Exit;
  if SuppressibleMsgBox(
      'Also delete your campaigns, recordings and settings?' + #13#10 + #13#10 +
      DataFolder + #13#10 + SettingsFolder + #13#10 + #13#10 +
      'A data folder you chose somewhere else is not deleted. ' +
      'Choose No to keep everything.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
  begin
    DeleteTabletaleFolder(DataFolder);
    DeleteTabletaleFolder(SettingsFolder);
  end;
end;
