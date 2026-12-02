# C++ 版

Win32（x86）桌面应用，使用 C++11、静态 MFC 和静态 MSVC 运行库。应用通过外部进程调用 FFmpeg 和 FFprobe。

## 发行版本

- 便携版 `dist/M3U8Merger-Portable.exe` 双击运行。可把可运行的 `ffmpeg.exe` 和 `ffprobe.exe` 放到同一目录，也可分别在界面配置，或确认后搜索本机安装。
- 全用户安装版 `dist/M3U8Merger-Setup-Win32.exe` 通过 UAC 请求管理员权限，安装到 Program Files 下并建立全用户开始菜单入口。安装包提供 Win32 FFmpeg 和 FFprobe，应用 EXE 与便携版逐字节一致。运行应用采用普通用户权限。

启动时优先验证保存的工具路径。某项不可用时自动验证 EXE 旁边的同名文件，自动填写并保存可用路径。两项均可直接编辑后按 Enter 应用。配置和上次浏览目录保存在当前用户的 `%LOCALAPPDATA%\M3U8MergerCpp`。

## 构建与验证

使用具有 x86 静态 MFC 的 VS 2015 或 VS 2017，以及提供对应生成器的 CMake 3.x。已在 Windows 10 上使用 CMake 3.31.10 验证两套编译器。发行版使用 VS 2017 15.9 构建。下列命令在仓库根目录执行。

```powershell
cmake -S cpp -B cpp/build -G "Visual Studio 15 2017" -A Win32
cmake --build cpp/build --config Release
$env:M3U8_TEST_FFMPEG_DIR = 'FFmpeg 的 bin 目录'
ctest --test-dir cpp/build -C Release --output-on-failure
```

使用 VS 2015 时，把生成器换为 `Visual Studio 14 2015`，并使用新的构建目录。

测试使用 `samples/video-01` 核验 AAC 源轨和递增保存，使用 `samples/video-02` 核验 1080p H.264 / AAC 预设及 MPEG4 / MP3 自定义转码，并完整解码输出。测试输出写入临时目录。

## 构建安装包

准备 Inno Setup 6.3 或更新版本、Win32 静态构建的 `ffmpeg.exe` 与 `ffprobe.exe`、该构建的许可证和对应源码地址。脚本检查应用和两个工具的 PE 架构，然后生成两种发行版。

```powershell
$release = @{
    FfmpegBin = 'FFmpeg 的 bin 目录'
    FfmpegLicense = '构建附带的 LICENSE.txt'
    FfmpegSource = '此构建的对应源码和构建脚本地址'
    Iscc = 'Inno Setup 的 ISCC.exe 路径'
}
.\cpp\release.ps1 @release
```

本次安装包使用 FFmpeg 8.1.4 Win32 GPL 静态构建。 [对应 FFmpeg 源码](https://github.com/FFmpeg/FFmpeg/tree/n8.1.4) · [Win32 构建和脚本](https://github.com/defisym/FFmpeg-Builds-Win32/releases/tag/autobuild-2026-12-02-11-15)

## 导出

选择本地 M3U8、节目和导出模式后导出。视频参数可在「设置」修改。同名文件可覆盖、递增另存或取消。成功后可用 Windows Shell 播放文件或打开所在目录。

支持本地 MPEG-TS、分片 MP4、初始化段、字节范围、独立音轨和本地密钥的 AES-128。具体编解码支持由外部工具决定。未结束的本地列表导出已有的完整片段。DRM、远程素材和缺片列表需要先取得完整的离线素材。
