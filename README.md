# 本地 M3U8 转 MP4

在 Windows 上将本地 HLS 播放列表导出为 MP4。两版可分析多画质、独立音轨和初始化段，支持原样封装、H.264 / AAC 预设、自定义转码、递增另存和打开输出文件夹。

| 版本 | 入口 | 发行方式 |
|---|---|---|
| Python | [运行和构建说明](python/README.md) | Tkinter 源码、Windows x64 完整版和轻量版 |
| C++ | [运行和构建说明](cpp/README.md) | x86 和 x64 MFC 便携版、x64 全用户安装版（待打包） |

C++ 便携版使用本机 FFmpeg 和 FFprobe。全用户安装版使用与 x64 便携版相同的应用 EXE，并将两个 x64 工具放在应用目录。安装脚本位于 [cpp/install](cpp/install/)。

两个本地示例位于 `samples/video-01` 和 `samples/video-02`。以各自的 `index.m3u8` 作为入口。

Python 和 C++ 源码分别位于 [python/src](python/src/) 和 [cpp/src](cpp/src/)，资源位于各自的 `src/res/`。
