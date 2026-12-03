"""Prepare local HLS playlists and export the chosen program with FFmpeg."""

import json
import math
import os
from collections import defaultdict
from itertools import count
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from time import monotonic
from urllib.parse import parse_qs, unquote, urlsplit

from media_summary import Segments, positive_duration, positive_int
from transcode import H264_AAC, track_options


class MergeError(Exception):
    pass


class Cancelled(Exception):
    pass


ATTRIBUTE = re.compile(r'(?:^|,)([A-Z0-9-]+)=("[^"]*"|[^,]*)')
VARIABLE = re.compile(r'\{\$([A-Za-z0-9_-]+)\}')
DRIVE = re.compile(r'^[A-Za-z]:[/\\]')


def attributes(value):
    return {match[1]: match[2].strip('"') for match in ATTRIBUTE.finditer(value)}


def local_path(uri, parent):
    if DRIVE.match(uri):
        candidates = [uri.split("?", 1)[0]]
    else:
        parsed = urlsplit(uri)
        if parsed.scheme.lower() == "file" and parsed.netloc.lower() in ("", "localhost"):
            candidates = [parsed.path]
            if os.name == "nt" and DRIVE.match(parsed.path[1:]):
                candidates = [parsed.path[1:]]
        elif not parsed.scheme and not parsed.netloc:
            candidates = [uri, parsed.path]
        else:
            raise MergeError(f"仅支持本地资源：{uri}")
    for candidate in candidates:
        for name in dict.fromkeys((unquote(candidate), candidate)):
            if not name or name.startswith(("//", "\\\\")):
                continue
            path = (parent / name).resolve()
            if not path.as_posix().startswith("//") and path.is_file():
                return path
    raise MergeError(f"{parent.name} 中引用的本地文件不存在：{uri}")


def preview_path(path):
    return path.with_suffix(".preview.m3u8")


def sample_path(path):
    return path.with_suffix(".sample.m3u8")


def rate_windows(duration, rng=random):
    count = min(12, max(3, math.ceil(duration / 120)))
    edge = min(60, duration / 3)
    middle = (duration - 2 * edge) / (count - 2)
    boundaries = [0, *(edge + step * middle for step in range(count - 1)), duration]
    for left, right in zip(boundaries, boundaries[1:]):
        length = min(right - left, rng.uniform(15, 20))
        yield rng.uniform(left, right - length), length


def replace_sublists(content, children, path_for):
    for child in children:
        content = content.replace(child.as_posix(), path_for(child).as_posix())
    return content


def concat_manifest(prepared, job):
    metadata = {"#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION", "#EXT-X-MEDIA-SEQUENCE",
                "#EXT-X-PLAYLIST-TYPE", "#EXT-X-INDEPENDENT-SEGMENTS", "#EXT-X-ALLOW-CACHE", "#EXT-X-ENDLIST"}
    lines = ["ffconcat version 1.0"]
    duration = 0
    for line in prepared.read_text(encoding="utf-8").splitlines():
        job.check()
        if not line:
            continue
        if line.startswith("#"):
            tag, separator, value = line.partition(":")
            if tag == "#EXTINF" and separator:
                duration = positive_duration(value.partition(",")[0])
            elif tag not in metadata:
                return None
            continue
        if not duration or Path(line).suffix.lower() != ".ts":
            return None
        escaped = line.replace("'", "'\\''")
        lines += [f"file 'file:{escaped}'", f"duration {duration:.6f}"]
        duration = 0
    return "\n".join((*lines, "")) if len(lines) > 1 else None


def sample_media(content, start, length):
    header, active_tags, segments = [], [], []
    pending, pending_tags = [], []
    sequence = discontinuities = pending_discontinuities = next_byte = 0
    clock = segment_duration = included = 0
    for line in content.splitlines():
        if not line or line == "#EXT-X-ENDLIST":
            continue
        if not line.startswith("#"):
            if not segments and clock + segment_duration <= start:
                sequence += 1
                discontinuities += pending_discontinuities
                active_tags.extend(pending_tags)
            else:
                if segments and (included >= length or included + segment_duration > 20):
                    break
                segments.extend((*pending, line))
                included += segment_duration
            clock += segment_duration
            segment_duration = pending_discontinuities = 0
            pending.clear()
            pending_tags.clear()
            continue
        tag, _, value = line.partition(":")
        if tag in {"#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION",
                   "#EXT-X-PLAYLIST-TYPE", "#EXT-X-INDEPENDENT-SEGMENTS"}:
            header.append(line)
            continue
        if tag == "#EXT-X-MEDIA-SEQUENCE":
            sequence = positive_int(value)
            continue
        if tag == "#EXT-X-DISCONTINUITY-SEQUENCE":
            discontinuities = positive_int(value)
            continue
        if tag == "#EXTINF":
            segment_duration = positive_duration(value.partition(",")[0])
        if tag == "#EXT-X-DISCONTINUITY":
            pending_discontinuities += 1
        if tag in {"#EXT-X-KEY", "#EXT-X-MAP"}:
            pending_tags.append(line)
        if tag == "#EXT-X-BYTERANGE":
            size, explicit, offset = value.partition("@")
            if explicit:
                next_byte = positive_int(offset)
            else:
                line += f"@{next_byte}"
            next_byte += positive_int(size)
        pending.append(line)
    return "\n".join((*header, f"#EXT-X-MEDIA-SEQUENCE:{sequence}",
                     f"#EXT-X-DISCONTINUITY-SEQUENCE:{discontinuities}", *active_tags,
                     *segments, "#EXT-X-ENDLIST", ""))


class Playlist:
    def __init__(self, folder, job):
        self.folder = Path(folder)
        self.job = job
        self.resources = set()
        self.warnings = set()
        self.cache = {}
        self.media = {}
        self.masters = {}
        self.variants = {}
        self.next_index = 0
        self.discontinuous = False

    def prepare(self, source, inherited=None, query="", ancestors=()):
        self.job.check()
        if source in ancestors or len(ancestors) >= 64:
            raise MergeError(f"播放列表存在循环引用或嵌套过深：{source.name}")
        inherited = inherited or {}
        cache_key = source, tuple(sorted(inherited.items())), query
        if cache_key in self.cache:
            return self.cache[cache_key]
        self.resources.add(source)
        content = source.read_bytes()
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            if os.name != "nt":
                raise MergeError(f"播放列表需要使用 UTF-8：{source.name}") from exc
            text = content.removeprefix(b"\xef\xbb\xbf").decode("mbcs", errors="replace")
        lines = text.splitlines()
        if not lines or lines[0].strip() != "#EXTM3U":
            raise MergeError(f"缺少 #EXTM3U 播放列表头：{source.name}")
        output = self.folder / f"{self.next_index}.m3u8"
        self.next_index += 1
        variables = {}
        result = ["#EXTM3U"]
        preview_end = len(result)
        sublists = set()
        next_variant = False
        master = False
        media = Segments()
        variants = []
        renditions = defaultdict(list)
        variant_groups = {}
        segment_duration = byte_range = 0
        closed = False

        def resolve(uri, playlist=False):
            path = local_path(uri, source.parent)
            if "\n" in str(path) or "\r" in str(path):
                raise MergeError("播放列表引用的路径不能包含换行符。")
            if playlist:
                prepared = self.prepare(path, variables, urlsplit(uri).query, (*ancestors, source))
                sublists.add(prepared)
                return prepared.as_posix()
            self.resources.add(path)
            return path.as_posix()

        def substitute(match):
            name = match[1]
            if name not in variables:
                raise MergeError(f"{source.name} 中的 HLS 变量未定义：{name}")
            return variables[name]

        query_params = parse_qs(query, keep_blank_values=True)
        for raw in lines[1:]:
            self.job.check()
            line = raw.strip()
            if not line:
                continue
            if not line.startswith("#"):
                path = Path(resolve(VARIABLE.sub(substitute, line), next_variant))
                result.append(path.as_posix())
                if next_variant:
                    variants.append((path, variant_groups))
                else:
                    media.count += 1
                    media.ts_count += path.suffix.lower() == ".ts" and not byte_range
                    media.size += byte_range or path.stat().st_size
                    media.duration += segment_duration
                    if media.count <= 3:
                        preview_end = len(result)
                    segment_duration = byte_range = 0
                next_variant = False
                continue
            if not line.startswith("#EXT"):
                continue
            tag, _, value = line.partition(":")
            if tag == "#EXT-X-DEFINE":
                attrs = attributes(value)
                if "NAME" in attrs and "VALUE" in attrs:
                    variables[attrs["NAME"]] = VARIABLE.sub(substitute, attrs["VALUE"])
                elif attrs.get("IMPORT") in inherited:
                    name = attrs["IMPORT"]
                    variables[name] = inherited[name]
                elif attrs.get("QUERYPARAM") in query_params:
                    name = attrs["QUERYPARAM"]
                    variables[name] = query_params[name][0]
                else:
                    raise MergeError(f"{source.name} 中的变量缺少上级定义或 URI 查询参数。")
                continue
            if tag in {"#EXT-X-GAP", "#EXT-X-SKIP"}:
                raise MergeError(f"{source.name} 包含缺失片段或增量更新（{tag}），需要完整播放列表。")
            if tag == "#EXT-X-PART":
                self.warnings.add("低延迟 HLS 只导出播放列表中已列出完整 URI 的片段。")
                continue
            if tag in {"#EXT-X-PRELOAD-HINT", "#EXT-X-RENDITION-REPORT", "#EXT-X-SERVER-CONTROL",
                       "#EXT-X-PART-INF", "#EXT-X-CONTENT-STEERING", "#EXT-X-SESSION-DATA",
                       "#EXT-X-I-FRAME-STREAM-INF", "#EXT-X-IMAGE-STREAM-INF"}:
                continue
            if tag == "#EXT-X-STREAM-INF":
                master = next_variant = True
            if tag == "#EXT-X-ENDLIST":
                closed = True
            if tag == "#EXT-X-DISCONTINUITY":
                self.discontinuous = True
            value = VARIABLE.sub(substitute, value)
            if tag == "#EXTINF":
                segment_duration = positive_duration(value.partition(",")[0])
            elif tag == "#EXT-X-BYTERANGE":
                byte_range = positive_int(value.partition("@")[0])
            elif tag == "#EXT-X-STREAM-INF":
                variant_groups = attributes(value)
            if tag in {"#EXT-X-KEY", "#EXT-X-SESSION-KEY"}:
                attrs = attributes(value)
                method = attrs.get("METHOD")
                if method not in {"NONE", "AES-128", "SAMPLE-AES"} or attrs.get("KEYFORMAT", "identity") != "identity":
                    raise MergeError(f"{source.name} 使用了不支持的加密方式或 DRM（{method or '未知'}）。")
                if method != "NONE" and not attrs.get("URI"):
                    raise MergeError(f"{source.name} 缺少本地密钥 URI。")
                if tag == "#EXT-X-SESSION-KEY":
                    continue
            if tag in {"#EXT-X-MEDIA", "#EXT-X-MAP", "#EXT-X-KEY"}:
                matches = list(ATTRIBUTE.finditer(value))
                for match in reversed(matches):
                    if match[1] == "URI":
                        path = resolve(match[2].strip('"'), tag == "#EXT-X-MEDIA")
                        if '"' in path:
                            raise MergeError("URI 属性引用的路径不能包含双引号。")
                        if tag == "#EXT-X-MEDIA":
                            fields = attributes(value)
                            renditions[fields.get("TYPE"), fields.get("GROUP-ID")].append(Path(path))
                        value = value[:match.start(2)] + f'"{path}"' + value[match.end(2):]
            result.append(tag + (":" + value if ":" in line else ""))
        if next_variant or (not master and not media.count):
            raise MergeError(f"播放列表没有可导出的完整片段或变体：{source.name}")
        if not master and not closed:
            result.append("#EXT-X-ENDLIST")
            self.warnings.add("播放列表尚未结束，导出当前本地快照中的完整片段。")
        complete = "\n".join(result) + "\n"
        output.write_text(complete, encoding="utf-8")
        if master:
            self.masters[output] = sublists
            preview = replace_sublists(complete, sublists, preview_path)
        else:
            preview = "\n".join((*result[:preview_end], "#EXT-X-ENDLIST", ""))
        preview_path(output).write_text(preview, encoding="utf-8")
        self.media[output] = media
        if variants:
            selected = []
            for path, groups in variants:
                sources = [path]
                for kind in ("AUDIO", "VIDEO"):
                    sources.extend(renditions.get((kind, groups.get(kind)), ()))
                selected.append(tuple(dict.fromkeys(sources)))
            self.variants[output] = selected
        self.cache[cache_key] = output
        return output

    def prepare_sample(self, root, start, length, duration):
        self.job.check()
        content = root.read_text(encoding="utf-8")
        if root in self.masters:
            children = self.masters[root]
            for child in children:
                self.prepare_sample(child, start, length, duration)
            sample = replace_sublists(content, children, sample_path)
        else:
            available = max(0, self.media[root].duration - length)
            sample = sample_media(content, start * available / (duration - length), length)
        sample_path(root).write_text(sample, encoding="utf-8")

    def program_segments(self, root, index):
        variants = self.variants.get(root, [(root,)])
        media = Segments()
        if 0 <= index < len(variants):
            for path in variants[index]:
                media.add_playlist(self.media[path])
        return media


class Job:
    def __init__(self):
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.process = None

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled()

    def cancel(self):
        with self.lock:
            self.cancelled.set()
            if self.process is not None:
                self.process.kill()

    def spawn(self, command, errors):
        restore = None
        if os.name == "nt" and getattr(sys, "frozen", False):
            bundle = Path(sys._MEIPASS)
            if not Path(command[0]).is_relative_to(bundle):
                import ctypes
                set_dll_directory = ctypes.windll.kernel32.SetDllDirectoryW
                if set_dll_directory(None):
                    restore = set_dll_directory
        try:
            return subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=errors, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        finally:
            if restore is not None:
                restore(str(bundle))

    def run(self, command, read_line=None):
        with tempfile.TemporaryFile() as errors:
            with self.lock:
                self.check()
                self.process = self.spawn(command, errors)
            process = self.process
            try:
                with process:
                    if read_line is None:
                        output, _ = process.communicate()
                    else:
                        for line in process.stdout:
                            read_line(line)
                        process.wait()
                        output = ""
            finally:
                with self.lock:
                    self.process = None
            self.check()
            end = errors.seek(0, os.SEEK_END)
            errors.seek(max(0, end - 12000))
            diagnostic = errors.read().decode("utf-8", errors="replace")
            # SVT-AV1 sends its normal encoder banner straight to stderr.
            diagnostic = "\n".join(
                line for line in diagnostic.splitlines() if not line.startswith(("Svt[info]:", "Svt[warn]:"))
                and not (line.startswith("[libdav1d @ ") and "] Frame size limit reduced from " in line)
            ).strip()
            if process.returncode or diagnostic:
                raise MergeError(diagnostic or f"FFmpeg 退出，错误代码 {process.returncode}。")
            return output


def find_tools():
    tools = []
    for name in ("ffmpeg", "ffprobe"):
        nearby = Path(__file__).with_name(name + (".exe" if os.name == "nt" else ""))
        if getattr(sys, "frozen", False) and not nearby.is_file():
            raise MergeError(f"EXE 中缺少内置的 {nearby.name}，请重新获取完整打包文件。")
        previous_location = nearby.parent.parent / nearby.name
        executable = next(
            (str(path) for path in (nearby, previous_location) if path.is_file()), None,
        ) or shutil.which(name)
        if not executable:
            raise MergeError(f"找不到 {name}。请将 FFmpeg 的 bin 目录加入 PATH，或将两个程序放在应用目录。")
        tools.append(executable)
    return tools


def list_encoders(ffmpeg, job):
    output = job.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-encoders"])
    return set(re.findall(r"^\s*[VA][A-Z.]{5}\s+(\S+)", output, re.MULTILINE))


def detect_hardware_encoders(ffmpeg, job, report_issue=None):
    if not ffmpeg:
        return {}
    try:
        encoders = list_encoders(ffmpeg, job)
    except (OSError, MergeError):
        return {}
    hardware = {}
    for codec in ("h264", "hevc", "av1", "vp9"):
        for suffix in ("nvenc", "qsv", "amf"):
            encoder = f"{codec}_{suffix}"
            if encoder not in encoders:
                continue
            try:
                job.run([ffmpeg, "-hide_banner", "-v", "error", "-xerror", "-nostdin", "-f", "lavfi",
                         "-i", "color=size=640x360:rate=30,format=nv12", "-frames:v", "1", "-c:v", encoder,
                         "-b:v", "2M", "-f", "null", "-"])
            except (OSError, MergeError) as exc:
                if report_issue and encoder == "h264_nvenc":
                    requirement = re.search(r"minimum required Nvidia driver for nvenc is ([0-9.]+)", str(exc), re.I)
                    if requirement:
                        report_issue(f"当前 FFmpeg 的 NVENC 需要 NVIDIA 驱动 {requirement[1]} 或更新版本，"
                                     "可选择兼容当前驱动的 FFmpeg。")
                continue
            hardware[codec] = encoder
            break
    return hardware


def hls_input_options(executable, playlist, job):
    demuxer = job.run([executable, "-hide_banner", "-loglevel", "error", "-h", "demuxer=hls"])
    options = ["-protocol_whitelist", "file,crypto", "-allowed_extensions", "ALL"]
    if "-allowed_segment_extensions" in demuxer:
        options += ["-allowed_segment_extensions", "ALL"]
    if "-extension_picky" in demuxer:
        options += ["-extension_picky", "0"]
    return [*options, "-f", "hls", "-i", str(playlist)]


def publish_output(temporary, destination, overwrite, numbered):
    if overwrite:
        os.replace(temporary, destination)
        return destination

    candidates = (
        (destination.with_name(f"{destination.stem}-{index:03d}{destination.suffix}") for index in count(1))
        if numbered else (destination,)
    )
    for candidate in candidates:
        if numbered and (candidate.exists() or candidate.is_symlink()):
            continue
        try:
            if os.name == "nt":
                temporary.rename(candidate)
            else:
                os.link(temporary, candidate)
        except FileExistsError:
            if not numbered:
                raise
        else:
            return candidate


class Analysis:
    def __init__(self, source, job, tools=None, *, progress=lambda _: None):
        self.ffmpeg, self.ffprobe = tools if tools is not None else find_tools()
        self.source_rates = None
        self.sampled_rates = {}
        self.input_options = None
        self.encoders = None
        self.temp = tempfile.TemporaryDirectory(prefix="hls-merger-")
        try:
            playlist = Playlist(self.temp.name, job)
            self.prepared = playlist.prepare(source.resolve())
            progress(20)
            self.probe_options = hls_input_options(self.ffprobe, self.prepared, job)
            preview_options = [*self.probe_options[:-1], preview_path(self.prepared)]

            def inspect_programs(input_options):
                info = json.loads(job.run([
                    self.ffprobe, "-v", "error", *input_options, "-show_programs", "-show_format", "-of", "json",
                ]))
                programs = [p for p in info.get("programs", []) if any(
                    s["codec_type"] in {"video", "audio"} for s in p.get("streams", [])
                )]
                return programs, positive_duration(info.get("format", {}).get("duration"))

            try:
                self.programs, probe_duration = inspect_programs(preview_options)
            except (MergeError, json.JSONDecodeError):
                self.programs = []
            preview_ready = bool(self.programs) and all(
                (stream.get("codec_name") and stream.get("width") and stream.get("height"))
                if stream["codec_type"] == "video" else
                (stream.get("codec_name") and positive_int(stream.get("sample_rate")) and stream.get("channels"))
                for program in self.programs for stream in program["streams"]
                if stream["codec_type"] in {"video", "audio"}
            )
            if not preview_ready:
                self.programs, probe_duration = inspect_programs(self.probe_options)
            self.resources = playlist.resources
            self.warnings = sorted(playlist.warnings)
            self.discontinuous = playlist.discontinuous
            self.programs.sort(key=program_quality, reverse=True)
            if not self.programs:
                raise MergeError("播放列表中未找到可导出的视频或音频流。")
            for program in self.programs:
                program["segments"] = playlist.program_segments(self.prepared, program["program_id"])
            self.duration = (max(p["segments"].duration for p in self.programs)
                             or (probe_duration if not preview_ready else None))
            progress(40)
            if self.duration and self.duration <= 60.000001:
                try:
                    self.source_rates = self.sampled_rates = self.measure_rates(job, self.probe_options)
                except MergeError:
                    # Retain probe-reported rates if the scan fails.
                    pass
            elif self.duration:
                windows = list(rate_windows(self.duration))
                sample_options = [*self.probe_options[:-1], sample_path(self.prepared)]
                totals, counts = defaultdict(int), defaultdict(int)
                for index, (start, length) in enumerate(windows, 1):
                    try:
                        playlist.prepare_sample(self.prepared, start, length, self.duration)
                        for track, rate in self.measure_rates(job, sample_options, limit=length).items():
                            totals[track] += rate
                            counts[track] += 1
                    except MergeError:
                        pass
                    progress(40 + 55 * index / len(windows))
                self.sampled_rates = {
                    index: round(total / len(windows)) for index, total in totals.items()
                    if counts[index] == len(windows)
                }
            progress(100)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.temp.cleanup()

    def measure_rates(self, job, input_options, *, limit=0):
        sampled = limit > 0
        sizes = defaultdict(int)
        durations = defaultdict(float)
        program_durations = defaultdict(float)
        for program in self.programs:
            for stream in program["streams"]:
                index = stream["index"]
                program_durations[index] = max(program_durations[index], program["segments"].duration)
        untimed = set()
        timestamps = {}

        def read_packet(line):
            fields = dict(field.split("=", 1) for field in line.strip().split("|") if "=" in field)
            if not fields.get("stream_index", "").isdigit() or not fields.get("size", "").isdigit():
                return
            index = int(fields["stream_index"])
            sizes[index] += int(fields["size"])
            duration = positive_duration(fields.get("duration_time"))
            if duration:
                durations[index] += duration
            else:
                untimed.add(index)
            if sampled:
                try:
                    timestamp = float(fields.get("dts_time", "nan"))
                except ValueError:
                    return
                if math.isfinite(timestamp):
                    first, last, count = timestamps.get(index, (timestamp, timestamp, 0))
                    timestamps[index] = min(first, timestamp), max(last, timestamp), count + 1

        interval = ["-read_intervals", f"%+{limit:.6f}"] if sampled else []
        job.run([
            self.ffprobe, "-v", "error", *interval, *input_options, "-show_packets",
            "-show_entries", "packet=stream_index,duration_time,dts_time,size", "-of", "compact=p=0",
        ], read_packet)
        rates = {}
        for index, size in sizes.items():
            duration = durations[index]
            if index in untimed:
                if sampled:
                    first, last, count = timestamps.get(index, (0, 0, 0))
                    duration = (last - first) * count / (count - 1) if count > 1 else 0
                else:
                    duration = program_durations[index] or self.duration or duration
            if duration:
                rates[index] = round(size * 8 / duration)
        return rates

    def encode_options(self, settings, streams, job, status, *, quick=False, preset=None, hardware=None):
        options = []
        track_indexes = defaultdict(int)
        for stream in streams:
            kind = stream["codec_type"]
            if kind not in {"audio", "video"}:
                continue
            index = track_indexes[kind]
            track_indexes[kind] += 1
            compatible = quick and settings is H264_AAC and stream.get("codec_name") == ("h264" if kind == "video" else "aac")
            if settings is None or not settings.changes(stream) or compatible:
                if quick:
                    options += [f"-c:{kind[0]}:{index}", "copy"]
                continue
            if self.encoders is None:
                self.encoders = list_encoders(self.ffmpeg, job)
            original_rate = None
            if not (settings.video_rate if kind == "video" else settings.audio_rate):
                codec = (settings.video_codec if kind == "video" else settings.audio_codec) or stream.get("codec_name")
                if codec not in {"alac", "flac"}:
                    if not quick and self.source_rates is None:
                        status("正在测量原始音视频码率…")
                        self.source_rates = self.measure_rates(job, self.probe_options)
                    rates = self.sampled_rates if quick else self.source_rates
                    original_rate = rates.get(stream["index"]) or positive_int(stream.get("bit_rate"))
                    if not quick and not original_rate:
                        raise MergeError("无法测量该轨道的原始码率，请在设置中指定目标码率。")
            options += track_options(settings, stream, index, self.encoders, original_rate,
                                     preset=preset or ("veryfast" if quick else None), hardware=hardware)
        return options

    def export(self, destination, program, settings, overwrite, job, progress, status=lambda _: None,
               *, numbered=False, inspect=False, preset=None, hardware=None):
        return self._write_mp4(destination, program, settings, overwrite, job, progress, status,
                               numbered=numbered, inspect=inspect, preset=preset, hardware=hardware)

    def fast_export_mp4(self, destination, program, settings, overwrite, job, progress, status=lambda _: None,
                        *, numbered=False, inspect=False, preset=None, hardware=None):
        manifest = concat_manifest(self.prepared, job) if len(self.programs) == 1 else None
        return self._write_mp4(destination, program, settings, overwrite, job, progress, status,
                               numbered=numbered, inspect=inspect, preset=preset, hardware=hardware,
                               quick=True, concat=manifest)

    def _write_mp4(self, destination, program, settings, overwrite, job, progress, status,
                   *, numbered, inspect, preset, hardware, quick=False, concat=None):
        started = monotonic()
        destination = destination.absolute()
        if not numbered and destination.resolve() in self.resources:
            raise MergeError("输出路径与播放列表引用的源文件相同。")
        if not (overwrite or numbered) and (destination.exists() or destination.is_symlink()):
            raise MergeError("输出文件已存在。")
        streams = [
            s for s in program["streams"] if s["codec_type"] in {"audio", "video"}
            or (s["codec_type"] == "subtitle" and s.get("codec_name") in {"webvtt", "mov_text"})
        ]
        if settings is True:
            settings = H264_AAC
        elif not settings:
            settings = None
        if settings is H264_AAC:
            codecs = {(s["codec_type"], s.get("codec_name")) for s in streams if s["codec_type"] in {"video", "audio"}}
            if codecs == {("video", "h264"), ("audio", "aac")}:
                settings = None
        options = self.encode_options(settings, streams, job, status, quick=quick, preset=preset, hardware=hardware)

        def report_progress(line):
            if line.startswith("out_time_us="):
                value = line.partition("=")[2].strip()
                if value.lstrip("-").isdigit():
                    progress(int(value) / 1_000_000)

        with tempfile.TemporaryDirectory(prefix=".hls-export-", dir=destination.parent) as folder:
            temporary = Path(folder) / "export.mp4"

            def render(input_options, joining=False):
                command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
                # Independently encoded TS segments can reset continuity counters at a declared boundary.
                if joining or not self.discontinuous:
                    command.append("-xerror")
                command += ["-progress", "pipe:1", "-nostats", *input_options]
                indexes = defaultdict(int)
                for stream in streams:
                    kind = stream["codec_type"]
                    selector = f"{kind[0]}:{indexes[kind]}" if joining else stream["index"]
                    indexes[kind] += 1
                    command += ["-map", f"0:{selector}"]
                if not quick:
                    command += ["-c", "copy"]
                command += ["-c:s", "mov_text", *options]
                job.run([*command, "-movflags", "+faststart", str(temporary)], report_progress)
                if not temporary.is_file() or not temporary.stat().st_size:
                    raise MergeError("未生成有效的 MP4 文件。")

            joined = False
            if concat:
                manifest = Path(folder) / "exprt_ts_list.txt"
                status("正在快速导出 MP4（TS concat）…")
                try:
                    with manifest.open("x", encoding="utf-8", newline="\n") as listing:
                        listing.write(concat)
                    render(["-protocol_whitelist", "file", "-f", "concat", "-safe", "0", "-i", manifest], joining=True)
                    joined = True
                except (MergeError, OSError):
                    status("TS 拼接未通过，正在使用 HLS 播放列表重试…")
            if not joined:
                if not concat:
                    status("正在快速导出 MP4（HLS）…" if quick else "正在导出 MP4…")
                if self.input_options is None:
                    self.input_options = hls_input_options(self.ffmpeg, self.prepared, job)
                render(self.input_options)
            if inspect:
                details = {"duration": 0, "size": temporary.stat().st_size, "streams": []}
                try:
                    info = json.loads(job.run([
                        self.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(temporary),
                    ]))
                    details["duration"] = positive_duration(info.get("format", {}).get("duration"))
                    details["streams"] = info.get("streams", [])
                except (MergeError, ValueError):
                    pass
            with job.lock:
                job.check()
                output = publish_output(temporary, destination, overwrite, numbered)
            if not inspect:
                return output
            try:
                details["size"] = output.stat().st_size
            except OSError:
                # The temporary and published paths refer to the same file.
                pass
            details["elapsed"] = monotonic() - started
            return output, details


def program_quality(program):
    area = max((s.get("width", 0) * s.get("height", 0) for s in program["streams"]), default=0)
    return area, int(program.get("tags", {}).get("variant_bitrate", "0"))
