; Inno Setup script for Stämma. Built by .github/workflows/build.yml
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6F3C2B7A-5D1E-4C8B-9A4F-2E7D1B3C5A90}
AppName=Stämma
AppVersion={#AppVersion}
AppVerName=Stämma {#AppVersion}
AppPublisher=Jon Solberg
AppPublisherURL=https://github.com/jonsolberg/stamma
AppSupportURL=https://github.com/jonsolberg/stamma/issues
DefaultDirName={localappdata}\Programs\Stamma
DefaultGroupName=Stämma
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Stamma-Setup-{#AppVersion}
SetupIconFile=..\assets\stamma.ico
UninstallDisplayIcon={app}\Stamma.exe
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\Stamma\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Stämma"; Filename: "{app}\Stamma.exe"
Name: "{autodesktop}\Stämma"; Filename: "{app}\Stamma.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Stamma.exe"; Description: "{cm:LaunchProgram,Stämma}"; Flags: nowait postinstall skipifsilent
