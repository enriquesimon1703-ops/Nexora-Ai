#define AppName "NEXORA AI"
#define AppVersion "0.3.0"
#define AppPublisher "NEXORA AI"
#define AppExeName "NEXORA-AI.exe"

[Setup]
AppId={{A81A0A2D-7B2D-4D11-9DB2-53F3A8A01A73}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\NEXORA AI
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist-installer
OutputBaseFilename=NEXORA-AI-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExeName}
ArchitecturesInstallIn64BitMode=x64

[Files]
Source: "..\dist\NEXORA-AI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\NEXORA AI"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\NEXORA AI"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Abrir NEXORA AI"; Flags: nowait postinstall skipifsilent
