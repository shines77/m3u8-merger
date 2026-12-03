"""Export settings and per-track encoder options."""

from dataclasses import dataclass


VIDEO_CODECS = {
    "AV1": "av1", "H.264": "h264", "H.265 / HEVC": "hevc",
    "MPEG4": "mpeg4", "VP9": "vp9",
}
AUDIO_CODECS = {"AAC": "aac", "MP3": "mp3", "AC-3": "ac3", "ALAC": "alac", "Opus": "opus"}
RESOLUTIONS = ("1920x1080", "1280x720", "960x540", "1080x1920", "720x1080", "540x960")
FRAME_RATES = ("60", "59.94", "50", "30", "29.97", "25", "24", "23.976", "15", "12")
NTSC_RATES = {"59.94": "60000/1001", "29.97": "30000/1001", "23.976": "24000/1001"}
VIDEO_RATES = (10000, 8000, 6000, 4000, 3000, 2500, 2000, 1500, 1000, 850, 768, 600, 512, 400, 300, 200)
SAMPLE_RATES = (48000, 44100, 32000, 22050, 11025)
CHANNELS = {"5.1": 6, "双声道": 2, "单声道": 1}
AUDIO_RATES = (320, 256, 192, 160, 128, 96, 64, 48, 32)
ENCODER_PRESETS = ("ultrafast", "veryfast", "fast", "medium", "slow")

ENCODERS = {
    "av1": ("libsvtav1", "libaom-av1", "librav1e"),
    "h264": ("libx264", "libopenh264", "h264_mf"),
    "hevc": ("libx265", "hevc_mf"),
    "vp9": ("libvpx-vp9",),
    "vp8": ("libvpx",),
    "mp3": ("libmp3lame", "libshine"),
    "opus": ("libopus", "opus"),
    "vorbis": ("libvorbis", "vorbis"),
}


@dataclass(frozen=True)
class TranscodeSettings:
    video_codec: str | None = None
    size: tuple[int, int] | None = None
    frame_rate: str | None = None
    video_rate: int | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int = 2
    audio_rate: int | None = None

    def changes(self, stream):
        source_codec = stream.get("codec_name")
        if stream["codec_type"] == "video":
            return bool((self.video_codec and self.video_codec != source_codec) or self.size or self.frame_rate or self.video_rate)
        return bool(
            (self.audio_codec and self.audio_codec != source_codec)
            or self.sample_rate or self.audio_rate or stream.get("channels") != self.channels
        )


H264_AAC = TranscodeSettings(video_codec="h264", audio_codec="aac")


def preset_options(encoder, selector, preset):
    index = ENCODER_PRESETS.index(preset)
    if encoder.endswith("_nvenc"):
        return [f"-preset:{selector}", f"p{index + 1}"]
    if encoder.endswith("_qsv"):
        return [f"-preset:{selector}", "veryfast" if index == 0 else preset]
    if encoder.endswith("_amf"):
        return [f"-quality:{selector}", ("speed", "speed", "balanced", "balanced", "quality")[index]]
    if encoder in {"libx264", "libx265"}:
        return [f"-preset:{selector}", preset]
    if encoder == "libsvtav1":
        return [f"-preset:{selector}", str(12 - index)]
    if encoder == "libaom-av1":
        return [f"-cpu-used:{selector}", str(8 - index // 2)]
    return []


def track_options(settings, stream, index, encoders, original_rate, *, preset=None, hardware=None):
    video = stream["codec_type"] == "video"
    selector = f"{'v' if video else 'a'}:{index}"
    codec = (settings.video_codec if video else settings.audio_codec) or stream.get("codec_name")
    accelerated = (hardware or {}).get(codec) if video else None
    encoder = accelerated or next((name for name in ENCODERS.get(codec, (codec,)) if name in encoders), None)
    if not encoder:
        raise ValueError(f"当前 FFmpeg 没有 {codec or '源格式'} 编码器，请选择其他编码。")
    bitrate = settings.video_rate if video else settings.audio_rate
    bitrate = bitrate * 1000 if bitrate else original_rate
    options = [f"-c:{selector}", encoder]
    if bitrate and codec not in {"alac", "flac"}:
        options += [f"-b:{selector}", str(bitrate)]
    if video:
        options += [f"-fps_mode:{selector}", "cfr" if settings.frame_rate else "passthrough"]
        if settings.frame_rate:
            options += [f"-r:{selector}", NTSC_RATES.get(settings.frame_rate, settings.frame_rate)]
        if settings.size:
            width, height = settings.size
            fit_width = f"max(2,trunc(min({width},{height}*dar)/2)*2)"
            fit_height = f"max(2,trunc(min({height},{width}/dar)/2)*2)"
            options += [
                f"-filter:{selector}",
                f"scale=w='{fit_width}':h='{fit_height}',setsar=1,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
            ]
        if preset:
            options += preset_options(encoder, selector, preset)
        elif encoder == "libx264":
            options += [f"-preset:{selector}", "fast"]
        elif encoder == "libsvtav1":
            options += [f"-preset:{selector}", "8"]
        elif encoder == "libaom-av1":
            options += [f"-cpu-used:{selector}", "6"]
        if encoder == "libx265":
            options += [f"-x265-params:{selector}", "log-level=0"]
        if accelerated:
            options += [f"-pix_fmt:{selector}", "nv12"]
        elif codec in {"h264", "av1", "hevc", "mpeg4", "vp9"}:
            options += [f"-pix_fmt:{selector}", "yuv420p"]
    else:
        layout = {1: "mono", 2: "stereo", 6: "5.1"}[settings.channels]
        options += [f"-ch_layout:{selector}", layout]
        sample_rate = settings.sample_rate or stream.get("sample_rate")
        if sample_rate:
            options += [f"-ar:{selector}", str(sample_rate)]
    return options
