# M3U8 转 MP4 工具

[English](README_en.md)

在 Windows 上按本地 HLS 播放列表的片段顺序导出 MP4。可分析多画质和独立音轨，支持原样封装、H.264 / AAC 预设、自定义转码和递增另存。片段和初始化段可以放在不同的子目录。

- [v1.0.0 发行文件](#v100-发行文件)
- [C++ 版](#c-版) · [C++ 版 README](cpp/README.md)
- [Python 版](#python-版) · [Python 版 README](python/README.md)
- [导出和格式支持](#导出和格式支持)
- [开源协议与项目地址](#开源协议与项目地址)

## v1.0.0 发行文件

本地发布目录为 `dist/v1.0.0/`，其中汇集下列五个 EXE 和项目许可证。各版本的构建输出也分别保留在 `cpp/dist/` 和 `python/dist/`。

| 版本 | 文件 | FFmpeg 和 FFprobe |
| --- | --- | --- |
| C++ x86 便携版 | `M3U8Merger-Portable-x86.exe` | 外部工具 |
| C++ x64 便携版 | `M3U8Merger-Portable-x64.exe` | 外部工具 |
| C++ x64 全用户安装版 | `M3U8Merger-Setup-x64.exe` | 随安装包提供 |
| Python x64 完整版 | `M3U8Merger.exe` | 内置 |
| Python x64 轻量版 | `M3U8Merger-Lite.exe` | 外部工具 |

随包提供的工具采用 Gyan FFmpeg 9.0.1 x64 full build。版本历史以 Git 标签 `v1.0.0` 为准，公开下载以项目发布页实际列出的文件为准。 [GitHub Releases](https://github.com/shines77/m3u8-merger/releases) · [FFmpeg Windows 构建](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.1) · [对应的 FFmpeg 源码](https://github.com/FFmpeg/FFmpeg/commit/bf1b838f2a)

## C++ 版

使用 C++11、静态 MFC 和静态 MSVC 运行库。源码位于 [cpp/src](cpp/src/)，图标和 Windows 资源脚本位于 `cpp/src/res/`。应用通过外部进程调用 FFmpeg 和 FFprobe。

### 发行与运行

- 便携版为 `cpp/dist/M3U8Merger-Portable-x86.exe` 和 `cpp/dist/M3U8Merger-Portable-x64.exe`。窗口标题会标明语言和位数。32 位 Windows 使用 x86 应用和 x86 工具。64 位 Windows 可以运行两个便携版，并调用系统支持的任一位数的 FFmpeg 和 FFprobe。 [Windows 跨位数进程调用](https://learn.microsoft.com/en-us/windows/win32/winprog64/interprocess-communication)
- 全用户安装版为 `cpp/dist/M3U8Merger-Setup-x64.exe`。它使用同一个 x64 便携应用 EXE，并把 x64 FFmpeg 和 FFprobe 放在应用旁边。安装时通过 UAC 请求管理员权限，安装到 64 位 Program Files，并建立全用户开始菜单入口。应用以普通用户权限运行。

可把两个工具放到 EXE 旁边，或在界面分别配置。启动时先验证保存的路径，某项不可用时验证 EXE 同目录的同名工具，并自动填入和保存可用路径。选定新文件或编辑完整路径后按 Enter 应用时，若新目录也有可运行的另一工具，应用会同时切换并保存两者。工具配置和上次浏览目录位于当前用户的 `%LOCALAPPDATA%\M3U8MergerCpp`。

### 构建与验证

需要 CMake 3.21 或更新版本、支持对应的 Visual Studio 生成器，以及相应架构的静态 MFC。v1.0.0 使用 CMake 4.2.3 和 Visual Studio 2017 15.9 构建。以下命令从仓库根目录执行。

```powershell
cmake -S cpp -B cpp/build/x86 -G "Visual Studio 15 2017" -A Win32
cmake -S cpp -B cpp/build/x64 -G "Visual Studio 15 2017" -A x64
cmake --build cpp/build/x86 --config Release
cmake --build cpp/build/x64 --config Release

$env:M3U8_TEST_FFMPEG_DIR = '本机可运行的 FFmpeg 和 FFprobe 的 bin 目录'
ctest --test-dir cpp/build/x86 -C Release --output-on-failure
ctest --test-dir cpp/build/x64 -C Release --output-on-failure

New-Item -ItemType Directory -Force cpp/dist | Out-Null
Copy-Item cpp/build/x86/Release/M3U8Merger.exe cpp/dist/M3U8Merger-Portable-x86.exe
Copy-Item cpp/build/x64/Release/M3U8Merger.exe cpp/dist/M3U8Merger-Portable-x64.exe
Copy-Item LICENSE cpp/dist/LICENSE.txt
```

使用 Visual Studio 2015 时，选择支持 `Visual Studio 14 2015` 生成器的 CMake，并使用新的构建目录。测试用 `samples/video-01` 核验 AAC 源轨与递增保存，用 `samples/video-02` 核验 1080p H.264 / AAC 预设和 MPEG4 / MP3 自定义转码，并完整解码输出。测试文件写入临时目录。 [Visual Studio 2015 生成器文档](https://cmake.org/cmake/help/v3.31/generator/Visual%20Studio%2014%202015.html)

### 构建全用户安装包

[安装脚本](cpp/install/) 使用 Inno Setup 7 或兼容的更新版本生成原生 x64 安装程序，v1.0.0 使用 Inno Setup 7.1.1。 [Inno Setup](https://jrsoftware.org/inno-setup)

发行安装版时，准备 x64 静态构建的 `ffmpeg.exe` 和 `ffprobe.exe`、该构建的许可证及对应源码地址。脚本检查应用和两个工具的 PE 架构均为 x64。

```powershell
$release = @{
    FfmpegBin = 'x64 FFmpeg 的 bin 目录'
    FfmpegLicense = '构建附带的 LICENSE.txt'
    FfmpegSource = '此构建的对应源码和构建脚本地址'
    Iscc = 'Inno Setup 的 ISCC.exe 路径'
}
.\cpp\install\release.ps1 @release -Version '1.0.0'
```

## Python 版

使用 Tkinter，源码位于 [python/src](python/src/)，图标位于 `python/src/res/`。

### 运行 Windows EXE

- `python/dist/M3U8Merger.exe` 是 Windows x64 完整版，内含 Python、Tkinter、FFmpeg 和 FFprobe，无需安装运行环境或配置 `PATH`。
- `python/dist/M3U8Merger-Lite.exe` 是 Windows x64 轻量版，使用外部 FFmpeg 和 FFprobe，无需安装 Python。启动时检查已保存的工具路径，某项缺失或无法运行时，先验证应用旁边的同名工具，再询问是否搜索应用目录、`PATH` 及 WinGet、Scoop、Chocolatey 等常见位置。可分别输入工具的完整路径后按 Enter 应用，或点击各自的「选择」。应用某项新路径时，也会切换到同目录中可运行的另一工具并保存两者。没有可用的同目录工具时，可继续使用分开配置的路径。

两个 EXE 版本首次浏览都从各自的 EXE 目录打开。

### 从源码启动

安装带 Tkinter 的 Python 后，双击 `python/m3u8-merger.bat` 或 `python/m3u8-merger-lite.bat`。首次启动会创建项目本地的 `python/.venv` 并安装拖放依赖。 [Python 下载](https://www.python.org/downloads/windows/)

将 FFmpeg 和 FFprobe 所在目录加入 `PATH`，或将两个 EXE 放在 `python/src/`。原有放在 `python/` 的工具也能使用。使用软件编码器转码 H.264 时，需要带 `libx264` 的构建。也可从仓库根目录直接运行源码。 [FFmpeg 下载](https://ffmpeg.org/download.html)

```powershell
python -m pip install -r python/requirements.txt
python python/src/app.pyw
python python/src/app.pyw --light
```

### 重新打包

在 Windows x64 上准备带 Tkinter 的 64 位 Python。v1.0.0 使用 Python 3.14.3 和 PyInstaller 6.22.3。从仓库根目录运行以下命令。

```powershell
python -m pip install -r python/requirements-build.txt
python python/src/build_windows.py
python python/src/build_windows.py --light
```

完整版使用同一套静态 FFmpeg 构建。脚本检查源码目录、`python/` 和当前 `PATH`，也可使用 `--ffmpeg-dir` 指定含两个工具的 `bin` 目录。轻量版只需 Python 和打包依赖。生成的 EXE 位于 `python/dist/`。

将可运行的 FFmpeg 和 FFprobe 所在目录加入 `PATH` 后，可在仓库根目录运行 Python 回归测试。

```powershell
python -m unittest discover -s python/src -p test_merger.py
```

## 导出和格式支持

### 使用步骤

1. 拖入一个本地 `.m3u8` 或 `.m3u`，或点击「浏览」选择文件，应用会自动分析。也可以粘贴路径后点击「分析列表」。首次浏览从应用所在目录打开，之后记住上次选择的目录。
2. 在「画质与轨道」选择节目。默认优先选分辨率最高的节目，同分辨率时优先选码率最高的节目。
3. 默认使用「原样封装（推荐）」，直接保留源轨道。手动选择的导出模式对当前播放列表继续有效。「转码为 H.264 / AAC」为需要转码的轨道保留源帧率和采样率，以源平均码率为目标，重新编码的音频使用双声道。已有 H.264 视频和 AAC 音频的节目可直接封装。
4. 「设置」可修改视频编码、分辨率、帧率、码率，以及音频编码、声道、采样率和比特率。「确定」保存到本次运行结束，「关闭」放弃本次修改。自定义分辨率需要正偶数，画面等比缩放并补黑边。
5. 确认路径后点击「导出 MP4」。默认文件名按所选视频编码更新，如 `index-h264.mp4`。保留原编码或导出纯音频时默认使用 `index.mp4`。遇到同名文件时默认按 `index-001.mp4`、`index-002.mp4` 的顺序另存，也可覆盖或取消。取消或处理失败时会保留已有文件。
6. 导出成功后，用「播放 MP4」在 Windows 默认播放器中打开文件，或点击输出文件栏的「打开文件夹」，用资源管理器查看输出目录。

搜索优先找出同目录中都能运行的 FFmpeg 和 FFprobe，找不到可用配对时才分别采用可用工具。找到多套时可查看版本、完整路径和硬件编码支持并选择一套，单套结果无需选择。原有路径为空时直接应用所选结果。已有路径需要变更时，一次确认后同时替换两项，取消则保留原路径。应用搜索结果后，两个工具的版本号各占一行。

搜索工具、分析和导出等任务运行中，底部的「关闭窗口」按钮不可用。点击标题栏关闭按钮会提示确认，默认继续任务。进度条下方的信息自动换行，C++ 信息区可显示六行并支持滚动。错误使用红色，导出使用蓝色。

切换节目可查看各自的片段数、总时长、媒体片段大小和轨道参数。字节范围按实际范围长度计入，播放列表、密钥和独立初始化段不计入片段大小。导出后显示实际生成的 MP4 参数及文件大小。文件大小按 1024 进位换算。不足一分钟的时长以秒显示，有分钟或小时则显示为 `MM:SS` 或 `HH:MM:SS`。

码率选项是编码目标，实测平均码率会随编码器和素材变化。可用编码器与参数组合由 FFmpeg 构建决定。

分析时从播放列表累加 `EXTINF` 得到时长，从文件元数据统计大小。轨道参数优先从开头三个片段识别，必要时使用完整列表补查。总时长不超过 60 秒时，FFprobe 扫描全量片段统计各轨道的平均码率。超过 60 秒时，每 2 分钟取一个采样块，向上取整并限制为 3 到 12 块。首尾分别在第一分钟和最后一分钟内取样，中间等分后取样。每个窗口随机取约 15 到 20 秒，按片段边界选取数据，各块码率取算术平均。普通导出沿用原始码率时，复用已做的全量统计，或在需要时补测完整轨道。

「快速导出 MP4」有独立的导出入口。对于简单的本地 MPEG-TS 媒体列表，按 M3U8 顺序和 `EXTINF` 时长在本次导出的独占临时目录生成 `exprt_ts_list.txt`，使用 FFmpeg 的 `-f concat`。主列表、独立音轨、加密、初始化段、字节范围和不连续时间戳等情况使用原 HLS 读取。concat 失败时也会用 HLS 重试。临时清单随本次任务清理。

快速导出的三种模式分别保留原轨道、转换不兼容的 H.264 / AAC 轨道、应用自定义参数。视频和音频分别判断是否需要重新编码，快速预设直接复制已有的 H.264 和 AAC，已是 H.264 / AAC 的节目使用预设时直接封装。需要重新编码且选择原始码率时，使用分析结果或源轨道报告值，两者都缺失时使用编码器默认值。编码预设选「自动(veryfast)」时，快速导出使用 `veryfast` 或所用编码器对应的速度档，普通导出使用其原有预设。手动指定的预设在支持的编码器上对两个按钮生效。

启动时和应用工具搜索结果时，会用一帧测试 NVIDIA NVENC、Intel QSV、AMD AMF，并在测试成功时自动勾选「编码时启用硬件加速」。重新选择同一套工具也会按检测结果更新勾选状态。用户可手动关闭。没有可用的硬件编码器时，选项禁用，转码使用软件编码器。两个导出按钮都支持硬件编码。若 FFmpeg 报告 NVENC 驱动版本不满足要求，信息提示会显示最低驱动版本。导出完成后显示生成的 MP4 的实际时长、大小和导出用时。

### 格式与样例

- 支持本地媒体列表、主列表、独立音轨、MPEG-TS、分片 MP4/CMAF、初始化段、字节范围、时间戳不连续标签和纯音频。按片段内容探测容器，因此文件后缀可以和容器不同。
- 支持本地密钥的 AES-128。本地密钥的 SAMPLE-AES、可识别的媒体编码和 WebVTT 字幕依赖 FFmpeg 构建的支持。可识别的 WebVTT 字幕导出为 MP4 文本轨。
- 未结束的本地列表导出当前快照，低延迟 HLS 只导出已有完整片段。远程资源、DRM、带缺口的列表和只含增量更新的列表需要先取得完整的离线素材。
- 两个本地样例均以各自的 `index.m3u8` 为入口。`samples/video-01` 导出约 68.5 秒的 AAC 音频 MP4。`samples/video-02` 只引用 `video/1080p/0.ts` 作为媒体片段，导出约 4 秒的 1080p AV1 / AAC MP4。
- v1.0.0 的两个 Python EXE、两个 C++ 便携版和从 C++ 安装包中解出的应用，都通过了两个样例的启动、导出和完整解码验证。安装包解出的应用与 x64 便携版内容一致，并可自动识别随包工具。本轮通过解包验证，未执行系统安装。

格式参考 [RFC 8216](https://datatracker.ietf.org/doc/html/rfc8216) 和 [FFmpeg HLS 解复用器文档](https://ffmpeg.org/ffmpeg-formats.html#hls-1)。

## 开源协议与项目地址

项目采用 [MIT License](LICENSE)。发行包中的第三方组件继续适用各自的许可证。附带 FFmpeg 的版本同时提供对应的许可证和源码信息。

- [GitHub 仓库](https://github.com/shines77/m3u8-merger)
- [Gitee 仓库](https://gitee.com/shines77/m3u8-merger)

## 致谢

感谢 FFmpeg 社区提供本项目依赖的媒体探测、封装和转码工具，感谢 Gyan Doshi 提供 Windows 构建。感谢 Python、Tcl/Tk 和 TkinterDnD2 的维护者为 Python 版提供桌面界面与拖放支持，也感谢 PyInstaller、CMake 和 Inno Setup 的维护者提供构建与打包工具。感谢参与测试、提交问题以及提供改进建议的用户和贡献者。 [FFmpeg](https://ffmpeg.org/about.html) · [Gyan 的 Windows 构建](https://www.gyan.dev/ffmpeg/builds/) · [Python 的 Tkinter 文档](https://docs.python.org/3/library/tkinter.html) · [Tcl/Tk](https://www.tcl-lang.org/) · [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) · [PyInstaller](https://pyinstaller.org/en/stable/) · [CMake](https://cmake.org/) · [Inno Setup](https://jrsoftware.org/inno-setup)
