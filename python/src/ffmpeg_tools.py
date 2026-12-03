"""Locate and validate external Windows FFmpeg installations."""

import json
import os
from pathlib import Path

from merger import MergeError


TOOL_NAMES = ("ffmpeg", "ffprobe")


def existing_tools(values):
    tools = {}
    for name in TOOL_NAMES:
        value = values.get(name)
        if isinstance(value, str) and value:
            path = Path(value)
            if path.is_absolute() and path.name.casefold() == f"{name}.exe" and path.is_file():
                tools[name] = str(path)
    return tools


def load_tools(path):
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        try:
            directory = path.with_name("ffmpeg-directory.txt").read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return {}
        values = {name: str(Path(directory) / f"{name}.exe") for name in TOOL_NAMES} if directory else {}
    except (OSError, ValueError):
        return {}
    return existing_tools(values) if isinstance(values, dict) else {}


def validate_tool(name, path, job):
    if path.name.casefold() != f"{name}.exe" or not path.is_file():
        raise MergeError(f"请选择有效的 {name}.exe 文件。")
    output = job.run([path, "-version"]).split()
    if len(output) < 3 or output[:2] != [name, "version"]:
        raise MergeError(f"无法识别 {name}.exe 的版本。")
    return str(path)


def startup_tools(current, app_dir, job, legacy_dir=None):
    result = {}
    for name in TOOL_NAMES:
        executable = f"{name}.exe"
        for path in (current.get(name), app_dir / executable, legacy_dir / executable if legacy_dir else None):
            if not path:
                continue
            try:
                result[name] = validate_tool(name, Path(path), job)
                break
            except (MergeError, OSError):
                continue
    return result


def configure_tools(values, current, job, selected=None):
    paths = {name: Path(values[name]).absolute() for name in TOOL_NAMES if values.get(name)}
    if selected is None:
        selected = next((name for name, path in paths.items() if current.get(name) != str(path)), None)
    tools = {}
    rejected_sibling = None
    if selected in paths:
        tools[selected] = validate_tool(selected, paths[selected], job)
        other = next(name for name in TOOL_NAMES if name != selected)
        sibling = paths[selected].with_name(f"{other}.exe")
        try:
            tools[other] = validate_tool(other, sibling, job)
        except (MergeError, OSError):
            rejected_sibling = sibling
        else:
            return tools
    existing = existing_tools(current)
    for name, path in paths.items():
        if name == selected or path == rejected_sibling:
            continue
        if current.get(name) == str(path):
            if name in existing:
                tools[name] = existing[name]
        else:
            tools[name] = validate_tool(name, path, job)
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


def search_installations(app_dir, current, job, progress):
    tools = existing_tools(current)
    if len(tools) == len(TOOL_NAMES):
        return tools
    folders = {}
    for directory in candidate_directories(app_dir):
        job.check()
        if directory.is_absolute():
            folders.setdefault(str(directory).casefold(), directory)
    for index, directory in enumerate(folders.values(), 1):
        job.check()
        progress(index, len(folders))
        for name in TOOL_NAMES:
            if name in tools:
                continue
            for folder in (directory, directory / "bin"):
                executable = folder / f"{name}.exe"
                if not executable.is_file():
                    continue
                try:
                    tools[name] = validate_tool(name, executable, job)
                    break
                except (MergeError, OSError):
                    continue
        if len(tools) == len(TOOL_NAMES):
            break
    return tools
