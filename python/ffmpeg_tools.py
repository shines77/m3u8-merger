"""Locate and validate external Windows FFmpeg installations."""

import os
from pathlib import Path

from merger import MergeError


def tools_in_directory(directory):
    for folder in (directory, directory / "bin"):
        pair = tuple(folder / name for name in ("ffmpeg.exe", "ffprobe.exe"))
        if all(path.is_file() for path in pair):
            return tuple(map(str, pair))
    return None


def validate_installation(directory, job):
    tools = tools_in_directory(directory)
    if not tools:
        raise MergeError("请选择同时包含 ffmpeg.exe 和 ffprobe.exe 的目录，或包含 bin 子目录的安装目录。")
    versions = []
    for name, tool in zip(("ffmpeg", "ffprobe"), tools):
        output = job.run([tool, "-version"]).split()
        if len(output) < 3 or output[:2] != [name, "version"]:
            raise MergeError(f"无法识别 {name}.exe 的版本。")
        versions.append(output[2])
    if versions[0] != versions[1]:
        raise MergeError("请选用同一套 FFmpeg 构建中的 ffmpeg.exe 和 ffprobe.exe。")
    return tools


def candidate_directories(app_dir):
    yield app_dir
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry.strip().strip('"'):
            yield Path(os.path.expandvars(entry.strip().strip('"')))
    local = os.environ.get("LOCALAPPDATA")
    program_files = os.environ.get("ProgramFiles")
    for base in filter(None, (local, program_files)):
        root = Path(base)
        winget = root / "Microsoft" / "WinGet"
        yield winget / "Links"
        yield from winget.glob("Packages/*ffmpeg*/*/bin")
        yield from root.glob("ffmpeg*")
    if program_files:
        yield from (Path(program_files) / "WinGet").glob("Packages/*ffmpeg*/*/bin")
    scoop = Path(os.environ.get("SCOOP") or Path.home() / "scoop")
    yield from scoop.glob("apps/ffmpeg*/current/bin")
    chocolatey = Path(os.environ.get("ChocolateyInstall") or Path(os.environ.get("ProgramData", "")) / "chocolatey")
    yield from chocolatey.glob("lib/ffmpeg*/tools/*/bin")
    if os.environ.get("SystemDrive"):
        yield Path(os.environ["SystemDrive"] + "\\") / "ffmpeg"


def search_installations(app_dir, job, progress):
    folders = {}
    for directory in candidate_directories(app_dir):
        job.check()
        if directory.is_absolute():
            folders.setdefault(str(directory).casefold(), directory)
    for index, directory in enumerate(folders.values(), 1):
        job.check()
        progress(index, len(folders))
        if not tools_in_directory(directory):
            continue
        try:
            return validate_installation(directory, job)
        except (MergeError, OSError):
            continue
    return None
