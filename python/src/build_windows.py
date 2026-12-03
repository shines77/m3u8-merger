"""Build the bundled or lightweight Windows EXE."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

from merger import MergeError, find_tools


def main():
    parser = argparse.ArgumentParser(description="打包 Windows 单文件 EXE。")
    parser.add_argument("--ffmpeg-dir", type=Path, help="静态 FFmpeg 构建的 bin 目录，默认查找应用目录和 PATH。")
    parser.add_argument("--light", action="store_true", help="生成运行时使用外部 FFmpeg 的轻量版。")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("请在 Windows 中运行此脚本。")

    source = Path(__file__).resolve().parent
    root = source.parent
    icon = source / "res" / "app.ico"
    work = root / ".build"
    work.mkdir(exist_ok=True)
    command = [
        sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noupx",
        "--icon", str(icon), "--add-data", f"{icon}:res", "--collect-data", "tkinterdnd2",
        "--name", "M3U8Merger-Lite" if args.light else "M3U8Merger", "--distpath", str(root / "dist"),
        "--workpath", str(work / "pyinstaller"), "--specpath", str(work),
    ]
    if args.light:
        marker = work / "external-ffmpeg"
        marker.write_text("External FFmpeg build\n", encoding="utf-8")
        command.extend(["--add-data", f"{marker}:."])
    else:
        try:
            tools = (
                (args.ffmpeg_dir / "ffmpeg.exe", args.ffmpeg_dir / "ffprobe.exe")
                if args.ffmpeg_dir else find_tools()
            )
        except MergeError as exc:
            parser.error(str(exc))
        executables = [Path(path).resolve() for path in tools]
        for executable in executables:
            if not executable.is_file():
                parser.error(f"找不到 {executable}")
            command.extend(["--add-data", f"{executable}:."])
        distribution = executables[0].parent.parent
        for name in ("LICENSE", "README.txt"):
            notice = distribution / name
            if notice.is_file():
                command.extend(["--add-data", f"{notice}:licenses/ffmpeg"])
    command.append(str(source / "app.pyw"))
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
