# Prompt

## 原始提示词

```text
我想做一个将本地 m3u8 格式中的 .ts 视频片段拼合为一个 MP4 格式的文件的 GUI。

samples 目录下已有两个范例 m3u8 格式的文件夹：

- `samples\video-01'
- `samples\video-02'

要求能支持所有已知的 m3u8 格式，不仅仅局限于两个 m3u8 范例。

关于 FFmpeg：不用自带 FFmpeg，未设置时，先自动搜索是否存在已安装的 FFmpeg 版本（搜索前先询问），已可以让用户自己设置 FFmpeg 的路径。
```