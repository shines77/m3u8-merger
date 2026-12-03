# C++ 版

[English](README_en.md) · [项目首页](../README.md)

Windows 桌面应用，提供 x86 和 x64 两种架构，使用 C++11、静态 MFC 和静态 MSVC 运行库。应用通过外部进程调用 FFmpeg 和 FFprobe。

源码位于 `src/`，图标和 Windows 资源脚本位于 `src/res/`。

## 发行版本

- 便携版提供 `dist/M3U8Merger-Portable-x86.exe` 与 `dist/M3U8Merger-Portable-x64.exe`，窗口标题会标明位数。32 位 Windows 使用 x86 应用和 x86 工具。64 位 Windows 可运行两个便携版，并调用系统支持的任一位数的 FFmpeg 和 FFprobe。把两个工具放到应用同一目录，或者在界面分别配置。 [Windows 跨位数进程调用](https://learn.microsoft.com/en-us/windows/win32/winprog64/interprocess-communication)
- 全用户安装版为 `dist/M3U8Merger-Setup-x64.exe`。它使用同一个 x64 应用 EXE，附带 x64 FFmpeg 和 FFprobe。安装时通过 UAC 请求管理员权限，安装到 64 位 Program Files，并建立全用户开始菜单入口。应用以普通用户权限运行。

上述三个 EXE 也位于仓库根目录的 `dist/v1.0.0/`。v1.0.0 安装包附带 Gyan FFmpeg 9.0.1 x64 full build。 [发行文件一览](../README.md#v100-发行文件) · [FFmpeg Windows 构建](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.1) · [对应的 FFmpeg 源码](https://github.com/FFmpeg/FFmpeg/commit/bf1b838f2a)

启动时优先验证保存的工具路径。某项不可用时自动验证 EXE 旁边的同名文件，自动填写并保存可用路径。选定新文件或直接编辑路径后按 Enter 应用时，若新目录也有可运行的另一工具，应用会同时切换并保存两者。没有可用的同目录工具时，可继续使用分开配置的路径。配置和上次浏览目录保存在当前用户的 `%LOCALAPPDATA%\M3U8MergerCpp`。

## 构建与验证

需要 CMake 3.21 或更新版本、支持对应的 Visual Studio 生成器，以及相应架构的静态 MFC。v1.0.0 使用 CMake 4.2.3 和 Visual Studio 2017 15.9 构建。下列命令在仓库根目录执行。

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

使用 Visual Studio 2015 时，选择支持 `Visual Studio 14 2015` 生成器的 CMake，并使用新的构建目录。 [Visual Studio 2015 生成器文档](https://cmake.org/cmake/help/v3.31/generator/Visual%20Studio%2014%202015.html)

测试使用 `samples/video-01` 核验 AAC 源轨和递增保存，使用 `samples/video-02` 核验 1080p H.264 / AAC 预设及 MPEG4 / MP3 自定义转码，并完整解码输出。测试输出写入临时目录。

v1.0.0 发行验证以两个样例的 `index.m3u8` 为入口，两个便携版与安装包解出的应用都通过启动、导出和完整解码检查。按默认模式导出时，样例 1 为约 68.5 秒的 AAC 音频，样例 2 为约 4 秒的 1080p AV1 / AAC。安装包解出的应用与 x64 便携版内容一致，并能自动识别随包工具。本轮通过解包验证，未执行系统安装。

## 构建安装包

安装打包脚本位于 `cpp/install/`，使用 Inno Setup 7 或兼容的更新版本生成原生 x64 安装程序。v1.0.0 使用 Inno Setup 7.1.1。 [Inno Setup](https://jrsoftware.org/inno-setup)

发行安装版时，准备 x64 静态构建的 `ffmpeg.exe` 与 `ffprobe.exe`、该构建的许可证和对应源码地址。脚本要求应用和两个工具的 PE 架构均为 x64。

```powershell
$release = @{
    FfmpegBin = 'x64 FFmpeg 的 bin 目录'
    FfmpegLicense = '构建附带的 LICENSE.txt'
    FfmpegSource = '此构建的对应源码和构建脚本地址'
    Iscc = 'Inno Setup 的 ISCC.exe 路径'
}
.\cpp\install\release.ps1 @release -Version '1.0.0'
```

## 导出

浏览或拖入一个本地 `.m3u8` 或 `.m3u` 后，应用会分析播放列表。选择节目和导出模式后导出。转码参数可在「设置」修改，点击「确定」后在本次运行中生效。同名文件默认使用递增文件名，也可覆盖或取消。导出成功后可点击「播放 MP4」或输出文件栏的「打开文件夹」。

默认使用「原样封装（推荐）」，直接保留源轨道。手动选择的导出模式对当前播放列表继续有效。

搜索优先找出同目录中都能运行的 FFmpeg 和 FFprobe，找不到可用配对时才分别采用可用工具。找到多套时可查看版本、完整路径和硬件编码支持并选择一套，单套结果无需选择。原有路径为空时直接应用所选结果。已有路径需要变更时，一次确认后同时替换两项，取消则保留原路径。应用搜索结果后，两个工具的版本号各占一行。

搜索工具、分析和导出等任务运行中，底部的「关闭窗口」按钮不可用。点击右上角关闭按钮会提示确认，默认继续任务。进度条下方的信息自动换行，信息区可显示六行，较长的内容可滚动查看。错误使用红色，导出使用蓝色。

分析时可切换节目查看各自的片段数、总时长、媒体片段大小及轨道参数。字节范围按范围长度计入，播放列表、密钥和独立初始化段不计入媒体片段大小。导出后显示实际生成的 MP4 参数及文件大小。文件大小按 1024 进位换算。不到一分钟的时长以秒显示，有分钟或小时则显示为 `MM:SS` 或 `HH:MM:SS`。

分析时从播放列表累加 `EXTINF` 得到时长，从文件元数据统计大小。轨道参数优先从开头三个片段识别，必要时使用完整列表补查。总时长不超过 60 秒时，FFprobe 扫描全量片段统计各轨道的平均码率。超过 60 秒时，每 2 分钟取一个采样块，向上取整并限制为 3 到 12 块。首尾分别在第一分钟和最后一分钟内取样，中间等分后取样。每个窗口随机取约 15 到 20 秒，按片段边界选取数据，各块码率取算术平均。普通导出沿用原始码率时，复用已做的全量统计，或在需要时补测完整轨道。

「快速导出 MP4」有独立的导出入口。对于简单的本地 MPEG-TS 媒体列表，按 M3U8 顺序和 `EXTINF` 时长在本次导出的独占临时目录生成 `exprt_ts_list.txt`，使用 FFmpeg 的 `-f concat`。主列表、独立音轨、加密、初始化段、字节范围和不连续时间戳等情况使用原 HLS 读取。concat 失败时也会用 HLS 重试。临时清单随本次任务清理。

快速导出的三种模式分别保留原轨道、转换不兼容的 H.264 / AAC 轨道、应用自定义参数。视频和音频分别判断是否需要重新编码，快速预设直接复制已有的 H.264 和 AAC，已是 H.264 / AAC 的节目使用预设时直接封装。需要重新编码且选择原始码率时，使用分析结果或源轨道报告值，两者都缺失时使用编码器默认值。编码预设选「自动(veryfast)」时，快速导出使用 `veryfast` 或所用编码器对应的速度档，普通导出使用其原有预设。手动指定的预设在支持的编码器上对两个按钮生效。

启动时和应用工具搜索结果时，会用一帧测试 NVIDIA NVENC、Intel QSV、AMD AMF，并在测试成功时自动勾选「编码时启用硬件加速」。重新选择同一套工具也会按检测结果更新勾选状态。用户可手动关闭。没有可用的硬件编码器时，选项禁用，转码使用软件编码器。两个导出按钮都支持硬件编码。若 FFmpeg 报告 NVENC 驱动版本不满足要求，信息提示会显示最低驱动版本。导出完成后显示生成的 MP4 的实际时长、大小和导出用时。

支持本地 MPEG-TS、分片 MP4、初始化段、字节范围、独立音轨和本地密钥的 AES-128。具体编解码支持由外部工具决定。未结束的本地列表导出已有的完整片段。DRM、远程素材和缺片列表需要先取得完整的离线素材。

## 开源协议与项目地址

项目采用 [MIT License](../LICENSE)。安装包在 `licenses/` 中附带项目许可证、FFmpeg 许可证及对应源码信息。

- [GitHub 仓库](https://github.com/shines77/m3u8-merger)
- [Gitee 仓库](https://gitee.com/shines77/m3u8-merger)
