; Instalador do Prisma RGB (Inno Setup 6)
; Compilar: iscc /DAppVersion=1.2.3 packaging\windows\installer.iss
; Instala por usuário (sem pedir administrador), o que também permite a
; atualização automática silenciosa pelo próprio app.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1E9C3A-58B2-4C7D-9A41-2B7D3E5C8F10}
AppName=Prisma RGB
AppVersion={#AppVersion}
AppVerName=Prisma RGB {#AppVersion}
AppPublisher=VelaSmart
AppPublisherURL=https://github.com/VelaSmart/prisma-rgb
AppUpdatesURL=https://github.com/VelaSmart/prisma-rgb/releases
DefaultDirName={localappdata}\Programs\Prisma RGB
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=PrismaRGB-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\PrismaRGB.exe
UninstallDisplayName=Prisma RGB
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "Iniciar o Prisma RGB junto com o Windows"; GroupDescription: "Inicialização:"

[InstallDelete]
; remove arquivos da versão anterior para não sobrar DLL velha
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\dist\PrismaRGB\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Prisma RGB"; Filename: "{app}\PrismaRGB.exe"
Name: "{autodesktop}\Prisma RGB"; Filename: "{app}\PrismaRGB.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PrismaRGB"; ValueData: """{app}\PrismaRGB.exe"" --minimized"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
; instalação normal: oferece abrir no final
Filename: "{app}\PrismaRGB.exe"; Description: "{cm:LaunchProgram,Prisma RGB}"; Flags: nowait postinstall skipifsilent
; atualização silenciosa (vinda do próprio app): reabre sozinho
Filename: "{app}\PrismaRGB.exe"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM PrismaRGB.exe /F"; Flags: runhidden; RunOnceId: "KillApp"
