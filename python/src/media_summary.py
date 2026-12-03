"""Format media measurements for the analysis and export status messages."""

from dataclasses import dataclass
from fractions import Fraction
import math


@dataclass
class Segments:
    count: int = 0
    ts_count: int = 0
    size: int = 0
    duration: float = 0

    def add_playlist(self, other):
        self.count += other.count
        self.ts_count += other.ts_count
        self.size += other.size
        self.duration = max(self.duration, other.duration)

    def describe(self):
        if not self.count:
            return "数量未知的媒体片段"
        kind = "ts 文件" if self.ts_count == self.count else "媒体片段"
        return f"{self.count} 个 {kind}"


def positive_duration(value):
    try:
        duration = float(value)
    except (ValueError, TypeError):
        return 0
    return duration if math.isfinite(duration) and duration > 0 else 0


def format_duration(value):
    if not value:
        return "未知"
    hours, remainder = divmod(int(value + 0.5), 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    if minutes:
        return f"{minutes:02d}:{seconds:02d}"
    return f"{seconds} 秒"


def format_size(size):
    if size is None:
        return "未知"
    if size < 10_000:
        return f"{size:,} Bytes"
    unit_size = 1024
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        hundredths = (size * 100 + unit_size // 2) // unit_size
        if hundredths < 100_000 or unit == "PB":
            return f"{hundredths // 100}.{hundredths % 100:02d} {unit}"
        unit_size *= 1024


def positive_int(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def frame_rate(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            rate = Fraction(stream.get(key, "0"))
        except (ValueError, ZeroDivisionError):
            continue
        if rate > 0:
            return f"{float(rate):.3f}".rstrip("0").rstrip(".")
    return "未知"


def describe_tracks(streams, measured=None):
    lines = []
    for stream in sorted(streams, key=lambda track: track["codec_type"] != "video"):
        kind = stream["codec_type"]
        if kind not in {"video", "audio"}:
            continue
        codec = (stream.get("codec_name") or "未知").upper()
        codec = {"H264": "H.264", "HEVC": "H.265 / HEVC"}.get(codec, codec)
        rate = (measured or {}).get(stream["index"], 0) or positive_int(stream.get("bit_rate"))
        bitrate = f"{max(1, (rate + 500) // 1000)} Kbps" if rate else "未知"
        if kind == "video":
            width, height = stream.get("width", 0), stream.get("height", 0)
            resolution = f"{width}×{height}" if width and height else "未知"
            lines.append(f"视频格式：{codec}，分辨率：{resolution}，帧率：{frame_rate(stream)}，码率：{bitrate}。")
        else:
            count = positive_int(stream.get("channels"))
            channels = {1: "单声道", 2: "双声道"}.get(count, f"{count} 声道" if count else "未知")
            if count == 6 and stream.get("channel_layout", "").startswith("5.1"):
                channels = "5.1"
            sampling = positive_int(stream.get("sample_rate"))
            sample_rate = f"{sampling} Hz" if sampling else "未知"
            lines.append(f"音频格式：{codec}，声道：{channels}，采样率：{sample_rate}，比特率：{bitrate}。")
    return "\n".join(lines)


def describe_media(duration, size, streams, measured=None, *, prefix="", elapsed=None):
    summary = f"{prefix}视频总时长：{format_duration(duration)}，文件大小：{format_size(size)}"
    if elapsed is not None:
        summary += f"，导出用时：{format_duration(elapsed) if elapsed else '0 秒'}"
    tracks = describe_tracks(streams, measured)
    return summary + ("。\n" + tracks if tracks else "。")
