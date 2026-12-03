"""Locate and validate external Windows FFmpeg installations."""

import json
from itertools import chain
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


def read_tool_version(name, path, job):
    output = job.run([path, "-version"]).split()
    if len(output) < 3 or output[:2] != [name, "version"]:
        raise MergeError(f"无法识别 {name}.exe 的版本。")
    return output[2]


def tool_versions(tools, job):
    versions = {}
    for name, path in tools.items():
        try:
            versions[name] = read_tool_version(name, path, job)
        except (MergeError, OSError):
            versions[name] = "未知"
    return versions


def validate_tool(name, path, job):
    if path.name.casefold() != f"{name}.exe" or not path.is_file():
        raise MergeError(f"请选择有效的 {name}.exe 文件。")
    read_tool_version(name, path, job)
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
    yield from sorted(app_dir.glob("ffmpeg*"))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry.strip().strip('"'):
            yield Path(os.path.expandvars(entry.strip().strip('"')))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        winget = Path(local) / "Microsoft" / "WinGet"
        yield winget / "Links"
        yield from winget.glob("Packages/*ffmpeg*/*")
        yield from Path(local).glob("ffmpeg*")
    for variable in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        if not os.environ.get(variable):
            continue
        root = Path(os.environ[variable])
        yield from root.glob("*ffmpeg*")
        yield from root.glob("WinGet/Packages/*ffmpeg*/*")
        winget = root / "Microsoft" / "WinGet"
        yield winget / "Links"
        yield from winget.glob("Packages/*ffmpeg*/*")
    scoop = Path(os.environ.get("SCOOP") or Path.home() / "scoop")
    yield from scoop.glob("apps/ffmpeg*/current")
    chocolatey = Path(os.environ.get("ChocolateyInstall") or Path(os.environ.get("ProgramData", "")) / "chocolatey")
    yield from chocolatey.glob("lib/ffmpeg*/tools/*")
    if os.environ.get("SystemDrive"):
        yield Path(os.environ["SystemDrive"] + "\\") / "ffmpeg"


def search_installations(app_dir, current, job, progress):
    def runnable(name, path):
        try:
            return validate_tool(name, path, job)
        except (MergeError, OSError):
            return None

    def target(path):
        try:
            return Path(path).resolve(strict=True)
        except (OSError, RuntimeError):
            return Path(path)

    verified = {}
    for name, path in existing_tools(current).items():
        if runnable(name, Path(path)):
            verified[name] = path
    parents = [Path(path).parent for path in verified.values()]
    folders = {}
    for directory in chain(parents, candidate_directories(app_dir)):
        job.check()
        for folder in (directory, directory / "bin"):
            if folder.is_absolute() and folder.is_dir():
                folders.setdefault(os.path.normcase(os.path.normpath(folder)), folder)
    fallback = verified.copy()
    pairs = []
    targets = set()
    for index, folder in enumerate(folders.values(), 1):
        job.check()
        progress(index, len(folders))
        pair = {}
        for name in TOOL_NAMES:
            path = folder / f"{name}.exe"
            saved = verified.get(name)
            tool = saved if saved and Path(saved) == path else runnable(name, path)
            if tool:
                pair[name] = tool
                fallback.setdefault(name, tool)
        if len(pair) == len(TOOL_NAMES):
            key = tuple(target(pair[name]) for name in TOOL_NAMES)
            if key not in targets:
                targets.add(key)
                pairs.append(pair)
    return pairs or ([fallback] if fallback else [])
