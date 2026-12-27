; Script Inno Setup 6 untuk membuat installer Windows "KasirMinimarket-Setup.exe"
; Orang awam cukup klik ganda Setup.exe -> Next -> Install -> Finish (TANPA perlu Python!)

#define MyAppName "Kasir Minimarket"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Minimarket POS"
#define MyAppExeName "KasirMinimarket.exe"

[Setup]
AppId={{8F54A3E1-9C24-4B8E-9A1B-63E4F120C901}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; Dipasang di C:\KasirMinimarket (bukan Program Files) agar folder data\supermarket.db
; dapat ditulis bebas tanpa meminta izin Administrator setiap transaksi.
DefaultDirName=C:\KasirMinimarket
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=KasirMinimarket-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Buat ikon shortcut {#MyAppName} di Desktop"; GroupDescription: "Shortcut Tambahan:"; Flags: checkedonce

[Files]
Source: "..\dist\KasirMinimarket\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Jalankan {#MyAppName} sekarang"; Flags: nowait postinstall skipifsilent
