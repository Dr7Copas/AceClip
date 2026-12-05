; Base inicial. Validar build e dependências antes de release.
#define MyAppName "AceClip"
#define MyAppVersion "0.1.0"
#define MyAppExeName "AceClip.exe"
[Setup]
AppId={{7E6F77C4-ACEC-4A11-9D01-ACECLIP000001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\AceClip
DefaultGroupName=AceClip
OutputDir=..\dist\installer
OutputBaseFilename=AceClip_Setup
ArchitecturesInstallIn64BitMode=x64
Compression=lzma
SolidCompression=yes
[Files]
Source: "..\dist\AceClip\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{group}\AceClip"; Filename: "{app}\AceClip.exe"
