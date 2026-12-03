# 本地 M3U8 转 MP4

[English](README_en.md) · [项目首页](../README.md)

Windows 图形工具。选择本地 HLS 播放列表，按播放列表的顺序将片段导出为一个 MP4。片段和初始化段可以放在不同的子目录中。

## 运行 Windows EXE

- `python/dist/M3U8Merger.exe` 是 Windows x64 完整版，内含 Python、Tkinter、FFmpeg 和 FFprobe，无需安装运行环境或配置 `PATH`。
- `python/dist/M3U8Merger-Lite.exe` 是 Windows x64 轻量版，使用外部 FFmpeg 和 FFprobe，无需安装 Python。未配置时，确认后可搜索应用目录、`PATH` 及 WinGet、Scoop、Chocolatey 等常见安装位置。可以分别输入 `ffmpeg.exe` 和 `ffprobe.exe` 的路径后按 Enter 应用，也可以点击各自的「选择」。应用某项新路径时，也会切换到同目录中可运行的另一工具并保存两者。没有可用的同目录工具时，可继续使用分开配置的路径。

两个 EXE 也位于仓库根目录的 `dist/v1.0.0/`。首次浏览从 EXE 所在目录打开，配置和上次浏览目录保存在当前用户的 `%LOCALAPPDATA%\M3U8Merger`。 [发行文件一览](../README.md#v100-发行文件)

轻量版启动时会检查已保存的两个工具。某项缺失或无法运行时，会先验证并采用应用旁边的同名工具，再询问是否搜索其他位置。搜索优先找出同目录中都能运行的 FFmpeg 和 FFprobe，找不到可用配对时才分别采用可用工具。找到多套时可查看版本、完整路径和硬件编码支持并选择一套，单套结果无需选择。原有路径为空时直接应用所选结果。已有路径需要变更时，一次确认后同时替换两项，取消则保留原路径。应用搜索结果后，两个工具的版本号各占一行。

## 从源码启动

安装带 Tkinter 的 [Python](https://www.python.org/downloads/windows/)，然后双击 `m3u8-merger.bat` 或 `m3u8-merger-lite.bat`。首次启动会创建本地 `.venv`，并下载安装拖放依赖。源码位于 `src/`，图标位于 `src/res/`。

安装 FFmpeg，将工具所在目录加入 `PATH`，或把 `ffmpeg.exe` 和 `ffprobe.exe` 放到 `python/src/`。原有放在 `python/` 的工具也能使用。使用软件编码器转码 H.264 时，需要带 `libx264` 的构建。也可从仓库根目录直接运行源码。 [FFmpeg 下载](https://ffmpeg.org/download.html)

```powershell
python -m pip install -r python/requirements.txt
python python/src/app.pyw
python python/src/app.pyw --light
```

## 重新打包

在 Windows x64 上准备带 Tkinter 的 64 位 Python。构建完整版时还需同一套静态 FFmpeg 和 FFprobe。v1.0.0 使用 Python 3.14.3 和 PyInstaller 6.22.3。在仓库根目录运行以下命令。

```powershell
python -m pip install -r python/requirements-build.txt
python python/src/build_windows.py
python python/src/build_windows.py --light
```

构建完整版时，打包脚本检查 `app.pyw` 所在目录和当前 `PATH`，也可以用 `--ffmpeg-dir` 指定包含 `ffmpeg.exe` 和 `ffprobe.exe` 的 `bin` 目录。构建轻量版只需 Python 和打包依赖。生成文件位于 `python/dist`。

v1.0.0 完整版内置 Gyan FFmpeg 9.0.1 x64 full build，以及该构建附带的许可证和说明。 [FFmpeg Windows 构建](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.1) · [对应的 FFmpeg 源码](https://github.com/FFmpeg/FFmpeg/commit/bf1b838f2a)

## 导出

1. 将一个 `.m3u8` 或 `.m3u` 拖到主窗口，或用「浏览」选择入口列表，应用会开始分析。也可以粘贴路径后点击「分析列表」。首次浏览从应用所在目录打开，之后记住上次选择的目录。
2. 选择画质和轨道。主列表有多个节目时，默认选分辨率最高的节目，同分辨率时选码率最高的节目。
3. 默认使用「原样封装（推荐）」，直接保留源轨道。手动选择的导出模式对当前播放列表继续有效。「转码为 H.264 / AAC」为需要转码的轨道保留源帧率和采样率，以源平均码率为目标，重新编码的音频使用双声道。已有 H.264 视频和 AAC 音频的节目可直接封装。
4. 点击「设置」可自定义视频编码、分辨率、帧率、码率，以及音频编码、声道、采样率和比特率。「确定」保存到本次运行结束，「关闭」放弃本次修改。自定义分辨率需要正偶数，画面等比缩放，余下区域补黑边。
5. 确认输出路径并点击「导出 MP4」。默认文件名按所选视频编码更新，例如 `index-h264.mp4`。保留原编码或导出纯音频时默认使用 `index.mp4`。遇到同名文件时，默认按 `index-001.mp4`、`index-002.mp4` 的顺序另存，也可覆盖或取消。取消或处理失败时会保留已有文件。
6. 导出成功后，点击「播放 MP4」用 Windows 默认播放器打开刚生成的文件，或点击「打开文件夹」在资源管理器里查看输出目录。

搜索工具、分析和导出等任务运行中，底部的「关闭窗口」按钮不可用。点击右上角关闭会提示确认，默认继续任务。进度条下方的信息自动换行，错误使用红色，导出使用蓝色。

分析时可切换节目查看各自的片段数、总时长、媒体片段大小及轨道参数。字节范围按范围长度计入，播放列表、密钥和独立初始化段不计入媒体片段大小。导出后显示实际生成的 MP4 参数及文件大小。文件大小按 1024 进位换算。不到一分钟的时长以秒显示，有分钟或小时则显示为 `MM:SS` 或 `HH:MM:SS`。

码率选项是编码目标。转码后的实测平均码率会随编码器和素材变化。编码器和可接受的参数组合取决于 FFmpeg 构建。

分析时从播放列表累加 `EXTINF` 得到时长，从文件元数据统计大小。轨道参数优先从开头三个片段识别，必要时使用完整列表补查。总时长不超过 60 秒时，FFprobe 扫描全量片段统计各轨道的平均码率。超过 60 秒时，每 2 分钟取一个采样块，向上取整并限制为 3 到 12 块。首尾分别在第一分钟和最后一分钟内取样，中间等分后取样。每个窗口随机取约 15 到 20 秒，按片段边界选取数据，各块码率取算术平均。普通导出沿用原始码率时，复用已做的全量统计，或在需要时补测完整轨道。

「快速导出 MP4」有独立的导出入口。对于简单的本地 MPEG-TS 媒体列表，按 M3U8 顺序和 `EXTINF` 时长在本次导出的独占临时目录生成 `exprt_ts_list.txt`，使用 FFmpeg 的 `-f concat`。主列表、独立音轨、加密、初始化段、字节范围和不连续时间戳等情况使用原 HLS 读取。concat 失败时也会用 HLS 重试。临时清单随本次任务清理。

快速导出的三种模式分别保留原轨道、转换不兼容的 H.264 / AAC 轨道、应用自定义参数。视频和音频分别判断是否需要重新编码，快速预设直接复制已有的 H.264 和 AAC，已是 H.264 / AAC 的节目使用预设时直接封装。需要重新编码且选择原始码率时，使用分析结果或源轨道报告值，两者都缺失时使用编码器默认值。编码预设选「自动(veryfast)」时，快速导出使用 `veryfast` 或所用编码器对应的速度档，普通导出使用其原有预设。手动指定的预设在支持的编码器上对两个按钮生效。

启动时和轻量版应用工具搜索结果时，会用一帧测试 NVIDIA NVENC、Intel QSV、AMD AMF，并在测试成功时自动勾选「编码时启用硬件加速」。重新选择同一套工具也会按检测结果更新勾选状态。用户可手动关闭。没有可用的硬件编码器时，选项禁用，转码使用软件编码器。两个导出按钮都支持硬件编码。若 FFmpeg 报告 NVENC 驱动版本不满足要求，信息提示会显示最低驱动版本。导出完成后显示生成的 MP4 的实际时长、大小和导出用时。

## 格式与验证

- 支持本地媒体列表、主列表、独立音轨、MPEG-TS、分片 MP4/CMAF、初始化段、字节范围、时间戳不连续标签和纯音频。按片段内容探测容器，文件后缀可以和容器不同。
- 支持本地密钥的 AES-128。使用本地密钥的 SAMPLE-AES、可识别的媒体编码和 WebVTT 字幕依赖 FFmpeg 构建的支持。可识别的 WebVTT 文本字幕导出为 MP4 文本轨。
- 未结束的本地列表导出当前快照。低延迟 HLS 只导出已有的完整片段。远程资源、DRM、带缺口的列表和只含增量更新的列表需要先取得完整、可离线读取的素材。
- v1.0.0 的两个打包 EXE 均已验证启动和样例导出。默认模式下，`samples/video-01/index.m3u8` 导出约 68.5 秒的 AAC 音频 MP4；`samples/video-02/index.m3u8` 导出约 4 秒的 1080p AV1 / AAC MP4。两份输出均通过完整解码验证。

格式参考 [RFC 8216](https://datatracker.ietf.org/doc/html/rfc8216) 和 [FFmpeg HLS 解复用器文档](https://ffmpeg.org/ffmpeg-formats.html#hls-1)。

将可运行的 FFmpeg 和 FFprobe 所在目录加入 `PATH` 后，可在仓库根目录运行回归测试。

```powershell
python -m unittest discover -s python/src -p test_merger.py
```

## 开源协议与项目地址

项目采用 [MIT License](../LICENSE)。两个 EXE 均附带项目许可证。完整版还附带 FFmpeg 构建的许可证及对应源码信息。

- [GitHub 仓库](https://github.com/shines77/m3u8-merger)
- [Gitee 仓库](https://gitee.com/shines77/m3u8-merger)
