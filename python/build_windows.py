"""Bundle the application and a static FFmpeg distribution into one Windows EXE."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

from merger import MergeError, find_tools


def main():
    parser = argparse.ArgumentParser(description="打包 Windows 单文件 EXE。")
    parser.add_argument("--ffmpeg-dir", type=Path, help="静态 FFmpeg 构建的 bin 目录，默认查找应用目录和 PATH。")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("请在 Windows 中运行此脚本。")

    root = Path(__file__).resolve().parent
    try:
        ffmpeg, ffprobe = (
            (args.ffmpeg_dir / "ffmpeg.exe", args.ffmpeg_dir / "ffprobe.exe")
            if args.ffmpeg_dir else find_tools()
        )
    except MergeError as exc:
        parser.error(str(exc))
    executables = [Path(path).resolve() for path in (ffmpeg, ffprobe)]
    for executable in executables:
        if not executable.is_file():
            parser.error(f"找不到 {executable}")

    distribution = executables[0].parent.parent
    work = root / ".build"
    work.mkdir(exist_ok=True)
    command = [
        sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noupx",
        "--name", "M3U8Merger", "--distpath", str(root / "dist"),
        "--workpath", str(work / "pyinstaller"), "--specpath", str(work),
    ]
    for executable in executables:
        command.extend(["--add-data", f"{executable}:."])
    for name in ("LICENSE", "README.txt"):
        notice = distribution / name
        if notice.is_file():
            command.extend(["--add-data", f"{notice}:licenses/ffmpeg"])
    command.append(str(root / "app.pyw"))
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
