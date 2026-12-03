"""Tkinter dialog for video and audio export parameters."""

import tkinter as tk
from tkinter import messagebox, ttk

from transcode import (
    AUDIO_CODECS, AUDIO_RATES, CHANNELS, FRAME_RATES, RESOLUTIONS, SAMPLE_RATES,
    VIDEO_CODECS, VIDEO_RATES, TranscodeSettings,
)


def settings_dialog(parent, current):
    window = tk.Toplevel(parent)
    window.withdraw()
    window.title("转码设置")
    window.transient(parent)
    content = ttk.Frame(window, padding=16)
    content.pack(fill="both", expand=True)
    video = ttk.LabelFrame(content, text="视频", padding=12)
    audio = ttk.LabelFrame(content, text="音频", padding=12)
    for column, group in enumerate((video, audio)):
        content.columnconfigure(column, weight=1)
        group.grid(row=0, column=column, sticky="nsew", padx=4)
        group.columnconfigure(1, weight=1)

    def field(group, row, name, items, value):
        ttk.Label(group, text=name + "：").grid(row=row, column=0, sticky="w", pady=5)
        variable = tk.StringVar(window, value=value)
        box = ttk.Combobox(
            group, textvariable=variable, values=tuple(items), state="readonly", width=19,
        )
        box.grid(row=row, column=1, sticky="ew", padx=(10, 0))
        return variable

    def label_for(values, value, default):
        return next((label for label, key in values.items() if key == value), default)

    def numeric_field(group, row, name, default, values, value):
        return field(group, row, name, (default, *map(str, values)), str(value) if value else default)

    original = "原始格式"
    video_codec = field(video, 0, "视频编码器", (original, *VIDEO_CODECS), label_for(VIDEO_CODECS, current.video_codec, original))
    size_label = "x".join(map(str, current.size)) if current.size else "原始大小"
    size = field(
        video, 1, "分辨率 (W × H)", ("原始大小", *RESOLUTIONS, "自定义"),
        size_label if not current.size or size_label in RESOLUTIONS else "自定义",
    )
    fps = numeric_field(video, 3, "帧率 (fps)", "原始帧率", FRAME_RATES, current.frame_rate)
    video_rate = numeric_field(video, 4, "码率 (Kbps)", "原始码率", VIDEO_RATES, current.video_rate)
    audio_codec = field(audio, 0, "音频编码器", (original, *AUDIO_CODECS), label_for(AUDIO_CODECS, current.audio_codec, original))
    channels = field(audio, 1, "声道", CHANNELS, label_for(CHANNELS, current.channels, "双声道"))
    sampling = numeric_field(audio, 3, "采样率 (Hz)", "原始采样率", SAMPLE_RATES, current.sample_rate)
    audio_rate = numeric_field(audio, 4, "比特率 (Kbps)", "原始比特率", AUDIO_RATES, current.audio_rate)

    dimensions = ttk.Frame(video)
    dimensions.grid(row=2, column=1, sticky="w", padx=(10, 0))
    width = tk.StringVar(window, value=current.size[0] if current.size else "")
    height = tk.StringVar(window, value=current.size[1] if current.size else "")
    width_entry = ttk.Entry(dimensions, textvariable=width, width=6)
    height_entry = ttk.Entry(dimensions, textvariable=height, width=6)
    width_entry.pack(side="left")
    ttk.Label(dimensions, text=" × ").pack(side="left")
    height_entry.pack(side="left")
    window.update_idletasks()
    for group in (video, audio):
        group.rowconfigure(2, minsize=dimensions.winfo_reqheight())

    def show_dimensions(*_):
        if size.get() == "自定义":
            dimensions.grid()
        else:
            dimensions.grid_remove()

    size.trace_add("write", show_dimensions)
    show_dimensions()
    result = None

    def accept():
        nonlocal result
        selected_size = None
        if size.get() == "自定义":
            try:
                selected_size = int(width.get()), int(height.get())
                if any(value <= 0 or value % 2 for value in selected_size):
                    raise ValueError
            except ValueError:
                messagebox.showerror("分辨率无效", "请输入大于零的偶数宽度和高度。", parent=window)
                return
        elif size.get() in RESOLUTIONS:
            selected_size = tuple(map(int, size.get().split("x")))

        def selected_number(variable):
            value = variable.get()
            return int(value) if value.isdigit() else None

        result = TranscodeSettings(
            video_codec=VIDEO_CODECS.get(video_codec.get()), size=selected_size,
            frame_rate=fps.get() if fps.get() in FRAME_RATES else None,
            video_rate=selected_number(video_rate), audio_codec=AUDIO_CODECS.get(audio_codec.get()),
            sample_rate=selected_number(sampling), channels=CHANNELS[channels.get()],
            audio_rate=selected_number(audio_rate),
        )
        window.destroy()

    buttons = ttk.Frame(content)
    buttons.grid(row=1, column=0, columnspan=2, sticky="e", pady=(12, 0))
    confirm = ttk.Button(buttons, text="确定", command=accept, default="active")
    confirm.pack(side="left", padx=(0, 6))
    ttk.Button(buttons, text="关闭", command=window.destroy).pack(side="left")
    confirm.bind("<Return>", lambda _: accept())
    window.bind("<Escape>", lambda _: window.destroy())
    window.resizable(False, False)
    parent.update_idletasks()
    x = parent.winfo_x() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
    y = parent.winfo_y() + (parent.winfo_height() - window.winfo_reqheight()) // 2
    window.geometry(f"+{x}+{y}")
    window.deiconify()
    window.update_idletasks()
    if not window.winfo_viewable():
        window.wait_visibility()
    window.grab_set()
    confirm.focus_set()
    window.wait_window()
    return result
