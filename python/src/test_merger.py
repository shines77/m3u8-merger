"""Regression tests using generated media."""

import json
import os
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ffmpeg_tools import TOOL_NAMES, candidate_directories, configure_tools, search_installations, tool_versions
from media_summary import describe_media, format_duration, format_size
from merger import (Analysis, Job, MergeError, Playlist, detect_hardware_encoders, find_tools, preview_path,
                    publish_output, rate_windows, sample_media, sample_path)
from transcode import H264_AAC, TranscodeSettings


class DiscontinuityTest(unittest.TestCase):
    def test_transport_counter_reset_preserves_every_frame(self):
        try:
            ffmpeg, ffprobe = find_tools()
        except MergeError as exc:
            self.skipTest(str(exc))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("first.ts", "second.ts"):
                subprocess.run([
                    ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=10",
                    "-t", "2", "-c:v", "mpeg2video", "-f", "mpegts", str(root / name),
                ], check=True)
            source = root / "video.m3u8"
            source.write_text(
                "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nfirst.ts\n"
                "#EXT-X-DISCONTINUITY\n#EXTINF:2,\nsecond.ts\n#EXT-X-ENDLIST\n",
                encoding="utf-8",
            )
            output = root / "result.mp4"
            progress = []
            analysis = Analysis(source, Job(), progress=progress.append)
            try:
                self.assertEqual(progress, [20, 40, 100])
                program = analysis.programs[0]
                self.assertEqual(program["segments"].describe(), "2 个 ts 文件")
                self.assertEqual(program["segments"].size, sum((root / name).stat().st_size for name in ("first.ts", "second.ts")))
                statuses = []
                exported, details = analysis.fast_export_mp4(output, program, False, False, Job(), lambda _: None,
                                                             statuses.append, inspect=True)
                self.assertIn("（HLS）", statuses[-1])
                self.assertEqual(details["size"], exported.stat().st_size)
                self.assertNotEqual(details["size"], program["segments"].size)
                self.assertAlmostEqual(details["duration"], 4.0, places=1)
                self.assertGreaterEqual(details["elapsed"], 0)
                self.assertIn("视频格式：MPEG2VIDEO，分辨率：96×64，帧率：10", describe_media(**details))
                self.assertIn("，导出用时：", describe_media(**details))
                self.assertNotIn("音频格式", describe_media(**details))
            finally:
                analysis.close()
            subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"], check=True)
            info = subprocess.check_output([
                ffprobe, "-v", "error", "-show_entries", "stream=nb_frames:format=duration",
                "-of", "json", str(output),
            ], text=True)
            result = json.loads(info)
            self.assertEqual(int(result["streams"][0]["nb_frames"]), 40)
            self.assertAlmostEqual(float(result["format"]["duration"]), 4.0, places=1)


class MediaSummaryTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows ANSI compatibility")
    def test_legacy_windows_playlist_uses_the_local_code_page(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "clip.ts").write_bytes(b"clip")
            source = root / "index.m3u8"
            source.write_bytes(b"#EXTM3U\n#\xff\n#EXTINF:1,\nclip.ts\n#EXT-X-ENDLIST\n")
            playlist = Playlist(root, Job())
            prepared = playlist.prepare(source)
            self.assertEqual(playlist.program_segments(prepared, 0).count, 1)

    def test_rejects_playlists_nested_beyond_the_native_limit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "index.m3u8"
            playlist = Playlist(root, Job())
            with self.assertRaisesRegex(MergeError, "嵌套过深"):
                playlist.prepare(source, ancestors=tuple(root / f"level-{n}.m3u8" for n in range(64)))

    def test_long_playlist_preview_keeps_only_opening_segments(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            scratch = root / "prepared"
            scratch.mkdir()
            (root / "clip.ts").write_bytes(b"sample")
            media = root / "media.m3u8"
            media.write_text(
                "#EXTM3U\n#EXT-X-TARGETDURATION:2\n" + "#EXTINF:2,\nclip.ts\n" * 890 + "#EXT-X-ENDLIST\n",
                encoding="utf-8",
            )
            master = root / "master.m3u8"
            master.write_text("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=100\nmedia.m3u8\n", encoding="utf-8")
            playlist = Playlist(scratch, Job())
            prepared = playlist.prepare(master)
            media_preview = Path(preview_path(prepared).read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(media_preview.read_text(encoding="utf-8").count("#EXTINF:"), 3)
            self.assertTrue(media_preview.read_text(encoding="utf-8").endswith("#EXT-X-ENDLIST\n"))
            stats = playlist.program_segments(prepared, 0)
            self.assertEqual((stats.count, stats.duration, stats.size), (890, 1780, 890 * 6))
            playlist.prepare_sample(prepared, 1000, 18, 1780)
            media_sample = Path(sample_path(prepared).read_text(encoding="utf-8").splitlines()[-1])
            sample = media_sample.read_text(encoding="utf-8")
            self.assertIn("#EXT-X-MEDIA-SEQUENCE:500\n", sample)
            self.assertEqual(sample.count("#EXTINF:"), 9)

    def test_bitrate_windows_cover_separate_regions(self):
        for duration, count in [(60.01, 3), (240, 3), (480, 4), (1780, 12)]:
            windows = list(rate_windows(duration, Random(13)))
            self.assertEqual(len(windows), count)
            edge = min(60, duration / 3)
            width = (duration - 2 * edge) / (count - 2)
            bounds = [0, *(edge + i * width for i in range(count - 1)), duration]
            for (start, length), left, right in zip(windows, bounds, bounds[1:]):
                self.assertGreaterEqual(start, left)
                self.assertLessEqual(start + length, right + 1e-9)
                self.assertTrue(15 <= length <= 20)

    def test_bitrate_sample_keeps_encryption_and_range_context(self):
        sample = sample_media(
            '#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:4\n#EXT-X-DISCONTINUITY-SEQUENCE:8\n'
            '#EXT-X-KEY:METHOD=AES-128,URI="local.key"\n#EXT-X-MAP:URI="init.mp4"\n'
            '#EXT-X-DISCONTINUITY\n#EXTINF:10,\n#EXT-X-BYTERANGE:120@50\nmedia.mp4\n'
            '#EXTINF:10,\n#EXT-X-BYTERANGE:160\nmedia.mp4\n'
            '#EXTINF:10,\n#EXT-X-BYTERANGE:200\nmedia.mp4\n#EXT-X-ENDLIST\n',
            10, 16,
        )
        self.assertIn('#EXT-X-MEDIA-SEQUENCE:5\n#EXT-X-DISCONTINUITY-SEQUENCE:9\n', sample)
        self.assertIn('#EXT-X-KEY:METHOD=AES-128,URI="local.key"\n#EXT-X-MAP:URI="init.mp4"\n', sample)
        self.assertIn('#EXT-X-BYTERANGE:160@170\n', sample)
        self.assertIn('#EXT-X-BYTERANGE:200@330\n', sample)

    def test_track_sentences_appear_on_separate_lines(self):
        audio = {"index": 0, "codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": 48000,
                 "bit_rate": 128000}
        video = {"index": 1, "codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720,
                 "avg_frame_rate": "30/1", "bit_rate": 1500000}
        summary = describe_media(34, 3453, [audio, video])
        self.assertEqual(summary.splitlines(), [
            "视频总时长：34 秒，文件大小：3,453 Bytes。",
            "视频格式：H.264，分辨率：1280×720，帧率：30，码率：1500 Kbps。",
            "音频格式：AAC，声道：双声道，采样率：48000 Hz，比特率：128 Kbps。",
        ])

    def test_duration_and_size_boundaries(self):
        self.assertEqual([format_duration(seconds) for seconds in (34, 83, 3661)], ["34 秒", "01:23", "01:01:01"])
        self.assertEqual(
            [format_size(size) for size in (3453, 9999, 10000, 13450, 1023994, 1023995, 1024**2, 4130000,
                                            2340000000, 1024**3, 1024**4)],
            ["3,453 Bytes", "9,999 Bytes", "9.77 KB", "13.13 KB", "999.99 KB", "0.98 MB", "1.00 MB", "3.94 MB",
             "2.18 GB", "1.00 GB", "1.00 TB"],
        )

    def test_per_variant_ranges_and_external_audio(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            scratch = root / "prepared"
            scratch.mkdir()
            (root / "clip.m4s").write_bytes(b"\0" * 500)
            (root / "audio.ts").write_bytes(b"\0" * 25)
            (root / "second.ts").write_bytes(b"\0" * 40)
            for name, body in {
                "first.m3u8": "#EXTINF:34,\n#EXT-X-BYTERANGE:120@0\nclip.m4s",
                "audio.m3u8": "#EXTINF:35,\naudio.ts",
                "second.m3u8": "#EXTINF:12,\nsecond.ts",
            }.items():
                (root / name).write_text(f"#EXTM3U\n{body}\n#EXT-X-ENDLIST\n", encoding="utf-8")
            master = root / "master.m3u8"
            master.write_text(
                '#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",URI="audio.m3u8"\n'
                '#EXT-X-STREAM-INF:BANDWIDTH=100,AUDIO="audio"\nfirst.m3u8\n'
                '#EXT-X-STREAM-INF:BANDWIDTH=200\nsecond.m3u8\n', encoding="utf-8",
            )
            playlist = Playlist(scratch, Job())
            prepared = playlist.prepare(master)
            first, second = (playlist.program_segments(prepared, index) for index in range(2))
            self.assertEqual((first.count, first.ts_count, first.size, first.duration), (2, 1, 145, 35))
            self.assertEqual((second.count, second.ts_count, second.size, second.duration), (1, 1, 40, 12))


class TranscodeTest(unittest.TestCase):
    def test_fast_preset_reuses_analysis_and_copies_compatible_audio(self):
        analysis = Analysis.__new__(Analysis)
        analysis.encoders = {"libx264"}
        analysis.sampled_rates = {0: 1_200_000}
        analysis.source_rates = None
        streams = [{"codec_type": "video", "codec_name": "av1", "index": 0},
                   {"codec_type": "audio", "codec_name": "aac", "channels": 1, "index": 1}]
        with patch.object(analysis, "measure_rates", side_effect=AssertionError("unexpected full scan")):
            options = analysis.encode_options(H264_AAC, streams, Job(), lambda _: None, quick=True)
            self.assertEqual(options, ["-c:v:0", "libx264", "-b:v:0", "1200000", "-fps_mode:v:0", "passthrough",
                                       "-preset:v:0", "veryfast", "-pix_fmt:v:0", "yuv420p", "-c:a:0", "copy"])
            options = analysis.encode_options(H264_AAC, streams, Job(), lambda _: None, quick=True,
                                              hardware={"h264": "h264_nvenc"})
            self.assertIn("h264_nvenc", options)
            self.assertIn("p2", options)
            self.assertIn("nv12", options)
        analysis.encoders = {"aac"}
        analysis.sampled_rates[1] = 96000
        streams[0]["codec_name"] = "h264"
        streams[1]["codec_name"] = "mp2"
        options = analysis.encode_options(H264_AAC, streams, Job(), lambda _: None, quick=True)
        self.assertEqual(options[:4], ["-c:v:0", "copy", "-c:a:0", "aac"])

    def test_concat_preset_copies_already_compatible_streams(self):
        try:
            ffmpeg, ffprobe = find_tools()
        except MergeError as exc:
            self.skipTest(str(exc))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.m3u8"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=10",
                            "-f", "lavfi", "-i", "sine=sample_rate=48000", "-t", "3", "-c:v", "libx264", "-g", "10",
                            "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_playlist_type", "vod",
                            "-hls_segment_filename", str(root / "片段's-%02d.ts"), str(source)], check=True)
            analysis = Analysis(source, Job(), (ffmpeg, ffprobe))
            try:
                statuses = []
                output = root / "result.mp4"
                job = Job()
                with patch.object(job, "run", wraps=job.run) as run:
                    _, details = analysis.fast_export_mp4(output, analysis.programs[0], H264_AAC, False,
                                                          job, lambda _: None, statuses.append, inspect=True)
                command = next(call.args[0] for call in run.call_args_list if "-movflags" in call.args[0])
                self.assertNotIn("-c", command)
                self.assertEqual(command[command.index("-c:v:0") + 1], "copy")
                self.assertEqual(command[command.index("-c:a:0") + 1], "copy")
                self.assertIn("（TS concat）", statuses[-1])
                self.assertAlmostEqual(details["duration"], 3.0, delta=0.2)
                self.assertEqual([stream["codec_name"] for stream in details["streams"]], ["h264", "aac"])
                self.assertEqual(details["streams"][1]["channels"], 1)
                subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"], check=True)

                job = Job()
                run = job.run

                def fail_concat(command, read_line=None):
                    if "concat" in command:
                        Path(command[-1]).write_bytes(b"partial output")
                        raise MergeError("concat failed")
                    return run(command, read_line)

                with patch.object(job, "run", side_effect=fail_concat):
                    recovered, _ = analysis.fast_export_mp4(root / "recovered.mp4", analysis.programs[0], None, False,
                                                            job, lambda _: None, statuses.append, inspect=True)
                self.assertIn("HLS", statuses[-1])
                subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(recovered), "-f", "null", "-"], check=True)
            finally:
                analysis.close()

    def test_listed_hardware_requires_a_working_encode(self):
        job = Job()
        advertised = " V..... h264_nvenc NVIDIA\n V..... h264_qsv Intel\n V..... hevc_nvenc NVIDIA"
        with patch.object(job, "run", side_effect=[advertised, MergeError("no device"), "", MergeError("no device")]):
            self.assertEqual(detect_hardware_encoders("ffmpeg", job), {"h264": "h264_qsv"})

    def test_nvenc_driver_mismatch_explains_why_hardware_is_unavailable(self):
        job = Job()
        issues = []
        mismatch = MergeError("The minimum required Nvidia driver for nvenc is 610.00 or newer")
        with patch.object(job, "run", side_effect=[" V..... h264_nvenc NVIDIA", mismatch]):
            self.assertEqual(detect_hardware_encoders("ffmpeg", job, issues.append), {})
        self.assertEqual(len(issues), 1)
        self.assertIn("610.00", issues[0])

    def test_av1_encoder_banner_does_not_abort_export(self):
        try:
            ffmpeg, ffprobe = find_tools()
        except MergeError as exc:
            self.skipTest(str(exc))
        encoders = subprocess.check_output([ffmpeg, "-hide_banner", "-encoders"], text=True)
        if "libsvtav1" not in encoders:
            self.skipTest("requires libsvtav1")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "test.m3u8"
            output = root / "test-av1.mp4"
            subprocess.run([
                ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=128x96:rate=25",
                "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=32000", "-t", "1",
                "-c:v", "mpeg2video", "-c:a", "aac", "-f", "hls", str(source),
            ], check=True)
            analysis = Analysis(source, Job())
            try:
                settings = TranscodeSettings("av1", (240, 320), "59.94", 400, "aac", 44100, 6, 256)
                analysis.export(output, analysis.programs[0], settings, False, Job(), lambda _: None)
            finally:
                analysis.close()
            data = subprocess.check_output([
                ffprobe, "-v", "error", "-show_entries",
                "stream=codec_name,width,height,avg_frame_rate,sample_rate,channel_layout", "-of", "json", str(output),
            ], text=True)
            video, audio = json.loads(data)["streams"]
            self.assertEqual((video["codec_name"], video["width"], video["height"]), ("av1", 240, 320))
            self.assertEqual(video["avg_frame_rate"], "60000/1001")
            self.assertEqual((audio["sample_rate"], audio["channel_layout"]), ("44100", "5.1"))


class ToolPairingTest(unittest.TestCase):
    def test_search_includes_native_installation_roots(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            programs = root / "Programs"
            x86 = root / "Programs x86" / "ToolSuite-ffmpeg"
            machine = programs / "WinGet" / "Packages" / "Gyan.FFmpeg" / "ffmpeg-9.0.1"
            scoop = root / "scoop" / "apps" / "ffmpeg" / "current"
            chocolatey = root / "chocolatey" / "lib" / "ffmpeg" / "tools" / "ffmpeg-9.0.1"
            for directory in (x86, machine, scoop, chocolatey):
                directory.mkdir(parents=True)
            with patch.dict(os.environ, {"ProgramW6432": str(programs), "ProgramFiles(x86)": str(x86.parent),
                                         "SCOOP": str(root / "scoop"), "ChocolateyInstall": str(root / "chocolatey")}):
                candidates = set(candidate_directories(root))
            self.assertTrue({x86, machine, scoop, chocolatey}.issubset(candidates))

    def test_search_prefers_a_working_pair_over_split_tools(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "bin").mkdir()
            (root / "paired" / "bin").mkdir(parents=True)
            (root / "also-paired").mkdir()
            split = {"ffmpeg": str(root / "ffmpeg.exe"), "ffprobe": str(root / "bin" / "ffprobe.exe")}
            paired = {name: str(root / "paired" / "bin" / f"{name}.exe") for name in TOOL_NAMES}
            also_paired = {name: str(root / "also-paired" / f"{name}.exe") for name in TOOL_NAMES}
            for path in (*split.values(), *paired.values(), *also_paired.values()):
                Path(path).touch()
            job = Job()

            def versions(command):
                path = Path(command[0])
                if path.read_text() == "invalid":
                    raise MergeError("not runnable")
                version = "8.0.1-essentials_build" if "paired" in path.parts else "9.0.1-full_build"
                return f"{path.stem} version {version}\nconfiguration: example"

            with patch("ffmpeg_tools.candidate_directories", return_value=[root, root / "paired", root / "also-paired"]), \
                    patch.object(job, "run", side_effect=versions):
                result = search_installations(root, split, job, lambda *_: None)
                self.assertEqual(result, [paired, also_paired])
                self.assertEqual(tool_versions(result[0], job), dict.fromkeys(TOOL_NAMES, "8.0.1-essentials_build"))
                Path(paired["ffprobe"]).write_text("invalid")
                self.assertEqual(search_installations(root, split, job, lambda *_: None), [also_paired])
                Path(also_paired["ffmpeg"]).write_text("invalid")
                self.assertEqual(search_installations(root, split, job, lambda *_: None), [split])

    def test_either_new_tool_replaces_the_other_with_its_sibling(self):
        with TemporaryDirectory() as folder:
            old, new = (Path(folder) / label for label in ("old", "new"))
            old.mkdir()
            new.mkdir()
            saved = {name: str(old / f"{name}.exe") for name in TOOL_NAMES}
            expected = {name: str(new / f"{name}.exe") for name in TOOL_NAMES}
            for path in (*saved.values(), *expected.values()):
                Path(path).touch()
            job = Job()
            with patch.object(job, "run", side_effect=lambda command: f"{command[0].stem} version 8.0.1") as run:
                for name in TOOL_NAMES:
                    with self.subTest(name=name):
                        values = {**saved, name: expected[name]}
                        self.assertEqual(configure_tools(values, saved, job), expected)
                        self.assertEqual(run.call_count, 2)
                        run.reset_mock()

    def test_missing_or_invalid_sibling_keeps_the_separately_configured_path(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            old_probe = root / "ffprobe.exe"
            old_probe.touch()
            new = root / "new"
            new.mkdir()
            new_ffmpeg = new / "ffmpeg.exe"
            new_ffmpeg.touch()
            saved = {"ffprobe": str(old_probe)}
            paths = {**saved, "ffmpeg": str(new_ffmpeg)}
            job = Job()
            with patch.object(job, "run", return_value="ffmpeg version 8.0.1"):
                self.assertEqual(configure_tools(paths, saved, job, selected="ffmpeg"), paths)
                (new / "ffprobe.exe").touch()
                self.assertEqual(configure_tools(paths, saved, job, selected="ffmpeg"), paths)


class OutputTest(unittest.TestCase):
    def test_numbered_output_skips_taken_names_even_during_publication(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            destination = root / "index-h264.MP4"
            first = root / "index-h264-001.MP4"
            second = root / "index-h264-002.MP4"
            destination.write_bytes(b"original")
            first.write_bytes(b"existing")
            temporary = root / "temporary.mp4"
            temporary.write_bytes(b"new export")

            def claim_numbered_name(path):
                occupied = original_exists(path)
                if path == second:
                    path.write_bytes(b"created by another job")
                return occupied

            original_exists = Path.exists
            with patch.object(Path, "exists", autospec=True, side_effect=claim_numbered_name):
                output = publish_output(temporary, destination, overwrite=False, numbered=True)
            self.assertEqual(output.name, "index-h264-003.MP4")
            self.assertEqual(output.read_bytes(), b"new export")
            self.assertEqual(first.read_bytes(), b"existing")
            self.assertEqual(second.read_bytes(), b"created by another job")
            self.assertEqual(destination.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
