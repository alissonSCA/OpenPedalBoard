; Instalador do OpenPedalBoard para Windows (Inno Setup 6).
; Uso: iscc /DAppVersion=0.1.0 packaging\windows\openpedalboard.iss
; Entrada: dist\OpenPedalBoard (PyInstaller). Saída: dist\OpenPedalBoard-<versão>-windows-x64-setup.exe

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{C9896168-AFC1-4074-A42F-08C792B400BE}
AppName=OpenPedalBoard
AppVersion={#AppVersion}
AppVerName=OpenPedalBoard {#AppVersion}
AppPublisher=OpenPedalBoard contributors
AppPublisherURL=https://github.com/alissonSCA/OpenPedalBoard
AppSupportURL=https://github.com/alissonSCA/OpenPedalBoard/issues
DefaultDirName={autopf}\OpenPedalBoard
DefaultGroupName=OpenPedalBoard
DisableProgramGroupPage=yes
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=OpenPedalBoard-{#AppVersion}-windows-x64-setup
SetupIconFile=..\build-icons\openpedalboard.ico
UninstallDisplayIcon={app}\OpenPedalBoard.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Instala só para o usuário por padrão (sem pedir administrador); o diálogo deixa escolher.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\OpenPedalBoard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\OpenPedalBoard"; Filename: "{app}\OpenPedalBoard.exe"
Name: "{autodesktop}\OpenPedalBoard"; Filename: "{app}\OpenPedalBoard.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\OpenPedalBoard.exe"; Description: "{cm:LaunchProgram,OpenPedalBoard}"; Flags: nowait postinstall skipifsilent
