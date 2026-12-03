# C++ Edition

[简体中文](README.md) · [Project overview](../README_en.md)

The native Windows app comes in x86 and x64 builds. It uses C++11, statically linked MFC, and the static MSVC runtime. FFmpeg and FFprobe run as external processes.

The source is in `src/`, with the icon and Windows resource script in `src/res/`.

## Release editions

- The portable builds are `dist/M3U8Merger-Portable-x86.exe` and `dist/M3U8Merger-Portable-x64.exe`. The window title identifies the architecture. On 32-bit Windows, use the x86 app and x86 tools. On 64-bit Windows, either app can launch tools of either architecture supported by the operating system. Place the tools beside the app or specify their paths in the interface. [Microsoft documentation on cross-architecture processes](https://learn.microsoft.com/en-us/windows/win32/winprog64/interprocess-communication)
- The all-users installer is `dist/M3U8Merger-Setup-x64.exe`. It installs the same application executable as the x64 portable edition, with x64 FFmpeg and FFprobe alongside it. The installer requests administrator privileges through UAC, installs under 64-bit Program Files, and creates an all-users Start menu shortcut. The installed application runs with regular user privileges.

The three files are also collected under `dist/v1.0.0/` at the repository root. The v1.0.0 installer includes Gyan's FFmpeg 9.0.1 x64 full build. [Release files](../README_en.md#v100-release-files) · [FFmpeg Windows build](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.1) · [Corresponding FFmpeg source](https://github.com/FFmpeg/FFmpeg/commit/bf1b838f2a)

At startup, the app validates saved tool paths and checks for a working copy beside the executable if either tool is unavailable. After you choose a file or edit a path and press Enter, it switches the companion tool too if a working copy exists in the same directory. Tools in different directories are also supported. The app stores tool settings and the last browsed directory under `%LOCALAPPDATA%\M3U8MergerCpp`.

## Building and testing

Use CMake 3.21 or later with the appropriate Visual Studio generator and static MFC for the target architecture. v1.0.0 was built with CMake 4.2.3 and Visual Studio 2017 15.9. Run these commands from the repository root.

```powershell
cmake -S cpp -B cpp/build/x86 -G "Visual Studio 15 2017" -A Win32
cmake -S cpp -B cpp/build/x64 -G "Visual Studio 15 2017" -A x64
cmake --build cpp/build/x86 --config Release
cmake --build cpp/build/x64 --config Release

$env:M3U8_TEST_FFMPEG_DIR = 'Path to the bin directory of FFmpeg and FFprobe that run on this machine'
ctest --test-dir cpp/build/x86 -C Release --output-on-failure
ctest --test-dir cpp/build/x64 -C Release --output-on-failure

New-Item -ItemType Directory -Force cpp/dist | Out-Null
Copy-Item cpp/build/x86/Release/M3U8Merger.exe cpp/dist/M3U8Merger-Portable-x86.exe
Copy-Item cpp/build/x64/Release/M3U8Merger.exe cpp/dist/M3U8Merger-Portable-x64.exe
Copy-Item LICENSE cpp/dist/LICENSE.txt
```

With Visual Studio 2015, use a CMake version that supports the `Visual Studio 14 2015` generator and configure fresh build directories. [Visual Studio 2015 generator documentation](https://cmake.org/cmake/help/v3.31/generator/Visual%20Studio%2014%202015.html)

The tests use `samples/video-01` for AAC remuxing and numbered output, and `samples/video-02` for the 1080p H.264 / AAC preset and custom MPEG-4 / MP3 encoding. They write to temporary directories and decode the exported files end to end.

For v1.0.0, both portable executables and the app extracted from the installer passed startup, export, and full decoding checks with both `index.m3u8` samples. With the default mode, the first sample produced about 68.5 seconds of AAC audio and the second produced about 4 seconds of 1080p AV1 / AAC. The extracted application matches the x64 portable executable and automatically detects the bundled tools. The installer was verified by extraction without performing a system installation.

## Building the installer

The scripts in `cpp/install/` use Inno Setup 7 or a compatible later version to produce a native x64 installer. v1.0.0 used Inno Setup 7.1.1. [Inno Setup](https://jrsoftware.org/inno-setup)

Provide an x64 static build of `ffmpeg.exe` and `ffprobe.exe`, the accompanying license, and links to the corresponding source and build information. The script checks that the app and both tools are x64 PE executables.

```powershell
$release = @{
    FfmpegBin = 'Path to the x64 FFmpeg bin directory'
    FfmpegLicense = 'Path to the license included with the FFmpeg build'
    FfmpegSource = 'Links to the corresponding source and build information'
    Iscc = 'Path to the Inno Setup ISCC.exe'
}
.\cpp\install\release.ps1 @release -Version '1.0.0'
```

## Exporting

Browse to or drop a local `.m3u8` or `.m3u` file to analyze it. Select a program and an export mode. OK in Settings applies transcoding options for the current session. When an output name already exists, the default is to save a numbered copy. You can also overwrite the file or cancel. After exporting, use Play MP4 (`播放 MP4`) or Open Folder (`打开文件夹`) next to the output path.

Remux (`原样封装（推荐）`) is the default and copies the original tracks. A manually selected export mode stays in effect for the current playlist.

Tool search prioritizes working FFmpeg and FFprobe executables in the same directory. It uses separate directories when no working pair is available. When there are multiple results, you can choose a tool set by version, full path, and hardware support. A single result needs no selection. If existing paths would change, one confirmation applies them together. Canceling preserves both paths. After applying a search result, the two tool versions appear on separate lines.

While a search, analysis, or export is running, the Close button is disabled. Closing from the title bar asks for confirmation and defaults to keeping the task running. The status area wraps text and shows six lines, with scrolling for longer messages. Errors appear in red and export messages in blue.

Select a program to see its segment count, duration, media segment size, and stream details. Byte ranges count by their actual length. The size excludes playlists, keys, and separate initialization segments. Export shows the actual MP4 details and file size. File sizes use powers of 1024. Durations below one minute are shown in seconds, and longer durations use `MM:SS` or `HH:MM:SS`.

Analysis adds the playlist's `EXTINF` durations and reads file metadata for size. It probes the first three segments for stream details and reads the full playlist when necessary. For recordings up to 60 seconds, FFprobe scans all segments for average bitrate. Longer recordings use three to twelve samples, calculated by rounding up to two-minute blocks and applying those limits. The first and last samples come from the first and last minutes. The middle region is split evenly. Each sample randomly covers about 15 to 20 seconds and aligns to segment boundaries. The app averages the measured bitrates. Normal export can reuse a complete measurement or measure the full track when needed.

Fast Export MP4 (`快速导出 MP4`) has its own export path. For simple local MPEG-TS playlists, the app writes `exprt_ts_list.txt`, with segment order and `EXTINF` durations, to a dedicated temporary directory and opens it with FFmpeg's `-f concat`. Master playlists, separate audio, encryption, initialization segments, byte ranges, and discontinuities use the HLS path. A failed concat export also retries with HLS. The app cleans up the temporary list when the job ends.

Fast export supports remuxing, the H.264 / AAC preset, and custom transcoding. It decides separately whether to encode video and audio. The fast preset copies existing H.264 video and AAC audio tracks, and a program already in H.264 / AAC is remuxed directly. When re-encoding at the original bitrate, the app uses the measured or reported source rate when available, then falls back to the encoder default. The automatic preset uses `veryfast` or the encoder's nearest speed option for fast export. Normal export uses its standard preset. A manual preset applies to both buttons for encoders that support it.

At startup and when you apply a tool search result, the app tries a one-frame encode with NVIDIA NVENC, Intel QSV, and AMD AMF. A successful test automatically checks the hardware encoding option, including when you select the same set again. You can turn it off. If no hardware encoder passes, the option is disabled and transcoding uses software. Both export buttons support hardware encoding. If FFmpeg reports an insufficient NVENC driver version, the status shows the required minimum. The export summary reports actual MP4 duration, size, and elapsed export time.

Supported local media includes MPEG-TS, fragmented MP4, initialization segments, byte ranges, separate audio tracks, and AES-128 with a local key. Codec support depends on the external tools. For unfinished local playlists, the app exports the available complete segments. DRM, remote resources, and playlists with missing segments require complete offline media first.

## License and repositories

This project uses the [MIT License](../LICENSE). The installer places the project license, FFmpeg license, and corresponding source information in `licenses/`.

- [GitHub repository](https://github.com/shines77/m3u8-merger)
- [Gitee repository](https://gitee.com/shines77/m3u8-merger)
