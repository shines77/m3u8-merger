"""Regression tests using generated media."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from merger import Analysis, Job, MergeError, find_tools, publish_output
from transcode import TranscodeSettings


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
            analysis = Analysis(source, Job())
            try:
                analysis.export(output, analysis.programs[0], False, False, Job(), lambda _: None)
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


class TranscodeTest(unittest.TestCase):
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
