"""Regression test for independently encoded MPEG-TS segments."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from merger import Analysis, Job, MergeError, find_tools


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


if __name__ == "__main__":
    unittest.main()
