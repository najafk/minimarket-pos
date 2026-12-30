; Script Inno Setup 6 untuk membuat installer Windows "KasirMinimarket-Setup.exe"
; Dilengkapi Logo KasirKita, Metadata Versi Windows, & Instalasi Aman Tanpa Hak Administrator

#define MyAppName "KasirKita - Kasir Minimarket"
#define MyAppShortName "Kasir Minimarket"
#define MyAppVersion "1.6.1"
#define MyAppPublisher "KasirKita POS"
#define MyAppExeName "KasirMinimarket.exe"

[Setup]
AppId={{8F54A3E1-9C24-4B8E-9A1B-63E4F120C901}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion=1.6.1.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Installer {#MyAppName} (Offline POS & Inventaris)
VersionInfoProductName=KasirKita Point of Sale
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCopyright=Copyright (c) 2026 KasirKita POS

; Logo Installer, Wizard Banner, & Ikon Control Panel
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
WizardImageFile=..\assets\wizard_banner.bmp
WizardSmallImageFile=..\assets\wizard_small.bmp

; Dipasang di folder AppData lokal pengguna agar 100% bebas masalah izin tulis
; untuk database SQLite, struk, suara QRIS, dan config.json tanpa perlu Run as Administrator.
DefaultDirName={localappdata}\KasirMinimarket
DefaultGroupName={#MyAppShortName}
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
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppShortName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Jalankan {#MyAppName} sekarang"; Flags: nowait postinstall skipifsilent
