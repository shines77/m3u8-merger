# M3U8 to MP4 Converter

[简体中文](README.md)

Convert local HLS playlists to MP4 on Windows. The app follows the playlist order, detects variants and separate audio tracks, and supports remuxing, an H.264 / AAC preset, custom transcoding, and numbered output files. Media segments and initialization segments can live in separate subdirectories.

- [v1.0.0 release files](#v100-release-files)
- [C++ edition](#c-edition) · [C++ README](cpp/README_en.md)
- [Python edition](#python-edition) · [Python README](python/README_en.md)
- [Export and format support](#export-and-format-support)
- [License and repositories](#license-and-repositories)

## v1.0.0 release files

The local release directory `dist/v1.0.0/` contains these five executables and the project license. The individual build outputs are also kept in `cpp/dist/` and `python/dist/`.

| Edition | File | FFmpeg and FFprobe |
| --- | --- | --- |
| C++ x86 portable | `M3U8Merger-Portable-x86.exe` | External |
| C++ x64 portable | `M3U8Merger-Portable-x64.exe` | External |
| C++ x64 all-users installer | `M3U8Merger-Setup-x64.exe` | Included in the installer |
| Python x64 full | `M3U8Merger.exe` | Bundled |
| Python x64 Lite | `M3U8Merger-Lite.exe` | External |

The bundled tools come from Gyan's FFmpeg 9.0.1 x64 full build. The Git tag `v1.0.0` identifies the release source. Check the project's releases page for public downloads. [GitHub Releases](https://github.com/shines77/m3u8-merger/releases) · [FFmpeg Windows build](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.1) · [Corresponding FFmpeg source](https://github.com/FFmpeg/FFmpeg/commit/bf1b838f2a)

## C++ edition

The native Windows app uses C++11, statically linked MFC, and the static MSVC runtime. The [source](cpp/src/) is in `cpp/src/`, with the icon and Windows resource script in `cpp/src/res/`. It runs FFmpeg and FFprobe as external processes.

### Running the C++ edition

- The x86 and x64 portable executables live in `cpp/dist/`. The title bar identifies the edition and architecture. On 32-bit Windows, use the x86 app and x86 tools. On 64-bit Windows, either app can launch tools of either architecture supported by the operating system. [Microsoft documentation on cross-architecture processes](https://learn.microsoft.com/en-us/windows/win32/winprog64/interprocess-communication)
- The x64 all-users installer uses the same executable as the x64 portable edition and installs the x64 FFmpeg and FFprobe alongside it. The installer requests administrator privileges through UAC, installs under 64-bit Program Files, and creates an all-users Start menu shortcut. The installed app runs with regular user privileges.

Place both tools next to the executable or configure their full paths in the app. At startup, the app checks saved paths and looks beside the executable for a valid replacement if either tool is unavailable. Applying a path by pressing Enter or selecting an executable also switches to the other tool in the same directory when available. Tool settings and the last browsed directory are stored under `%LOCALAPPDATA%\M3U8MergerCpp`.

### Building and testing C++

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

With Visual Studio 2015, use a CMake version that supports the `Visual Studio 14 2015` generator and configure fresh build directories. The tests use `samples/video-01` for AAC remuxing and numbered output, and `samples/video-02` for the 1080p H.264 / AAC preset and custom MPEG-4 / MP3 encoding. They write to temporary directories and decode the exported files end to end. [Visual Studio 2015 generator documentation](https://cmake.org/cmake/help/v3.31/generator/Visual%20Studio%2014%202015.html)

### Building the all-users installer

The [installer scripts](cpp/install/) use Inno Setup 7 or a compatible later version to produce a native x64 installer. v1.0.0 was built with Inno Setup 7.1.1. [Inno Setup](https://jrsoftware.org/inno-setup)

Provide an x64 static build of `ffmpeg.exe` and `ffprobe.exe`, its license, and links to the corresponding source and build information. The script checks that the app and both tools are x64 PE executables.

```powershell
$release = @{
    FfmpegBin = 'Path to the x64 FFmpeg bin directory'
    FfmpegLicense = 'Path to the license included with the FFmpeg build'
    FfmpegSource = 'Links to the corresponding source and build information'
    Iscc = 'Path to the Inno Setup ISCC.exe'
}
.\cpp\install\release.ps1 @release -Version '1.0.0'
```

## Python edition

The Python edition uses Tkinter. The [source](python/src/) is in `python/src/` and the icon is in `python/src/res/`.

### Running the Windows executables

- `python/dist/M3U8Merger.exe` bundles Python, Tkinter, FFmpeg, and FFprobe. It runs without a separate Python installation or changes to `PATH`.
- `python/dist/M3U8Merger-Lite.exe` bundles the Python runtime and uses external FFmpeg and FFprobe. At startup, it validates saved paths and checks beside the executable for missing tools before offering to search common locations such as `PATH`, WinGet, Scoop, and Chocolatey. Enter the full path and press Enter, or choose an executable through the file picker. If a usable companion tool exists in the same directory, the app switches both paths. Tools in different directories are also supported.

On the first browse, both packaged editions open the executable directory.

### Running from source

Install Python with Tkinter and double-click `python/m3u8-merger.bat` or `python/m3u8-merger-lite.bat`. On the first run, the batch file creates `python/.venv` and installs the drag-and-drop dependency. [Python for Windows](https://www.python.org/downloads/windows/)

Add the FFmpeg and FFprobe directory to `PATH` or place both executables in `python/src/`. The app also accepts tools placed in `python/`. Software H.264 transcoding requires an FFmpeg build with `libx264`. You can also run the app directly from the repository root. [FFmpeg downloads](https://ffmpeg.org/download.html)

```powershell
python -m pip install -r python/requirements.txt
python python/src/app.pyw
python python/src/app.pyw --light
```

### Packaging and testing Python

Use 64-bit Python with Tkinter on Windows x64. v1.0.0 was built with Python 3.14.3 and PyInstaller 6.22.3. Run these commands from the repository root.

```powershell
python -m pip install -r python/requirements-build.txt
python python/src/build_windows.py
python python/src/build_windows.py --light
```

For the full edition, use FFmpeg and FFprobe from the same static build. The packaging script checks the source directory, `python/`, and `PATH`. Use `--ffmpeg-dir` to point directly to the `bin` directory containing both tools. The Lite build takes only Python and the packaging dependencies. Both executables are written to `python/dist/`.

With working FFmpeg and FFprobe on `PATH`, run the Python regression suite from the repository root.

```powershell
python -m unittest discover -s python/src -p test_merger.py
```

## Export and format support

### Using the app

1. Drop a local `.m3u8` or `.m3u` file onto the app, or open it with Browse (`浏览…`). The app analyzes it automatically. You can also paste the full path and click Analyze Playlist (`分析列表`). Browsing starts in the app directory and remembers the last directory you selected.
2. Choose a program under Quality and Tracks (`画质与轨道`). By default, the app prefers the highest resolution, with bitrate as the tiebreaker.
3. Remux (`原样封装（推荐）`) is the default and copies the original tracks. A mode you select manually stays in effect for the current playlist. The H.264 / AAC preset keeps the original frame rate or sample rate for tracks it re-encodes, targets the source average bitrate, and encodes audio in stereo. A program that already contains H.264 video and AAC audio can be remuxed directly.
4. In Settings (`设置`), choose the video codec, resolution, frame rate, and bitrate, plus the audio codec, channel layout, sample rate, and bitrate. OK applies the settings for this session. Close discards the edits. Custom resolutions require positive even dimensions. The app scales proportionally and pads the remaining area with black.
5. Confirm the output path and click Export MP4 (`导出 MP4`). A selected video codec can produce a name such as `index-h264.mp4`. Remuxed and audio-only outputs default to `index.mp4`. If the name is taken, the default is to save a numbered copy such as `index-001.mp4`. You can also overwrite the file or cancel. Cancellation or failure preserves the existing file.
6. After exporting, click Play MP4 (`播放 MP4`) to use the Windows default player, or Open Folder (`打开文件夹`) to view the output directory in Explorer.

Tool search prioritizes working FFmpeg and FFprobe executables in the same directory. It can use tools from separate directories if no pair is available. When multiple sets are found, the selection window shows their versions, full paths, and hardware encoding support. A single result needs no selection. If existing paths would change, one confirmation applies both paths together. Canceling preserves the existing paths. After you apply a search result, the two versions appear on separate lines.

While a search, analysis, or export is running, the Close button is disabled. Closing from the title bar asks for confirmation and defaults to keeping the task running. Status text wraps. The C++ status box shows six lines and supports scrolling. Errors appear in red and export messages in blue.

For each program, analysis shows its segment count, duration, media segment size, and stream details. Byte ranges count by their actual length. The size excludes playlists, keys, and separate initialization segments. File sizes use powers of 1024. Durations below one minute are shown in seconds, and longer durations use `MM:SS` or `HH:MM:SS`. After exporting, the app reports the actual MP4 duration, size, stream details, and elapsed export time.

Analysis adds the playlist's `EXTINF` durations and reads file metadata to calculate its size. It first probes the first three media segments for stream details and reads the complete playlist when necessary. FFprobe scans all segments for average bitrate when the program is at most 60 seconds long. Longer recordings use three to twelve samples, calculated by rounding the duration up to two-minute blocks and applying those limits. The first and last samples come from the first and last minutes. The middle region is split evenly. Each sample randomly covers about 15 to 20 seconds, aligned to segment boundaries. The app averages the measured bitrates. Normal export can reuse a complete measurement or measure the full track when needed.

Fast Export MP4 (`快速导出 MP4`) uses the same three export modes. For simple local MPEG-TS playlists, it builds an `exprt_ts_list.txt` file with segment order and `EXTINF` durations in a temporary directory dedicated to the export, then opens it with FFmpeg's `-f concat`. Master playlists, separate audio tracks, encryption, initialization segments, byte ranges, and discontinuities use the HLS path. A failed concat export also retries with HLS. The app cleans up the temporary list when the job ends.

Fast export decides separately whether to encode video and audio. The fast H.264 / AAC preset copies any existing H.264 and AAC tracks. For tracks that need encoding, the original-bitrate option uses the measured or reported source rate when available, then falls back to the encoder default. With the automatic preset, fast export uses `veryfast` or the encoder's nearest speed option. Normal export uses its standard preset. A manual preset applies to both buttons for encoders that support it. Bitrates are targets and the measured result varies by encoder and source.

At startup and when you apply a tool search result, the app tries a one-frame encode with NVIDIA NVENC, Intel QSV, and AMD AMF. A successful test enables and checks hardware encoding automatically, including when the same tool set is selected again. You can turn it off. If no hardware encoder passes the test, the option is disabled and transcoding uses software. Both export buttons support hardware encoding. If FFmpeg reports that an NVENC driver is too old, the status includes the minimum driver version.

### Supported formats and samples

- Local media and master playlists can include separate audio tracks, MPEG-TS, fragmented MP4/CMAF, initialization segments, byte ranges, discontinuities, and audio-only media. The app probes the actual container, so file extensions can differ from the container format.
- AES-128 works with local keys. Local SAMPLE-AES, codecs, and WebVTT support depend on the FFmpeg build. Supported WebVTT subtitles are exported as MP4 text tracks.
- An unfinished local playlist is exported as a snapshot. Low-latency HLS uses the complete segments already available. Remote resources, DRM, gaps, and delta-only playlists require complete offline media first.
- `samples/video-01/index.m3u8` exports an AAC audio MP4 about 68.5 seconds long. `samples/video-02/index.m3u8` references only `video/1080p/0.ts` as a media segment and exports a 1080p AV1 / AAC MP4 about 4 seconds long.
- Both Python executables, both C++ portable builds, and the app extracted from the C++ installer passed startup, export, and full decoding checks with both samples. The extracted app matches the x64 portable executable and automatically detects the bundled tools. Installer verification used extraction in a temporary directory without performing a system installation.

The HLS specification and FFmpeg's demuxer documentation describe these playlist features. [RFC 8216](https://datatracker.ietf.org/doc/html/rfc8216) · [FFmpeg HLS demuxer documentation](https://ffmpeg.org/ffmpeg-formats.html#hls-1)

## License and repositories

This project uses the [MIT License](LICENSE). Third-party components retain their own licenses. Packages that include FFmpeg provide its license and links to the corresponding source.

- [GitHub repository](https://github.com/shines77/m3u8-merger)
- [Gitee repository](https://gitee.com/shines77/m3u8-merger)

## Acknowledgments

Thank you to the FFmpeg community for the media probing, muxing, and transcoding tools, and to Gyan Doshi for the Windows builds. Thanks to the Python, Tcl/Tk, and TkinterDnD2 maintainers for the desktop interface and drag-and-drop support, and to the PyInstaller, CMake, and Inno Setup maintainers for the build and packaging tools. Thanks also to the users and contributors who tested builds, reported issues, and suggested improvements. [FFmpeg](https://ffmpeg.org/about.html) · [Gyan's Windows builds](https://www.gyan.dev/ffmpeg/builds/) · [Python Tkinter documentation](https://docs.python.org/3/library/tkinter.html) · [Tcl/Tk](https://www.tcl-lang.org/) · [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) · [PyInstaller](https://pyinstaller.org/en/stable/) · [CMake](https://cmake.org/) · [Inno Setup](https://jrsoftware.org/inno-setup)
