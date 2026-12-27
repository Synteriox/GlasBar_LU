#ifndef ReleaseDir
  #error ReleaseDir must be passed by tools/build_windows.py
#endif
#ifndef ReleaseVersion
  #define ReleaseVersion "1.2.5-rc.2"
#endif
[Setup]
AppId={{D9A13859-B8E4-4C70-9547-1C6CB96FD4A6}
AppName=GlasBar LU
AppVersion={#ReleaseVersion}
VersionInfoVersion=1.2.5.2
VersionInfoDescription=GlasBar LU Setup
AppPublisher=Synteriox
AppPublisherURL=https://github.com/Synteriox/GlasBar_LU
AppSupportURL=https://github.com/Synteriox/GlasBar_LU/issues
AppUpdatesURL=https://github.com/Synteriox/GlasBar_LU/releases
LicenseFile=License_en.txt
DefaultDirName={localappdata}\Programs\GlasBar LU
DefaultGroupName=GlasBar LU
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AppMutex=Local\GlasBar_LU_Desktop_Instance_v1
CloseApplications=no
RestartApplications=no
DisableProgramGroupPage=yes
SetupIconFile=..\assets\glasbar.ico
UninstallDisplayIcon={app}\GlasBar_LU.exe
OutputDir={#ReleaseDir}
OutputBaseFilename=GlasBar_LU_Setup_x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"; LicenseFile: "License_ru.txt"
Name: "english"; MessagesFile: "compiler:Default.isl"; LicenseFile: "License_en.txt"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
Name: "autostart"; Description: "{cm:AutoStartProgram,GlasBar LU}"; Flags: unchecked
[Files]
Source: "{#ReleaseDir}\GlasBar_LU.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\DISCLAIMER.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\PRIVACY.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ReleaseDir}\THIRD_PARTY_LICENSES\*"; DestDir: "{app}\THIRD_PARTY_LICENSES"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\GlasBar LU"; Filename: "{app}\GlasBar_LU.exe"
Name: "{group}\{cm:UninstallProgram,GlasBar LU}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\GlasBar LU"; Filename: "{app}\GlasBar_LU.exe"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "GlasBar LU"; ValueData: """{app}\GlasBar_LU.exe"" --start-hidden"; Tasks: autostart
[Run]
Filename: "{app}\GlasBar_LU.exe"; Description: "{cm:LaunchProgram,GlasBar LU}"; Flags: nowait postinstall skipifsilent
[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Value, Exe, Quoted: String;
begin
  if CurUninstallStep = usUninstall then begin
    Exe := ExpandConstant('{app}\GlasBar_LU.exe');
    Quoted := '"' + Exe + '"';
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'GlasBar LU', Value) then begin
      if (CompareText(Value, Quoted) = 0) or (CompareText(Value, Exe) = 0) or
         (CompareText(Value, Quoted + ' --start-hidden') = 0) or (CompareText(Value, Exe + ' --start-hidden') = 0) or
         (CompareText(Value, Quoted + ' --portable') = 0) or (CompareText(Value, Exe + ' --portable') = 0) or
         (CompareText(Value, Quoted + ' --portable --start-hidden') = 0) or (CompareText(Value, Exe + ' --portable --start-hidden') = 0) then
        RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'GlasBar LU');
    end;
  end;
end;
