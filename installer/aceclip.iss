; Instalador do AceClip. Gerado por scripts\build_installer.py, que passa a versao.
; So ASCII: os textos em portugues vem do arquivo de idioma do Inno Setup.
#ifndef MyAppVersion
  #error Use scripts\build_installer.py (define MyAppVersion a partir de app.__version__)
#endif
#define MyAppName "AceClip"
#define MyAppExeName "AceClip.exe"
#define MyProgId "AceClip.Project"

[Setup]
; O AppId NUNCA muda: e por ele que o Windows atualiza e desinstala o AceClip.
AppId={{6CDE03B5-56C5-4B0F-A6C7-6D2AE4A80B62}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppName}
VersionInfoVersion={#MyAppVersion}
DefaultDirName={autopf}\AceClip
DisableProgramGroupPage=yes
; Por padrao instala so para o usuario, sem pedir administrador; a janela deixa escolher.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; Mesmo nome de app/core/running.py: com o AceClip aberto, pede para fechar antes.
AppMutex=AceClipEmExecucao
CloseApplications=no
ChangesAssociations=yes
SetupIconFile=..\resources\icons\aceclip.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
OutputDir=..\dist\installer
OutputBaseFilename=AceClip_Setup
WizardStyle=modern
; ffmpeg.exe e ffprobe.exe sao quase iguais (220 MB cada): um dicionario maior que um deles
; guarda o segundo quase de graca.
Compression=lzma2/max
SolidCompression=yes
LZMADictionarySize=262144
LZMAUseSeparateProcess=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "assoc"; Description: "{cm:AssocFileExtension,{#MyAppName},.aceclip}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; Atualizacao: tira os arquivos do programa anterior que a versao nova nao tem.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\licenses"

[Files]
Source: "..\dist\AceClip\ffmpeg\*"; DestDir: "{app}\ffmpeg"; Flags: ignoreversion
Source: "..\dist\AceClip\*"; DestDir: "{app}"; Excludes: "\ffmpeg\*"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.aceclip"; ValueType: string; ValueData: "{#MyProgId}"; Flags: uninsdeletevalue uninsdeletekeyifempty; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#MyProgId}"; ValueType: string; ValueData: "AceClip"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\DefaultIcon"; ValueType: string; ValueData: "{app}\{#MyAppExeName},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\shell\open\command"; ValueType: string; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: assoc

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

; Desinstalar nao toca nos dados do usuario (%LOCALAPPDATA%\AceClip e %APPDATA%\AceClip):
; configuracoes, copias de recuperacao, biblioteca e modelos ficam.
