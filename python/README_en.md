# Python Edition

[简体中文](README.md) · [Project overview](../README_en.md)

This Windows app uses Tkinter to turn a local HLS playlist into a single MP4 in playlist order. Media segments and initialization segments can live in separate subdirectories.

## Running the Windows executables

- `python/dist/M3U8Merger.exe` is the Windows x64 full edition. It bundles Python, Tkinter, FFmpeg, and FFprobe, so it runs without a separate Python installation or changes to `PATH`.
- `python/dist/M3U8Merger-Lite.exe` is the Windows x64 Lite edition. It bundles the Python runtime and uses external FFmpeg and FFprobe. With your confirmation, it searches the app directory, `PATH`, and common locations used by WinGet, Scoop, and Chocolatey. Enter either full path and press Enter, or select the executable through the file picker. If the other tool is available in the same directory, the app switches both paths. Tools in different directories are also supported.

Both executables are also collected under `dist/v1.0.0/` at the repository root. On the first browse, the app opens the executable directory. It stores settings and the last browsed directory under `%LOCALAPPDATA%\M3U8Merger`. [Release files](../README_en.md#v100-release-files)

At startup, the Lite edition checks saved paths and looks beside the app for a working replacement if either tool is unavailable. It offers to search other locations if needed. Search prioritizes a working pair in the same directory and can use separate directories if no pair is found. When multiple sets are available, the app shows versions, full paths, and hardware encoding support. A single result needs no selection. If existing paths would change, one confirmation applies both paths together. Canceling preserves both paths. After applying a search result, the two versions appear on separate lines.

## Running from source

Install Python with Tkinter and double-click `m3u8-merger.bat` or `m3u8-merger-lite.bat`. On the first run, the batch file creates a local `.venv` and installs the drag-and-drop dependency. The source is in `src/` and the icon is in `src/res/`. [Python for Windows](https://www.python.org/downloads/windows/)

Install FFmpeg and add its `bin` directory to `PATH`, or place `ffmpeg.exe` and `ffprobe.exe` in `python/src/`. The app also accepts tools placed in `python/`. Software H.264 transcoding requires an FFmpeg build with `libx264`. You can also run the app directly from the repository root. [FFmpeg downloads](https://ffmpeg.org/download.html)

```powershell
python -m pip install -r python/requirements.txt
python python/src/app.pyw
python python/src/app.pyw --light
```

## Packaging

Use 64-bit Python with Tkinter on Windows x64. The full edition also needs FFmpeg and FFprobe from the same static build. v1.0.0 was built with Python 3.14.3 and PyInstaller 6.22.3. Run these commands from the repository root.

```powershell
python -m pip install -r python/requirements-build.txt
python python/src/build_windows.py
python python/src/build_windows.py --light
```

The full build script checks the source directory, `python/`, and `PATH`. Use `--ffmpeg-dir` to point directly to the `bin` directory containing `ffmpeg.exe` and `ffprobe.exe`. The Lite build takes only Python and the packaging dependencies. Both executables are written to `python/dist/`.

The v1.0.0 full edition bundles Gyan's FFmpeg 9.0.1 x64 full build, including its license and documentation. [FFmpeg Windows build](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.1) · [Corresponding FFmpeg source](https://github.com/FFmpeg/FFmpeg/commit/bf1b838f2a)

## Exporting

1. Drop a local `.m3u8` or `.m3u` file onto the app, or open it with Browse (`浏览…`). The app analyzes it automatically. You can also paste the full path and click Analyze Playlist (`分析列表`). Browsing starts in the app directory and remembers the last directory you selected.
2. Choose a program under Quality and Tracks (`画质与轨道`). The app prefers the highest resolution, with bitrate as the tiebreaker.
3. Remux (`原样封装（推荐）`) is the default and copies the original tracks. A manually selected export mode stays in effect for the current playlist. The H.264 / AAC preset keeps the original frame rate or sample rate for tracks it re-encodes, targets the source average bitrate, and encodes audio in stereo. A program that already contains H.264 video and AAC audio can be remuxed directly.
4. In Settings (`设置`), choose the video codec, resolution, frame rate, and bitrate, plus the audio codec, channel layout, sample rate, and bitrate. OK applies the settings for this session. Close discards the edits. Custom resolutions require positive even dimensions. The app scales proportionally and pads the remaining area with black.
5. Confirm the output path and click Export MP4 (`导出 MP4`). A selected video codec can produce a name such as `index-h264.mp4`. Remuxed and audio-only outputs default to `index.mp4`. If the name is taken, the default is to save a numbered copy such as `index-001.mp4`. You can also overwrite the file or cancel. Cancellation or failure preserves the existing file.
6. After exporting, click Play MP4 (`播放 MP4`) to use the Windows default player, or Open Folder (`打开文件夹`) to view the output directory in Explorer.

While a search, analysis, or export is running, the Close button is disabled. Closing from the title bar asks for confirmation and defaults to keeping the task running. Status text wraps, with errors in red and export messages in blue.

Select a program to see its segment count, duration, media segment size, and stream details. Byte ranges count by their actual length. The size excludes playlists, keys, and separate initialization segments. Export shows the actual MP4 details and file size. File sizes use powers of 1024. Durations below one minute are shown in seconds, and longer durations use `MM:SS` or `HH:MM:SS`.

Bitrates are targets. The measured average varies by encoder and source, and available encoders and parameter combinations depend on the FFmpeg build.

Analysis adds the playlist's `EXTINF` durations and reads file metadata for size. It probes the first three segments for stream details and reads the full playlist when necessary. For recordings up to 60 seconds, FFprobe scans all segments for average bitrate. Longer recordings use three to twelve samples, calculated by rounding up to two-minute blocks and applying those limits. The first and last samples come from the first and last minutes. The middle region is split evenly. Each sample randomly covers about 15 to 20 seconds and aligns to segment boundaries. The app averages the measured bitrates. Normal export can reuse a complete measurement or measure the full track when needed.

Fast Export MP4 (`快速导出 MP4`) has its own export path. For simple local MPEG-TS playlists, the app writes `exprt_ts_list.txt`, with segment order and `EXTINF` durations, to a dedicated temporary directory and opens it with FFmpeg's `-f concat`. Master playlists, separate audio, encryption, initialization segments, byte ranges, and discontinuities use the HLS path. A failed concat export also retries with HLS. The app cleans up the temporary list when the job ends.

Fast export supports remuxing, the H.264 / AAC preset, and custom transcoding. It decides separately whether to encode video and audio. The fast preset copies existing H.264 video and AAC audio tracks, and a program already in H.264 / AAC is remuxed directly. When re-encoding at the original bitrate, the app uses the measured or reported source rate when available, then falls back to the encoder default. The automatic preset uses `veryfast` or the encoder's nearest speed option for fast export. Normal export uses its standard preset. A manual preset applies to both buttons for encoders that support it.

At startup and when the Lite edition applies a tool search result, the app tries a one-frame encode with NVIDIA NVENC, Intel QSV, and AMD AMF. A successful test automatically checks the hardware encoding option, including when you select the same set again. You can turn it off. If no hardware encoder passes, the option is disabled and transcoding uses software. Both export buttons support hardware encoding. If FFmpeg reports an insufficient NVENC driver version, the status shows the required minimum. The export summary reports actual MP4 duration, size, and elapsed export time.

## Formats and validation

- Local media and master playlists can include separate audio tracks, MPEG-TS, fragmented MP4/CMAF, initialization segments, byte ranges, discontinuities, and audio-only media. The app probes the actual container, so file extensions can differ from the container format.
- AES-128 works with local keys. Local SAMPLE-AES, codecs, and WebVTT support depend on the FFmpeg build. Supported WebVTT subtitles are exported as MP4 text tracks.
- An unfinished local playlist is exported as a snapshot. Low-latency HLS uses the complete segments already available. Remote resources, DRM, gaps, and delta-only playlists require complete offline media first.
- Both packaged v1.0.0 executables passed startup and sample export checks. With the default mode, `samples/video-01/index.m3u8` produced about 68.5 seconds of AAC audio and `samples/video-02/index.m3u8` produced about 4 seconds of 1080p AV1 / AAC. Both outputs passed full decoding checks.

The HLS specification and FFmpeg's demuxer documentation describe these playlist features. [RFC 8216](https://datatracker.ietf.org/doc/html/rfc8216) · [FFmpeg HLS demuxer documentation](https://ffmpeg.org/ffmpeg-formats.html#hls-1)

With working FFmpeg and FFprobe on `PATH`, run the regression suite from the repository root.

```powershell
python -m unittest discover -s python/src -p test_merger.py
```

## License and repositories

This project uses the [MIT License](../LICENSE). Both executables carry the project license. The full edition also includes the FFmpeg build's license and corresponding source information.

- [GitHub repository](https://github.com/shines77/m3u8-merger)
- [Gitee repository](https://gitee.com/shines77/m3u8-merger)
