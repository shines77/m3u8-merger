"""Windows-friendly Tkinter entry point for the local HLS merger."""

import argparse
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ffmpeg_tools import TOOL_NAMES, configure_tools, existing_tools, load_tools, search_installations, startup_tools
from merger import Analysis, Cancelled, Job
from transcode import H264_AAC, TranscodeSettings
from transcode_dialog import settings_dialog


COPY_MODE = "原样封装"
PRESET_MODE = "转码为 H.264 / AAC"
CUSTOM_MODE = "自定义转码"


def application_directory():
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def program_label(program):
    tracks = []
    for stream in program["streams"]:
        kind = stream["codec_type"]
        codec = stream.get("codec_name", "未知").upper()
        if kind == "video":
            tracks.append(f'{stream.get("width", 0)}×{stream.get("height", 0)} {codec}')
        elif kind == "audio":
            language = stream.get("tags", {}).get("language")
            tracks.append(f"{codec} 音频" + (f"（{language}）" if language else ""))
        elif kind == "subtitle" and stream.get("codec_name") in {"webvtt", "mov_text"}:
            tracks.append("文本字幕")
    bitrate = int(program.get("tags", {}).get("variant_bitrate", "0"))
    if bitrate:
        tracks.append(f"{bitrate / 1000:,.0f} kb/s")
    return f'节目 {program["program_id"] + 1} · ' + " / ".join(tracks)


class MergerWindow:
    def __init__(self, root, light=False):
        self.root = root
        self.analysis = None
        self.job = None
        self.closing = False
        self.events = queue.Queue()
        self.source = tk.StringVar()
        self.destination = tk.StringVar()
        self.program = tk.StringVar()
        self.mode = tk.StringVar(value=COPY_MODE)
        self.transcode_settings = TranscodeSettings()
        self.status = tk.StringVar(value="请选择本地 M3U8 播放列表。")
        self.warning = tk.StringVar()
        self.suggested_output = ""
        self.last_export = None
        app_data = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        preferences = app_data / "M3U8Merger"
        self.playlist_history = preferences / "last-playlist-directory.txt"
        self.tools_history = preferences / "ffmpeg-tools.json"
        self.light = light
        self.tools = {}
        self.tools_buttons = ()
        self.tool_paths = {}
        self.tool_entries = {}
        try:
            saved_directory = self.playlist_history.read_text(encoding="utf-8")
            self.playlist_directory = Path(saved_directory) if saved_directory else application_directory()
        except (OSError, UnicodeError):
            self.playlist_directory = application_directory()

        root.title("本地 M3U8 转 MP4 · 轻量版" if light else "本地 M3U8 转 MP4")
        root.minsize(650, 370)
        root.columnconfigure(0, weight=1)
        ttk.Label(root, text="本地 M3U8 转 MP4", font=("Microsoft YaHei UI", 20, "bold")).grid(
            row=0, column=0, sticky="w", padx=24, pady=(20, 16)
        )
        form = ttk.Frame(root, padding=(24, 0))
        form.grid(row=1, column=0, sticky="ew")
        form.columnconfigure(1, weight=1)
        self.source_entry, self.source_button = self.path_field(form, 0, "播放列表", self.source, self.pick_source)
        self.output_entry, self.output_button = self.path_field(
            form, 3, "输出文件", self.destination, self.pick_output, show_tail=True,
        )
        self.scan_button = ttk.Button(form, text="分析列表", command=self.analyze)
        self.scan_button.grid(row=0, column=3, padx=(6, 0))
        ttk.Label(form, text="画质与轨道").grid(row=1, column=0, sticky="w", pady=7)
        self.program_box = ttk.Combobox(form, textvariable=self.program, state="disabled")
        self.program_box.grid(row=1, column=1, columnspan=3, sticky="ew", padx=(10, 0))
        ttk.Label(form, text="导出模式").grid(row=2, column=0, sticky="w", pady=7)
        self.mode_box = ttk.Combobox(
            form, textvariable=self.mode, values=(COPY_MODE, PRESET_MODE, CUSTOM_MODE), state="readonly"
        )
        self.mode_box.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(10, 0))
        self.settings_button = ttk.Button(form, text="设置…", command=self.configure_transcode)
        self.settings_button.grid(row=2, column=3, padx=(6, 0))
        if light:
            self.add_tools_controls(form)

        footer = ttk.Frame(root, padding=(24, 14, 24, 20))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self.bar = ttk.Progressbar(footer, maximum=100)
        self.bar.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 9))
        ttk.Label(footer, textvariable=self.status, wraplength=590).grid(row=1, column=0, columnspan=4, sticky="w")
        ttk.Label(footer, textvariable=self.warning, foreground="#855300", wraplength=590).grid(
            row=2, column=0, columnspan=4, sticky="w"
        )
        self.folder_button = ttk.Button(
            footer, text="打开输出文件夹", command=lambda: self.open_export(folder=True), state="disabled",
        )
        self.folder_button.grid(row=3, column=0, sticky="e", padx=(0, 6), pady=(12, 0))
        self.play_button = ttk.Button(footer, text="播放 MP4", command=self.open_export, state="disabled")
        self.play_button.grid(row=3, column=1, padx=(0, 6), pady=(12, 0))
        self.cancel_button = ttk.Button(footer, text="取消", command=self.cancel, state="disabled")
        self.cancel_button.grid(row=3, column=2, padx=(0, 6), pady=(12, 0))
        self.export_button = ttk.Button(footer, text="导出 MP4", command=self.export, state="disabled")
        self.export_button.grid(row=3, column=3, pady=(12, 0))
        self.source.trace_add("write", self.source_changed)
        self.mode.trace_add("write", self.suggest_output)
        for field in self.tool_paths.values():
            field.trace_add("write", self.tool_path_changed)
        self.program_box.bind("<<ComboboxSelected>>", self.suggest_output)
        self.source_entry.bind("<Return>", lambda _: self.analyze() if self.job is None else None)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_timer = root.after(80, self.poll)
        self.startup_prompt = root.after_idle(self.check_startup_tools) if light else None

    def check_startup_tools(self):
        self.startup_prompt = None
        self.start_job(
            "startup_tools", "正在检查工具配置…",
            lambda job: startup_tools(self.tools, application_directory(), job), animated=True,
        )

    def add_tools_controls(self, form):
        self.tools = load_tools(self.tools_history)
        buttons = []
        for row, (name, label) in enumerate(zip(TOOL_NAMES, ("FFmpeg", "FFprobe")), 4):
            field = tk.StringVar(value=self.tools.get(name, ""))
            entry, button = self.path_field(
                form, row, label, field, lambda tool=name: self.choose_tool(tool),
                button_text="选择…", show_tail=True,
            )
            entry.bind("<Return>", lambda _, tool=name: self.apply_tools(self.entered_tools(), tool))
            self.tool_paths[name] = field
            self.tool_entries[name] = entry
            buttons.append(button)
        search = ttk.Button(form, text="搜索…", command=self.search_tools)
        search.grid(row=4, column=3, padx=(6, 0))
        self.tools_buttons = (*buttons, search)

    def entered_tools(self):
        values = {name: field.get().strip().strip('"') for name, field in self.tool_paths.items()}
        return {name: value for name, value in values.items() if value}

    def tool_path_changed(self, *_):
        self.refresh_export_button()
        if self.job is None and self.entered_tools() != self.tools:
            self.status.set("按 Enter 应用工具路径，或点击「分析列表」。")

    def apply_tools(self, values, selected=None):
        if self.job is None:
            self.start_job(
                "tools", "正在验证工具路径…",
                lambda job: configure_tools(values, self.tools, job, selected), animated=True,
            )

    def choose_tool(self, name):
        values = self.entered_tools()
        recent = values.get(name) or next(iter(values.values()), None)
        initial = Path(recent).parent if recent else application_directory()
        filename = f"{name}.exe"
        selected = filedialog.askopenfilename(
            parent=self.root, title=f"选择 {filename}", initialdir=str(initial), initialfile=filename,
            filetypes=[(filename, filename), ("可执行文件", "*.exe")],
        )
        if selected:
            values[name] = selected
            self.apply_tools(values, name)

    def search_tools(self):
        if self.job or self.closing:
            return
        approved = messagebox.askyesno(
            "搜索 FFmpeg",
            "要搜索已安装的 FFmpeg 和 FFprobe 吗？\n"
            "将检查 PATH、应用目录和常见安装位置。也可以直接输入路径或点击「选择」。",
            parent=self.root,
        )
        if approved:
            values = self.entered_tools()

            def work(job):
                current = configure_tools(values, self.tools, job) if values != self.tools else self.tools
                return search_installations(
                    application_directory(), current, job,
                    lambda index, total: self.events.put(("search_progress", (index, total))),
                )
            self.start_job("tools", "正在搜索 FFmpeg…", work, animated=False)
        elif len(self.tools) < len(TOOL_NAMES):
            self.status.set("请输入缺少的工具路径，或点击「选择」。")

    def path_field(self, form, row, caption, value, command, *, button_text="浏览…", show_tail=False):
        ttk.Label(form, text=caption).grid(row=row, column=0, sticky="w", pady=7)
        entry = ttk.Entry(form, textvariable=value)
        entry.grid(row=row, column=1, sticky="ew", padx=(10, 6))
        if show_tail:
            entry.bind("<FocusOut>", lambda _: entry.xview_moveto(1.0))
            entry.bind("<Configure>", lambda _: entry.xview_moveto(1.0) if self.root.focus_get() != entry else None)
        button = ttk.Button(form, text=button_text, command=command)
        button.grid(row=row, column=2)
        return entry, button

    def pick_source(self):
        initial_directory = self.playlist_directory if self.playlist_directory.is_dir() else application_directory()
        path = filedialog.askopenfilename(
            parent=self.root, initialdir=str(initial_directory),
            filetypes=[("HLS 播放列表", "*.m3u8 *.m3u"), ("所有文件", "*")],
        )
        if path:
            self.playlist_directory = Path(path).parent
            try:
                self.playlist_history.parent.mkdir(parents=True, exist_ok=True)
                self.playlist_history.write_text(str(self.playlist_directory), encoding="utf-8")
            except OSError:
                pass
            self.source.set(path)
            self.analyze()

    def pick_output(self):
        current = Path(self.destination.get())
        path = filedialog.asksaveasfilename(
            parent=self.root, initialdir=str(current.parent), initialfile=current.name,
            defaultextension=".mp4", filetypes=[("MP4 文件", "*.mp4")], confirmoverwrite=False,
        )
        if path:
            self.destination.set(path)
            self.output_entry.xview_moveto(1.0)

    def configure_transcode(self):
        chosen = settings_dialog(self.root, self.transcode_settings)
        if chosen is not None:
            self.transcode_settings = chosen
            self.mode.set(CUSTOM_MODE)

    def active_settings(self):
        return {PRESET_MODE: H264_AAC, CUSTOM_MODE: self.transcode_settings}.get(self.mode.get())

    def suggest_output(self, *_):
        source = self.source.get().strip().strip('"')
        if not source or (self.destination.get() and self.destination.get() != self.suggested_output):
            return
        path = Path(source)
        settings = self.active_settings()
        codec = settings.video_codec if settings else None
        if self.analysis and self.program_box.current() >= 0:
            program = self.analysis.programs[self.program_box.current()]
            if not any(stream["codec_type"] == "video" for stream in program["streams"]):
                codec = None
        suffix = f"-{codec}" if codec else ""
        if path.name:
            self.suggested_output = str(path.with_name(f"{path.stem}{suffix}.mp4"))
            self.destination.set(self.suggested_output)
            self.output_entry.xview_moveto(1.0)

    def source_changed(self, *_):
        if self.analysis:
            self.analysis.close()
            self.analysis = None
        self.program.set("")
        self.program_box["values"] = ()
        self.warning.set("")
        self.bar["value"] = 0
        self.status.set("请选择本地 M3U8 播放列表，或输入路径后点击「分析列表」。")
        self.refresh_controls()

    def refresh_controls(self):
        busy = self.job is not None
        for widget in (
            self.source_entry, self.source_button, self.scan_button,
            self.output_entry, self.output_button, self.settings_button,
            *self.tools_buttons, *self.tool_entries.values(),
        ):
            widget["state"] = "disabled" if busy else "normal"
        self.program_box["state"] = "readonly" if self.analysis and not busy else "disabled"
        self.mode_box["state"] = "disabled" if busy else "readonly"
        self.refresh_export_button()
        self.cancel_button["state"] = "normal" if busy else "disabled"
        can_play = not busy and self.last_export is not None and hasattr(os, "startfile")
        self.play_button["state"] = "normal" if can_play else "disabled"
        self.folder_button["state"] = "normal" if can_play else "disabled"

    def refresh_export_button(self):
        ready = self.analysis and self.job is None and self.entered_tools() == self.tools
        self.export_button["state"] = "normal" if ready else "disabled"

    def analyze(self):
        path = Path(self.source.get().strip().strip('"'))
        if not path.is_file():
            messagebox.showerror("无法分析", "请选择存在的播放列表文件。", parent=self.root)
            return
        self.source_changed()
        self.suggest_output()
        tools = None
        if self.light:
            values = self.entered_tools()
            if values != self.tools:
                self.apply_tools(values)
                return
            current = existing_tools(self.tools)
            if len(current) < len(TOOL_NAMES):
                self.status.set("请先输入 FFmpeg 和 FFprobe 的路径，或使用「选择」和「搜索」。")
                return
            tools = tuple(current[name] for name in TOOL_NAMES)
        self.start_job("analyzed", "正在分析播放列表…", lambda job: Analysis(path, job, tools), animated=True)

    def export(self):
        value = self.destination.get().strip().strip('"')
        path = Path(value)
        if not value or path.suffix.lower() != ".mp4" or not path.parent.is_dir() or path.is_dir():
            messagebox.showerror("无法导出", "请选择一个输出目录已存在的 .mp4 文件路径。", parent=self.root)
            return
        overwrite = numbered = False
        if path.exists() or path.is_symlink():
            choice = messagebox.askyesnocancel(
                "输出文件已存在", f"{path}\n\n选「是」覆盖原文件，选「否」使用递增文件名。",
                default=messagebox.CANCEL, parent=self.root,
            )
            if choice is None:
                return
            overwrite, numbered = choice, not choice
        analysis = self.analysis
        program = analysis.programs[self.program_box.current()]
        settings = self.active_settings()

        def work(job):
            return analysis.export(
                path, program, settings, overwrite, job,
                lambda seconds: self.events.put(("progress", seconds)),
                lambda label: self.events.put(("status", label)),
                numbered=numbered,
            )

        self.start_job("exported", "正在导出 MP4…", work, animated=analysis.duration is None)

    def open_export(self, folder=False):
        path = self.last_export
        if path is None:
            return
        target = path.parent if folder else path
        if not (target.is_dir() if folder else target.is_file()):
            messagebox.showerror("无法打开", "输出文件或文件夹已移动或删除。", parent=self.root)
            return
        try:
            os.startfile(str(target), "open")
        except OSError as exc:
            messagebox.showerror("无法打开", f"Windows 无法打开所选路径。\n{exc}", parent=self.root)

    def start_job(self, event, label, work, animated):
        job = self.job = Job()
        self.refresh_controls()
        self.status.set(label)
        self.bar.configure(mode="indeterminate" if animated else "determinate", value=0)
        if animated:
            self.bar.start(15)
        self.root.update_idletasks()

        def run():
            try:
                self.events.put((event, work(job)))
            except Cancelled:
                self.events.put(("cancelled", None))
            except Exception as exc:
                self.events.put(("failed", str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def cancel(self):
        self.job.cancel()
        self.cancel_button["state"] = "disabled"
        self.status.set("正在取消…")

    def poll(self):
        self.poll_timer = None
        while not self.events.empty():
            event, value = self.events.get_nowait()
            if event == "status":
                self.status.set(value)
                continue
            if event == "search_progress":
                index, total = value
                self.status.set(f"正在搜索 FFmpeg · 正在检查 {index}/{total} 个目录")
                self.bar["value"] = 100 * index / total
                continue
            if event == "progress":
                if self.analysis.duration:
                    self.bar["value"] = max(self.bar["value"], min(99, value / self.analysis.duration * 100))
                continue
            self.job = None
            self.bar.stop()
            finished = event == "exported" or (event == "tools" and value)
            self.bar.configure(mode="determinate", value=100 if finished else 0)
            if event == "analyzed":
                self.analysis = value
                self.program_box["values"] = [program_label(program) for program in value.programs]
                self.program_box.current(0)
                self.suggest_output()
                self.warning.set("\n".join(value.warnings))
                duration = f"，约 {value.duration:.1f} 秒" if value.duration else ""
                self.status.set(f"分析完成，共 {len(value.programs)} 个可选节目{duration}。")
            elif event == "exported":
                self.last_export = value
                self.status.set(f"已导出 {value}")
            elif event in {"tools", "startup_tools"}:
                if value != self.tools and self.analysis:
                    self.source_changed()
                self.tools = value
                for name in TOOL_NAMES:
                    self.tool_paths[name].set(value.get(name, ""))
                    self.tool_entries[name].xview_moveto(1.0)
                try:
                    self.tools_history.parent.mkdir(parents=True, exist_ok=True)
                    self.tools_history.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
                except OSError:
                    pass
                missing = [f"{name}.exe" for name in TOOL_NAMES if name not in value]
                if missing:
                    self.status.set(f"请输入 {' 和 '.join(missing)} 的路径，或点击「选择」。")
                    if event == "startup_tools" and not self.closing:
                        self.startup_prompt = self.root.after_idle(self.search_tools)
                elif not self.closing and Path(self.source.get().strip().strip('"')).is_file():
                    self.analyze()
                else:
                    self.status.set("FFmpeg 和 FFprobe 已就绪。请选择本地 M3U8 播放列表。")
            elif event == "cancelled":
                self.status.set("操作已取消。")
            else:
                self.status.set("处理失败。")
                if not self.closing:
                    messagebox.showerror("处理失败", value, parent=self.root)
            if self.closing:
                self.close()
                return
            self.refresh_controls()
        self.poll_timer = self.root.after(80, self.poll)

    def close(self):
        if self.job:
            self.closing = True
            self.cancel()
            return
        if self.analysis:
            self.analysis.close()
        for timer in (self.poll_timer, self.startup_prompt):
            if timer is not None:
                self.root.after_cancel(timer)
        self.root.destroy()


if __name__ == "__main__":
    light = Path(__file__).with_name("external-ffmpeg").is_file()
    if not getattr(sys, "frozen", False):
        parser = argparse.ArgumentParser(description="本地 M3U8 转 MP4")
        parser.add_argument("--light", action="store_true", help="验证使用外部工具的轻量版界面")
        light = parser.parse_args().light
    root = tk.Tk()
    MergerWindow(root, light=light)
    root.mainloop()
