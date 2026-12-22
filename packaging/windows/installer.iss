; Instalator Inno Setup 6.7, uruchamiany po zbudowaniu dist\GlowDeck:
;   ISCC packaging\windows\installer.iss
; Instaluje dla bieżącego użytkownika, bez uprawnień administratora i sterowników.
#define Root "..\.."
#define App Root + "\dist\GlowDeck"
#define Version ExecAndGetFirstLine(SourcePath + App + "\glow-deck-cli.exe", "--version")
#if Version == ""
  #error Najpierw zbuduj aplikację przez pyinstaller
#endif
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"

[Setup]
AppId={{5B0B7C7E-3C6F-4B53-9A57-7E1C6D2F0A41}
AppName=Glow Deck
AppVersion={#Version}
AppPublisher=Bart Kochanowicz
AppPublisherURL=https://github.com/bart-kochanowicz/glow-deck
DefaultDirName={autopf}\Glow Deck
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Zadania ustalają funkcje Check, a program zamyka funkcja Stopped.
UsePreviousTasks=no
CloseApplications=no
WizardStyle=modern
SetupIconFile={#Root}\build\glow-deck\glow-deck.ico
UninstallDisplayIcon={app}\GlowDeck.exe
OutputDir={#Root}\dist
OutputBaseFilename=GlowDeck-Setup
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
; Dwie wersje tego samego pola pokazują obecny stan autostartu przy aktualizacji.
Name: "autostart"; Description: "Uruchamiaj Glow Deck po zalogowaniu"; Flags: unchecked; Check: not StartsWithWindows
Name: "keepautostart"; Description: "Uruchamiaj Glow Deck po zalogowaniu"; Check: StartsWithWindows

[InstallDelete]
; Biblioteki z poprzedniej wersji.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#App}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Glow Deck"; Filename: "{app}\GlowDeck.exe"; AppUserModelID: "pl.glowdeck.Panel"

[Registry]
; Ta sama wartość co w glowdeck/platforms/windows/commands.py.
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "Glow Deck"; ValueData: """{app}\GlowDeck.exe"" run --autostart"; Tasks: autostart keepautostart
Root: HKCU; Subkey: "{#RunKey}"; ValueType: none; ValueName: "Glow Deck"; Flags: deletevalue; Tasks: not (autostart or keepautostart)
Root: HKCU; Subkey: "{#RunKey}"; ValueType: none; ValueName: "Glow Deck"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\GlowDeck.exe"; Description: "{cm:LaunchProgram,Glow Deck}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Profile w AppData\Roaming\glow-deck zostają.
Type: files; Name: "{localappdata}\glow-deck\log.txt"
Type: dirifempty; Name: "{localappdata}\glow-deck"

[Code]
function StartsWithWindows: Boolean;
begin
  Result := RegValueExists(HKCU, '{#RunKey}', 'Glow Deck');
end;

// Zamknięcie okna tylko chowa program w zasobniku, dlatego prosimy go o zakończenie.
function Stopped: Boolean;
var
  Code: Integer;
  Tool: String;
begin
  Tool := ExpandConstant('{app}\glow-deck-cli.exe');
  Result := not FileExists(Tool)
    or (Exec(Tool, 'quit', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  if not Stopped then
    Result := 'Glow Deck nadal działa. Zamknij go w zasobniku i spróbuj ponownie.';
end;

function InitializeUninstall: Boolean;
begin
  Result := Stopped;
  if not Result then
    SuppressibleMsgBox('Glow Deck nadal działa. Zamknij go w zasobniku i spróbuj ponownie.',
      mbError, MB_OK, IDOK);
end;
