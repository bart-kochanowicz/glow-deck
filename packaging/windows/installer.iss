; Instalator Inno Setup 6.7, uruchamiany po zbudowaniu dist\GlowDeck:
;   ISCC packaging\windows\installer.iss
; Program trafia do Program Files, bo jego pomocnik RAM ma uprawnienia administratora
; i zwykły program nie może podmienić jego plików.
#define Root "..\.."
#define App Root + "\dist\GlowDeck"
#define Version ExecAndGetFirstLine(SourcePath + App + "\glow-deck-cli.exe", "--version")
#if Version == ""
  #error Najpierw zbuduj aplikację przez pyinstaller
#endif
#define RamText "Steruj podświetleniem RAM-u LD5BU016G-6000LA (instaluje sterownik PawnIO)"
#define UninstallKey "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"

[Setup]
AppId={{5B0B7C7E-3C6F-4B53-9A57-7E1C6D2F0A41}
AppName=Glow Deck
AppVersion={#Version}
AppPublisher=Bart Kochanowicz
AppPublisherURL=https://github.com/bart-kochanowicz/glow-deck
DefaultDirName={autopf}\Glow Deck
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=admin
; Autostart dotyczy osoby, która uruchomiła instalator. Ustawia go sam program.
UsedUserAreasWarning=no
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
Name: "ram"; Description: "{#RamText}"; Flags: unchecked; Check: not ControlsRam
Name: "keepram"; Description: "{#RamText}"; Check: ControlsRam

[InstallDelete]
; Biblioteki z poprzedniej wersji.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#App}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Root}\build\pawnio\PawnIO_setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Tasks: ram keepram; Check: not HasPawnIO

[Icons]
Name: "{autoprograms}\Glow Deck"; Filename: "{app}\GlowDeck.exe"; AppUserModelID: "pl.glowdeck.Panel"

[Registry]
Root: HKCU; Subkey: "{#RunKey}"; ValueType: none; ValueName: "Glow Deck"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\glow-deck-cli.exe"; Parameters: "autostart"; Flags: runhidden runasoriginaluser; Tasks: autostart keepautostart
Filename: "{app}\glow-deck-cli.exe"; Parameters: "autostart --disable"; Flags: runhidden runasoriginaluser; Tasks: not (autostart or keepautostart)
Filename: "{tmp}\PawnIO_setup.exe"; Parameters: "-install -silent"; StatusMsg: "Instalowanie sterownika PawnIO..."; Flags: skipifdoesntexist; Tasks: ram keepram; Check: not HasPawnIO
Filename: "{app}\glow-deck-cli.exe"; Parameters: "ram --enable"; Flags: runhidden; Tasks: ram keepram
Filename: "{app}\glow-deck-cli.exe"; Parameters: "ram --disable"; Flags: runhidden; Tasks: not (ram or keepram)
Filename: "{app}\GlowDeck.exe"; Description: "{cm:LaunchProgram,Glow Deck}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; PawnIO zostaje, bo korzystają z niego też inne programy. Ma własny wpis w Ustawieniach.
Filename: "{app}\glow-deck-cli.exe"; Parameters: "ram --disable"; Flags: runhidden; RunOnceId: "ram"

[UninstallDelete]
; Profile w AppData\Roaming\glow-deck zostają.
Type: files; Name: "{localappdata}\glow-deck\log.txt"
Type: dirifempty; Name: "{localappdata}\glow-deck"

[Code]
function StartsWithWindows: Boolean;
begin
  Result := RegValueExists(HKCU, '{#RunKey}', 'Glow Deck');
end;

function ControlsRam: Boolean;
var
  Value: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM, 'SOFTWARE\Glow Deck', 'RamLighting', Value) and (Value <> 0);
end;

function HasPawnIO: Boolean;
begin
  Result := RegKeyExists(HKLM64, '{#UninstallKey}\PawnIO') or RegKeyExists(HKLM32, '{#UninstallKey}\PawnIO');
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
