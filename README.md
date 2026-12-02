# 本地 M3U8 转 MP4

在 Windows 上将本地 HLS 播放列表导出为 MP4。两版可分析多画质、独立音轨和初始化段，支持原样封装、H.264 / AAC 预设、自定义转码、递增另存和打开输出文件夹。

| 版本 | 入口 | 发行方式 |
|---|---|---|
| Python | [运行和构建说明](python/README.md) | Tkinter 源码、Windows x64 完整版和轻量版 |
| C++ | [运行和构建说明](cpp/README.md) | Win32 MFC 便携版、全用户安装版 |

C++ 两种发行方式使用同一个应用程序。便携版使用本机 FFmpeg 和 FFprobe。全用户安装版将两个 Win32 工具放在应用目录，首次启动会自动检查并采用可运行的文件。

两个本地示例位于 `samples/video-01` 和 `samples/video-02`。以各自的 `index.m3u8` 作为入口。
