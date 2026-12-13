; Inno Setup script - build.bat runs this automatically if Inno Setup 6 is installed.
; Download Inno Setup: https://jrsoftware.org/isdl.php

[Setup]
AppName=CORE E EDITOR
AppVersion=1.0.0
AppPublisher=ILLAHTAINMENT
AppCopyright=(c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
DefaultDirName={autopf}\CORE E EDITOR
DefaultGroupName=CORE E EDITOR
OutputDir=installer_output
OutputBaseFilename=CORE-E-EDITOR-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequiredOverridesAllowed=dialog
ChangesAssociations=yes
UninstallDisplayIcon={app}\CORE E EDITOR.exe

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "assocpie"; Description: "Open .pie project files with CORE E EDITOR"; GroupDescription: "File types:"

[Files]
Source: "dist\CORE E EDITOR.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\CORE E EDITOR"; Filename: "{app}\CORE E EDITOR.exe"
Name: "{group}\Uninstall CORE E EDITOR"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CORE E EDITOR"; Filename: "{app}\CORE E EDITOR.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.pie"; ValueType: string; ValueData: "CoreEEditor.Project"; Flags: uninsdeletevalue; Tasks: assocpie
Root: HKA; Subkey: "Software\Classes\CoreEEditor.Project"; ValueType: string; ValueData: "CORE E EDITOR Project"; Flags: uninsdeletekey; Tasks: assocpie
Root: HKA; Subkey: "Software\Classes\CoreEEditor.Project\shell\open\command"; ValueType: string; ValueData: """{app}\CORE E EDITOR.exe"" ""%1"""; Tasks: assocpie

[Run]
Filename: "{app}\CORE E EDITOR.exe"; Description: "Launch CORE E EDITOR"; Flags: nowait postinstall skipifsilent
