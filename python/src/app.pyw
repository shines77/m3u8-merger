"""Windows-friendly Tkinter entry point for the local HLS merger."""

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import struct
import sys
import threading
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk
from tkinterdnd2 import COPY, DND_FILES, REFUSE_DROP, TkinterDnD

from ffmpeg_tools import TOOL_NAMES, configure_tools, existing_tools, load_tools, search_installations, startup_tools, tool_versions
from media_summary import describe_media
from merger import Analysis, Cancelled, Job, MergeError, detect_hardware_encoders, find_tools
from transcode import ENCODER_PRESETS, H264_AAC, TranscodeSettings
from transcode_dialog import settings_dialog


COPY_MODE = "原样封装（推荐）"
PRESET_MODE = "转码为 H.264 / AAC"
CUSTOM_MODE = "自定义转码参数"
AUTO_PRESET = "自动(veryfast)"


def application_directory():
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def tool_ready_message(versions, issue, *, has_source=False):
    message = "FFmpeg 和 FFprobe 已就绪。"
    if not has_source:
        message += "请选择本地 M3U8 播放列表。"
    message += f"\nFFmpeg 版本：{versions['ffmpeg']}\nFFprobe 版本：{versions['ffprobe']}"
    return message + (f"\n{issue}" if issue else "")


def show_centered(root):
    if os.name == "nt":
        # Realize the decorated window without showing its initial position.
        root.attributes("-alpha", 0.0)
        root.deiconify()
        root.update_idletasks()
        try:
            center_on_pointer_monitor(root)
        finally:
            root.attributes("-alpha", 1.0)
    else:
        root.update_idletasks()
        x = max(0, (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2)
        y = max(0, (root.winfo_screenheight() - root.winfo_reqheight()) // 2)
        root.geometry(f"+{x}+{y}")
        root.deiconify()


def center_on_pointer_monitor(root):
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                    ("flags", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32")
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]

    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    monitor = user32.MonitorFromPoint(point, 2)  # MONITOR_DEFAULTTONEAREST
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    window = user32.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
    bounds = wintypes.RECT()
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)) or not user32.GetWindowRect(window, ctypes.byref(bounds)):
        return
    work = info.work
    x = work.left + max(0, (work.right - work.left - (bounds.right - bounds.left)) // 2)
    y = work.top + max(0, (work.bottom - work.top - (bounds.bottom - bounds.top)) // 2)
    user32.SetWindowPos(window, None, x, y, 0, 0, 0x0015)  # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE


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


def choose_tool_set(root, candidates):
    window = tk.Toplevel(root)
    window.withdraw()
    window.title("选择 FFmpeg 工具套件")
    window.transient(root)
    window.minsize(640, 300)
    panel = ttk.Frame(window, padding=10)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(0, weight=1)
    panel.rowconfigure(0, weight=1)
    panel.rowconfigure(1, weight=1)

    columns = ("ffmpeg", "ffprobe", "hardware")
    listing = ttk.Treeview(panel, columns=columns, show="headings", selectmode="browse", height=6)
    listing.grid(row=0, column=0, sticky="nsew")
    for name, caption, width in zip(columns, ("FFmpeg 版本", "FFprobe 版本", "硬件编码"), (244, 244, 90)):
        listing.heading(name, text=caption, anchor="w")
        listing.column(name, width=width, minwidth=width)
    scroll = ttk.Scrollbar(panel, orient="vertical", command=listing.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    listing.configure(yscrollcommand=scroll.set)
    for index, (_, versions, (hardware, _)) in enumerate(candidates):
        listing.insert("", "end", iid=str(index), values=(versions["ffmpeg"], versions["ffprobe"], "可用" if hardware else "不可用"))

    details = tk.Text(panel, height=5, width=68, wrap="char", padx=5, pady=4, font="TkDefaultFont")
    details.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
    detail_scroll = ttk.Scrollbar(panel, orient="vertical", command=details.yview)
    detail_scroll.grid(row=1, column=1, sticky="ns", pady=(8, 0))
    details.configure(yscrollcommand=detail_scroll.set)

    def show_details(_=None):
        selected = listing.selection()
        if not selected:
            return
        paths, versions, (hardware, issue) = candidates[int(selected[0])]
        encoders = "、".join(hardware.values())
        lines = [f"FFmpeg {versions['ffmpeg']}：{paths['ffmpeg']}", f"FFprobe {versions['ffprobe']}：{paths['ffprobe']}",
                 f"硬件编码：{encoders or '不可用'}"]
        if issue:
            lines.append(issue)
        details.configure(state="normal")
        details.delete("1.0", "end")
        details.insert("1.0", "\n".join(lines))
        details.configure(state="disabled")

    chosen = None

    def confirm(_=None):
        nonlocal chosen
        selected = listing.selection()
        if selected:
            chosen = candidates[int(selected[0])]
            window.destroy()

    footer = ttk.Frame(panel)
    footer.grid(row=2, column=0, columnspan=2, sticky="e", pady=(10, 0))
    ttk.Button(footer, text="确定", command=confirm).pack(side="left", padx=(0, 6))
    ttk.Button(footer, text="取消", command=window.destroy).pack(side="left")
    listing.selection_set("0")
    listing.focus("0")
    listing.bind("<<TreeviewSelect>>", show_details)
    listing.bind("<Double-1>", confirm)
    window.bind("<Return>", confirm)
    window.bind("<Escape>", lambda _: window.destroy())
    show_details()
    window.update_idletasks()
    x = max(0, root.winfo_rootx() + (root.winfo_width() - window.winfo_reqwidth()) // 2)
    y = max(0, root.winfo_rooty() + (root.winfo_height() - window.winfo_reqheight()) // 2)
    window.geometry(f"+{x}+{y}")
    window.deiconify()
    window.grab_set()
    listing.focus_set()
    root.wait_window(window)
    return chosen


class MergerWindow:
    def __init__(self, root, light=False):
        self.root = root
        self.analysis = None
        self.job = None
        self.closing = False
        self.confirming_close = False
        self.events = queue.Queue()
        self.source = tk.StringVar()
        self.destination = tk.StringVar()
        self.program = tk.StringVar()
        self.mode = tk.StringVar(value=COPY_MODE)
        self.transcode_settings = TranscodeSettings()
        self.hardware = {}
        self.use_hardware = tk.BooleanVar(value=False)
        self.preset = tk.StringVar(value=AUTO_PRESET)
        self.progress_value = 0.0
        self.export_duration = 0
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
        self.last_tool_edited = None
        self.tools_buttons = ()
        self.tool_paths = {}
        self.tool_entries = {}
        try:
            saved_directory = self.playlist_history.read_text(encoding="utf-8")
            self.playlist_directory = Path(saved_directory) if saved_directory else application_directory()
        except (OSError, UnicodeError):
            self.playlist_directory = application_directory()

        bits = struct.calcsize("P") * 8
        root.title(f"M3U8 转 MP4{' · 轻量版' if light else ''} (Python {bits} 位版)")
        icon = Path(__file__).with_name("res") / "app.ico"
        if os.name == "nt" and icon.is_file():
            root.iconbitmap(default=str(icon))
        root.minsize(650, 330)
        root.columnconfigure(0, weight=1)
        form = ttk.LabelFrame(root, text="转换任务", padding=(10, 2))
        form.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
        form.columnconfigure(1, weight=1)
        self.source_entry, self.source_button = self.path_field(form, 0, "播放列表", self.source, self.pick_source)
        self.output_entry, self.output_button = self.path_field(
            form, 3, "输出文件", self.destination, self.pick_output, show_tail=True,
        )
        self.scan_button = ttk.Button(form, text="分析列表", command=self.analyze)
        self.scan_button.grid(row=0, column=3, padx=(6, 0))
        ttk.Label(form, text="画质与轨道：").grid(row=1, column=0, sticky="e", pady=7)
        self.program_box = ttk.Combobox(form, textvariable=self.program, state="disabled")
        self.program_box.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(6, 0))
        ttk.Label(form, text="导出模式：").grid(row=2, column=0, sticky="e", pady=7)
        self.mode_box = ttk.Combobox(
            form, textvariable=self.mode, values=(COPY_MODE, PRESET_MODE, CUSTOM_MODE), state="readonly"
        )
        self.mode_box.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(6, 0))
        self.settings_button = ttk.Button(form, text="设置…", command=self.configure_transcode)
        self.settings_button.grid(row=2, column=3, padx=(6, 0))
        self.folder_button = ttk.Button(
            form, text="打开文件夹", command=lambda: self.open_export(folder=True), state="disabled",
        )
        self.folder_button.grid(row=3, column=3, padx=(6, 0))
        field_groups = [form]
        if light:
            tools = ttk.LabelFrame(root, text="媒体工具", padding=(10, 2))
            tools.grid(row=1, column=0, sticky="ew", padx=12, pady=(8, 0))
            tools.columnconfigure(1, weight=1)
            self.add_tools_controls(tools)
            field_groups.append(tools)

        progress = ttk.LabelFrame(root, text="转换进度", padding=(10, 8))
        progress.grid(row=2, column=0, sticky="ew", padx=12, pady=(8, 0))
        progress.columnconfigure(1, weight=1)
        ttk.Label(progress, text="进度：").grid(row=0, column=0, sticky="e")
        bar_frame = ttk.Frame(progress)
        bar_frame.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=(0, 6))
        self.bar = ttk.Progressbar(bar_frame, maximum=100)
        bar_frame.configure(height=max(19, self.bar.winfo_reqheight()))
        self.bar.place(relwidth=1, relheight=1)
        style = ttk.Style(root)
        background = style.lookup("Horizontal.TProgressbar", "troughcolor") or root.cget("background")
        border = style.lookup("Horizontal.TProgressbar", "bordercolor") or "#bcbcbc"
        foreground = style.lookup("TLabel", "foreground") or "black"
        self.progress_canvas = tk.Canvas(bar_frame, background=background, borderwidth=0, highlightthickness=1,
                                         highlightbackground=border, highlightcolor=border)
        self.progress_canvas.place(relwidth=1, relheight=1)
        self.progress_fill = self.progress_canvas.create_rectangle(0, 0, 0, 0, fill="#84bff0", width=0)
        self.progress_text = self.progress_canvas.create_text(0, 0, text="0.0 %", fill=foreground,
                                                              font="TkDefaultFont")
        self.progress_canvas.bind("<Configure>", lambda _: self.draw_progress())
        ttk.Label(progress, text="信息提示：").grid(row=1, column=0, sticky="ne")
        style.configure("Error.TLabel", foreground="#c00000")
        style.configure("Export.TLabel", foreground="#0051b5")
        self.status_label = ttk.Label(progress, textvariable=self.status, width=1)
        self.status_label.grid(row=1, column=1, sticky="ew", padx=(6, 0))
        warning_label = ttk.Label(progress, textvariable=self.warning, width=1)
        warning_label.grid(row=2, column=1, sticky="ew", padx=(6, 0))
        for label in (self.status_label, warning_label):
            label.bind("<Configure>", lambda event: event.widget.configure(wraplength=event.width))
        field_groups.append(progress)
        caption_width = max(
            child.winfo_reqwidth() for group in field_groups for child in group.grid_slaves(column=0)
        )
        for group in field_groups:
            group.columnconfigure(0, minsize=caption_width)

        footer = ttk.Frame(root, padding=(12, 8, 12, 12))
        footer.grid(row=3, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self.hardware_box = ttk.Checkbutton(footer, text="编码时启用硬件加速", variable=self.use_hardware, state="disabled")
        self.hardware_box.grid(row=0, column=0, sticky="w", padx=(0, 8))
        presets = ttk.Frame(footer)
        presets.grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(presets, text="编码预设：").pack(side="left")
        combo_font = font.Font(root=root, font=style.lookup("TCombobox", "font") or "TkTextFont")
        digit = max(1, combo_font.measure("0"))
        longest = max(combo_font.measure(value) for value in (AUTO_PRESET, *ENCODER_PRESETS))
        self.preset_box = ttk.Combobox(presets, textvariable=self.preset, values=(AUTO_PRESET, *ENCODER_PRESETS),
                                      width=(longest + digit - 1) // digit, state="readonly")
        self.preset_box.pack(side="left")
        self.close_button = ttk.Button(footer, text="关闭窗口", command=self.request_close)
        self.close_button.grid(row=0, column=1, padx=(0, 6))
        self.play_button = ttk.Button(footer, text="播放 MP4", command=self.open_export, state="disabled")
        self.play_button.grid(row=0, column=2, padx=(0, 6))
        self.export_button = ttk.Button(footer, text="导出 MP4", command=self.export, state="disabled")
        self.export_button.grid(row=0, column=3, padx=(0, 6))
        self.quick_export_button = ttk.Button(footer, text="快速导出 MP4", command=lambda: self.export(quick=True),
                                              state="disabled")
        self.quick_export_button.grid(row=0, column=4)
        self.source.trace_add("write", self.source_changed)
        self.mode.trace_add("write", self.suggest_output)
        for name, field in self.tool_paths.items():
            field.trace_add("write", lambda *_, tool=name: self.tool_path_changed(tool))
        self.program_box.bind("<<ComboboxSelected>>", self.program_changed)
        self.source_entry.bind("<Return>", lambda _: self.analyze() if self.job is None else None)
        root.protocol("WM_DELETE_WINDOW", self.request_close)
        root.drop_target_register(DND_FILES)
        root.dnd_bind("<<Drop>>", self.drop_source)
        self.poll_timer = root.after(80, self.poll)
        self.startup_prompt = root.after_idle(self.check_startup_tools)

    def check_startup_tools(self):
        self.startup_prompt = None
        if self.light:
            def work(job):
                tools = startup_tools(self.tools, application_directory(), job, self.legacy_tool_directory())
                return self.inspect_external_tools(tools, job)

            self.start_job("startup_tools", "正在检查工具配置和硬件编码支持…", work, animated=True)
        else:
            def work(job):
                try:
                    tools = dict(zip(TOOL_NAMES, find_tools()))
                except MergeError as exc:
                    return {}, {}, str(exc)
                _, versions, (hardware, issue) = self.inspect_external_tools(tools, job)
                return versions, hardware, issue

            self.start_job("hardware", "正在检查硬件编码支持…", work, animated=True)

    @staticmethod
    def probe_hardware(ffmpeg, job):
        issues = []
        hardware = detect_hardware_encoders(ffmpeg, job, issues.append)
        return hardware, issues[0] if issues and not hardware else ""

    def inspect_external_tools(self, tools, job):
        return tools, tool_versions(tools, job), self.probe_hardware(tools.get("ffmpeg"), job)

    def legacy_tool_directory(self):
        return None if getattr(sys, "frozen", False) else application_directory().parent

    def add_tools_controls(self, form):
        self.tools = load_tools(self.tools_history)
        buttons = []
        for row, (name, label) in enumerate(zip(TOOL_NAMES, ("FFmpeg", "FFprobe"))):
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
        search.grid(row=0, column=3, padx=(6, 0))
        self.tools_buttons = (*buttons, search)

    def entered_tools(self):
        values = {name: field.get().strip().strip('"') for name, field in self.tool_paths.items()}
        return {name: value for name, value in values.items() if value}

    def tool_path_changed(self, name):
        self.last_tool_edited = name
        self.refresh_export_button()
        if self.job is None and self.entered_tools() != self.tools:
            self.set_status("按 Enter 应用工具路径，或点击「分析列表」。")

    def apply_tools(self, values, selected=None):
        if self.job is None:
            selected = selected or self.changed_tool(values)
            def work(job):
                tools = configure_tools(values, self.tools, job, selected)
                return self.inspect_external_tools(tools, job)

            self.start_job("tools", "正在验证工具路径…", work, animated=True)

    def changed_tool(self, values):
        name = self.last_tool_edited
        return name if values.get(name) != self.tools.get(name) else None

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
            "搜索 FFmpeg 工具",
            "要搜索已安装的 FFmpeg 和 FFprobe 吗？\n"
            "将检查 PATH、应用目录和常见安装位置。也可以直接输入路径或点击「选择」。",
            default=messagebox.YES, parent=self.root,
        )
        if approved:
            values = self.entered_tools()
            selected = self.changed_tool(values)
            previous = (self.status.get(), self.status_label.cget("style"))

            def work(job):
                current = values
                if values != self.tools:
                    try:
                        current = configure_tools(values, self.tools, job, selected)
                    except (MergeError, OSError):
                        pass  # Search can recover from invalid manually entered paths.
                choices = search_installations(
                    application_directory(), current, job,
                    lambda index, total: self.events.put(("search_progress", (index, total))),
                )
                inspected = []
                for index, tools in enumerate(choices, 1):
                    self.events.put(("search_probe", (index, len(choices))))
                    inspected.append(self.inspect_external_tools(tools, job))
                return inspected, values, previous

            self.start_job("search_results", "正在搜索 FFmpeg…", work, animated=True)
        elif len(self.tools) < len(TOOL_NAMES):
            self.set_status("请输入缺少的工具路径，或点击「选择」。")

    def apply_search_result(self, candidates, original, previous):
        if not candidates:
            self.set_status("未找到可运行的 FFmpeg 或 FFprobe。")
            return
        choice = choose_tool_set(self.root, candidates) if len(candidates) > 1 else candidates[0]
        if choice is None:
            self.set_status(*previous)
            return
        paths, _, _ = choice
        if original and any(Path(original.get(name, "")) != Path(paths.get(name, "")) for name in TOOL_NAMES):
            prompt = (
                f"是否要将 FFmpeg.exe 由 “{original.get('ffmpeg', '未设置')}” 替换为 “{paths.get('ffmpeg', '未设置')}” ，\n"
                f"并将 FFprobe.exe 由 “{original.get('ffprobe', '未设置')}” 替换为 “{paths.get('ffprobe', '未设置')}”？"
            )
            if not messagebox.askyesno("确认工具路径", prompt, default=messagebox.NO, parent=self.root):
                self.set_status(*previous)
                return
        self.start_job("searched_tools", "正在应用所选工具路径…", lambda _: choice, animated=True)

    def path_field(self, form, row, caption, value, command, *, button_text="浏览…", show_tail=False):
        ttk.Label(form, text=caption + "：").grid(row=row, column=0, sticky="e", pady=7)
        entry = ttk.Entry(form, textvariable=value)
        entry.grid(row=row, column=1, sticky="ew", padx=(6, 6))
        if show_tail:
            entry.bind("<FocusOut>", lambda _: entry.xview_moveto(1.0))
            entry.bind(
                "<Configure>", lambda _: entry.xview_moveto(1.0) if str(entry.tk.call("focus")) != str(entry) else None,
            )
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
            self.select_source(Path(path))

    def drop_source(self, event):
        if self.job or self.closing or self.root.grab_current():
            return REFUSE_DROP
        paths = self.root.tk.splitlist(event.data)
        if len(paths) != 1:
            error = ("无法打开播放列表", "请一次拖入一个播放列表文件。")
        else:
            path = Path(paths[0])
            if path.suffix.lower() not in {".m3u8", ".m3u"}:
                error = ("不支持的文件格式", "请拖入 .m3u8 或 .m3u 播放列表文件。")
            elif not path.is_file():
                error = ("无法打开播放列表", "请选择存在的播放列表文件。")
            else:
                self.root.after_idle(self.select_source, path)
                return COPY
        self.root.after_idle(self.report_error, *error)
        return REFUSE_DROP

    def select_source(self, path):
        if self.job or self.closing:
            return
        self.playlist_directory = path.parent
        try:
            self.playlist_history.parent.mkdir(parents=True, exist_ok=True)
            self.playlist_history.write_text(str(self.playlist_directory), encoding="utf-8")
        except OSError:
            pass
        self.source.set(str(path))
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
        self.clear_analysis()
        self.mode.set(COPY_MODE)

    def clear_analysis(self):
        if self.analysis:
            self.analysis.close()
            self.analysis = None
        self.program.set("")
        self.program_box["values"] = ()
        self.warning.set("")
        self.update_progress(0)
        self.set_status("请选择本地 M3U8 播放列表，或输入路径后点击「分析列表」。")
        self.refresh_controls()

    def program_changed(self, *_, tool_notice=""):
        selected = self.program_box.current()
        if not self.analysis or selected < 0:
            return
        program = self.analysis.programs[selected]
        self.suggest_output()
        segments = program["segments"]
        media = describe_media(
            segments.duration or self.analysis.duration,
            segments.size if segments.count else None, program["streams"], self.analysis.sampled_rates,
        )
        prefix = f"{tool_notice}\n" if tool_notice else ""
        self.set_status(
            f"{prefix}分析完成，共 {len(self.analysis.programs)} 个可选节目。\n"
            f"节目 {program['program_id'] + 1}：一共 {segments.describe()}，{media}"
        )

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
        self.preset_box["state"] = "disabled" if busy else "readonly"
        self.close_button["state"] = "disabled" if busy else "normal"
        can_play = not busy and self.last_export is not None and hasattr(os, "startfile")
        self.play_button["state"] = "normal" if can_play else "disabled"
        self.folder_button["state"] = "normal" if can_play else "disabled"

    def refresh_export_button(self):
        entered = self.entered_tools()
        ready = self.analysis and self.job is None and entered == self.tools
        for button in (self.export_button, self.quick_export_button):
            button["state"] = "normal" if ready else "disabled"
        hardware_ready = self.hardware and self.job is None and entered.get("ffmpeg") == self.tools.get("ffmpeg")
        self.hardware_box["state"] = "normal" if hardware_ready else "disabled"

    def analyze(self, tool_notice=""):
        path = Path(self.source.get().strip().strip('"'))
        if not path.is_file():
            self.report_error("无法分析", "请选择存在的播放列表文件。")
            return
        self.clear_analysis()
        self.suggest_output()
        tools = None
        if self.light:
            values = self.entered_tools()
            if values != self.tools:
                self.apply_tools(values)
                return
            current = existing_tools(self.tools)
            if len(current) < len(TOOL_NAMES):
                self.set_status("请先输入 FFmpeg 和 FFprobe 的路径，或使用「选择」和「搜索」。")
                return
            tools = tuple(current[name] for name in TOOL_NAMES)
        def work(job):
            analysis = Analysis(path, job, tools, progress=lambda value: self.events.put(("analysis_progress", value)))
            return analysis, tool_notice

        self.start_job("analyzed", "正在分析播放列表…", work, animated=False)

    def export(self, quick=False):
        value = self.destination.get().strip().strip('"')
        path = Path(value)
        if not value or path.suffix.lower() != ".mp4" or not path.parent.is_dir() or path.is_dir():
            self.report_error("无法导出", "请选择一个输出目录已存在的 .mp4 文件路径。")
            return
        overwrite = numbered = False
        if path.exists() or path.is_symlink():
            choice = messagebox.askyesnocancel(
                "输出文件已存在", f"{path}\n\n选「是」覆盖原文件，选「否」使用递增文件名。",
                default=messagebox.NO, parent=self.root,
            )
            if choice is None:
                return
            overwrite, numbered = choice, not choice
        analysis = self.analysis
        program = analysis.programs[self.program_box.current()]
        settings = self.active_settings()
        self.export_duration = program["segments"].duration or analysis.duration
        preset = self.preset.get() if self.preset_box.current() > 0 else None
        hardware = self.hardware if self.use_hardware.get() else None

        def work(job):
            export = analysis.fast_export_mp4 if quick else analysis.export
            output, details = export(
                path, program, settings, overwrite, job,
                lambda seconds: self.events.put(("progress", seconds)),
                lambda label: self.events.put(("status", label)),
                numbered=numbered, inspect=True, preset=preset, hardware=hardware,
            )
            return output, details, program["segments"]

        label = "正在快速导出 MP4…" if quick else "正在导出 MP4…"
        self.start_job("exported", label, work, animated=not self.export_duration)

    def open_export(self, folder=False):
        path = self.last_export
        if path is None:
            return
        target = path.parent if folder else path
        if not (target.is_dir() if folder else target.is_file()):
            self.report_error("无法打开", "输出文件或文件夹已移动或删除。")
            return
        try:
            os.startfile(str(target), "open")
        except OSError as exc:
            self.report_error("无法打开", f"Windows 无法打开所选路径。\n{exc}")

    def set_status(self, text, style="TLabel"):
        self.status_label.configure(style=style)
        self.status.set(text)

    def report_error(self, title, text):
        self.set_status(text, "Error.TLabel")
        messagebox.showerror(title, text, parent=self.root)

    def update_progress(self, value):
        self.progress_value = value
        self.draw_progress()

    def draw_progress(self):
        canvas = self.progress_canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        canvas.coords(self.progress_fill, 1, 1, 1 + max(0, width - 2) * self.progress_value / 100, height - 1)
        canvas.coords(self.progress_text, width / 2, height / 2)
        canvas.itemconfigure(self.progress_text, text=f"{self.progress_value:.1f} %")

    def start_job(self, event, label, work, animated):
        job = self.job = Job()
        self.refresh_controls()
        self.set_status(label, "Export.TLabel" if event == "exported" else "TLabel")
        self.update_progress(0)
        if animated:
            self.bar.configure(mode="indeterminate", value=0)
            self.bar.tkraise()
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

    def poll(self):
        self.poll_timer = None
        # Native message boxes can run Tk timers while the close choice is pending.
        while not self.confirming_close and not self.events.empty():
            event, value = self.events.get_nowait()
            if event == "status":
                if not self.closing:
                    self.set_status(value, "Export.TLabel")
                continue
            if event == "search_progress":
                if not self.closing:
                    index, total = value
                    self.set_status(f"正在搜索 FFmpeg · 正在检查 {index}/{total} 个目录")
                continue
            if event == "search_probe":
                if not self.closing:
                    index, total = value
                    self.set_status(f"正在检测第 {index}/{total} 套工具的版本和硬件编码支持…")
                continue
            if event == "analysis_progress":
                self.update_progress(value)
                continue
            if event == "progress":
                if self.export_duration:
                    self.update_progress(max(self.progress_value, min(99.9, value / self.export_duration * 100)))
                continue
            self.job = None
            self.bar.stop()
            if self.closing:
                if event == "analyzed":
                    value[0].close()
                self.close()
                return
            tk.Misc.tkraise(self.progress_canvas)  # Canvas.tkraise raises items within the canvas.
            if event == "analyzed":
                self.analysis, tool_notice = value
                self.program_box["values"] = [program_label(program) for program in self.analysis.programs]
                self.program_box.current(0)
                self.warning.set("\n".join(self.analysis.warnings))
                self.program_changed(tool_notice=tool_notice)
            elif event == "exported":
                self.last_export, details, segments = value
                media = describe_media(**details, prefix="MP4 ")
                self.set_status(f"已导出 “{self.last_export}”，合并了 {segments.describe()}，{media}", "Export.TLabel")
            elif event == "hardware":
                versions, self.hardware, issue = value
                self.use_hardware.set(bool(self.hardware))
                self.set_status(tool_ready_message(versions, issue) if versions else issue,
                                "TLabel" if versions else "Error.TLabel")
            elif event == "search_results":
                self.update_progress(100)
                self.apply_search_result(*value)
            elif event in {"tools", "startup_tools", "searched_tools"}:
                value, versions, (hardware, issue) = value
                default_hardware = (event != "tools" or not self.hardware
                                    or Path(self.tools.get("ffmpeg", "")) != Path(value.get("ffmpeg", "")))
                self.hardware = hardware
                if default_hardware or not hardware:
                    self.use_hardware.set(bool(hardware))
                if value != self.tools and self.analysis:
                    self.clear_analysis()
                self.tools = value
                for name in TOOL_NAMES:
                    self.tool_paths[name].set(value.get(name, ""))
                    self.tool_entries[name].xview_moveto(1.0)
                self.last_tool_edited = None
                try:
                    self.tools_history.parent.mkdir(parents=True, exist_ok=True)
                    self.tools_history.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
                except OSError:
                    pass
                missing = [f"{name}.exe" for name in TOOL_NAMES if name not in value]
                if missing:
                    self.set_status(f"请输入 {' 和 '.join(missing)} 的路径，或点击「选择」。")
                    if event == "startup_tools" and not self.closing:
                        self.startup_prompt = self.root.after_idle(self.search_tools)
                else:
                    has_source = Path(self.source.get().strip().strip('"')).is_file()
                    message = tool_ready_message(versions, issue, has_source=has_source)
                    if has_source:
                        self.analyze(message if event == "searched_tools" else "")
                    else:
                        self.set_status(message)
            elif event == "cancelled":
                self.set_status("操作已取消。")
            else:
                self.report_error("处理失败", value)
            if self.job is None:
                self.update_progress(100 if event in {"exported", "analyzed", "search_results", "searched_tools"} else 0)
            self.refresh_controls()
        self.poll_timer = self.root.after(80, self.poll)

    def request_close(self):
        if self.closing or self.confirming_close:
            return
        if self.job:
            self.confirming_close = True
            try:
                approved = messagebox.askyesno(
                    "关闭窗口", "正在运行中，关闭会丢失数据，确定要退出吗？",
                    default=messagebox.NO, parent=self.root,
                )
            finally:
                self.confirming_close = False
            if approved:
                self.closing = True
                self.job.cancel()
                self.set_status("正在停止当前操作并关闭窗口…")
            return
        self.close()

    def close(self):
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
    root = TkinterDnD.Tk()
    root.withdraw()
    MergerWindow(root, light=light)
    show_centered(root)
    root.mainloop()
