#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{CB9C44FA-9E70-44B1-B256-3293F8673454}
AppName=M3U8 Merger
AppVersion={#AppVersion}
DefaultDirName={autopf}\M3U8 Merger
DefaultGroupName=M3U8 Merger
PrivilegesRequired=admin
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir={#Distribution}
OutputBaseFilename=M3U8Merger-Setup-x64
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\M3U8Merger.exe

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#AppExe}"; DestDir: "{app}"; DestName: "M3U8Merger.exe"; Flags: ignoreversion
Source: "{#FFmpegBin}\ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#FFmpegBin}\ffprobe.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppLicense}"; DestDir: "{app}\licenses"; DestName: "M3U8Merger-LICENSE.txt"; Flags: ignoreversion
Source: "{#FFmpegLicense}"; DestDir: "{app}\licenses"; DestName: "FFmpeg-LICENSE.txt"; Flags: ignoreversion
Source: "{#FFmpegNotice}"; DestDir: "{app}\licenses"; DestName: "FFmpeg-source.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\M3U8 Merger"; Filename: "{app}\M3U8Merger.exe"
