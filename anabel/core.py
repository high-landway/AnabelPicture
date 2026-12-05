"""AnabelPicture — core 相关功能"""
from __future__ import annotations

import io
import json
import math
import os
import re
import sys
import time
import zipfile

import numpy as np
import tkinter as tk
from tkinter import messagebox, filedialog, colorchooser, simpledialog, ttk
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageTk

from .const import (APP_TITLE, BG, PANEL, LINE, INK, DIM, CYAN, MAG,
                    NATO, WP, NEU, SEA)
from .layer import Layer
import psd_io

# 程序根目录（anabel 包的上一级），不受模块文件位置影响
_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class CoreMixin:
    def __init__(self):
        tk.Tk.__init__(self)
        self.title(APP_TITLE)
        self.geometry("1500x950")
        self.configure(bg=BG)

        self.doc_w = 0
        self.doc_h = 0
        self.layers = []
        self.active = 0
        self.zoom = 1.0
        self.ox = 0.0
        self.oy = 0.0

        self.tool = "pan"
        self.color = NATO
        self.brush = 24
        self.hardness = 1.0
        self.opacity = 1.0
        self.color_tol = 36
        self.cerase_size = 60          # 色擦独立笔刷尺寸
        self.bucket_tol = 32
        self.use_fake_alpha = False
        self.fake_alpha_color = (255, 255, 255)
        self.fake_alpha_tol = 24
        self.color_erase_invert = False
        self.palette = []

        self.brush_img = None     # L 模式的笔刷蒙版（None = 内置笔刷）
        self.brush_kind = "round"   # round / pixel / binary / custom
        self.custom_brushes = []    # [{name, path, mask}]
        self.brush_name = "圆形"
        self._tip_cache = None
        self.fullscreen = False
        self.crop_mode = False
        self.pending_action = None
        self.stroke_region = None
        self._content_version = 0
        self._flat_cache = None
        self._flat_key = None
        self._last_render_t = 0.0
        self._pending_render = False
        self._plate_below = None
        self._plate_above = None
        self._plate_keys = None
        self._loading = False
        self._load_total = 0
        self._load_done = 0
        self._decoded_bytes = 0
        self._mem_limit = 900 * 1024 * 1024
        self._upgrade_view_only = False
        self._upgrade_queue = []
        self._upgrade_scale = 1.0
        self._upgrade_mode = False
        self.rect_purpose = "sel"
        self._content_version = 0
        self._flat_cache = None
        self._flat_key = None
        self._last_render_t = 0.0
        self._pending_render = False
        self._plate_below = None
        self._plate_above = None
        self._plate_keys = None
        self._loading = False
        self._load_total = 0
        self._load_done = 0
        self._decoded_bytes = 0
        self._mem_limit = 900 * 1024 * 1024
        self._upgrade_view_only = False
        self._upgrade_queue = []
        self._upgrade_scale = 1.0
        self.sel = None           # (x0,y0,x1,y1) doc coords
        self.drag = None
        self.drag_mode = None
        self.last_doc = None

        self.ref_img = None
        self.ref_on_canvas = False
        self.ref_pos = [0.0, 0.0]      # 参考图左上角（文档坐标）
        self.ref_scale = 1.0
        self.mode = "split"
        self.ref_alpha = 0.55

        self.undo_stack = []
        self.redo_stack = []
        self.clip_img = None
        self.preview_img = None      # 提取预览覆盖层（RGBA，整幅）

        self._set_window_icon()
        self.load_text_cfg()
        self._build_ui()
        self.load_palette()
        self.redraw_palette()
        self.load_custom_brushes()
        self.load_last_dir()
        self._show_tool_options()
        self.bind_all("<Control-z>", lambda e: self.undo())
        self.bind_all("<Control-y>", lambda e: self.redo())
        self.bind_all("<F11>", self.toggle_fullscreen)
        self.bind_all("<F1>", lambda e: self.show_help())
        for key in ("<Left>", "<Right>", "<Up>", "<Down>"):
            self.bind_all(key, self._arrow_nudge)
        self.bind_all("<Control-d>", lambda e: self.layer_dup())
        self.bind_all("<Escape>", self._on_escape)
        self.bind_all("<Return>", lambda e: self._on_enter())
        self.after(60, self.redraw)

    @staticmethod
    def app_dir():
        if getattr(sys, "frozen", False):
            return os.path.dirname(os.path.abspath(sys.executable))
        return _APP_DIR

    @staticmethod
    def data_dir():
        base = CoreMixin.app_dir()
        target = os.path.join(base, "AnabelPictureData")
        try:
            os.makedirs(target, exist_ok=True)
            probe = os.path.join(target, ".writable")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            return target
        except Exception as ex:
            # 绝不写到 C 盘用户目录：程序目录不可写时明确提示
            try:
                messagebox.showwarning(
                    "无法写入程序目录",
                    "程序所在文件夹不可写：\n%s\n\n%s\n\n"
                    "请把 AnabelPicture 整个文件夹移动到可写位置（例如 D 盘）再运行。"
                    % (target, ex))
            except Exception:
                pass
            return target

    @staticmethod
    def palette_path():
        return os.path.join(CoreMixin.data_dir(), "palette.json")

    def load_palette(self):
        try:
            with open(self.palette_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                self.palette = [c for c in data if isinstance(c, str) and len(c) == 7][:32]
        except Exception:
            self.palette = []

    def save_palette(self):
        try:
            with open(self.palette_path(), "w", encoding="utf-8") as f:
                json.dump(self.palette, f)
        except Exception:
            pass

    def add_palette_color(self, hexcolor):
        hexcolor = hexcolor.lower()
        if hexcolor in self.palette:
            self.palette.remove(hexcolor)
        self.palette.insert(0, hexcolor)
        self.palette = self.palette[:24]
        self.save_palette()
        self.redraw_palette()

    def redraw_palette(self):
        for w in self.palette_frame.winfo_children():
            w.destroy()
        for i, c in enumerate(self.palette):
            b = tk.Button(self.palette_frame, bg=c, width=2, relief="flat", bd=0,
                          command=lambda c=c: self.set_color(c))
            b.grid(row=i // 8, column=i % 8, padx=1, pady=1)

    def clear_palette(self):
        self.palette = []
        self.save_palette()
        self.redraw_palette()

    def _on_fake_alpha(self):
        self.use_fake_alpha = bool(self.fake_alpha_var.get())
        if self.use_fake_alpha:
            self.toast("已开启：接近 %s 的像素将被视作透明" % ("#%02x%02x%02x" % tuple(self.fake_alpha_color)))
        else:
            self.toast("已关闭“视作透明色”")

    def _pick_fake_alpha(self):
        self.toast("点击图像上要视作透明的颜色（通常是背景色）")
        def cb(c):
            self.fake_alpha_color = tuple(int(v) for v in c[:3])
            self.fa_sw.configure(bg="#%02x%02x%02x" % self.fake_alpha_color)
            self.fake_alpha_var.set(True)
            self.use_fake_alpha = True
            self.toast("背景透明色已设为 %s（已自动开启）" % ("#%02x%02x%02x" % self.fake_alpha_color))
        self._pick_cb = cb

    def pick_from_canvas(self):
        """一次性吸管：点图中任意位置取色，写入当前颜色并加入调色板。"""
        self.toast("点击图像上要吸取的颜色")
        def cb(c):
            hexv = "#%02x%02x%02x" % (int(c[0]), int(c[1]), int(c[2]))
            self.set_color(hexv)
            self.add_palette_color(hexv)
        self._pick_cb = cb

    def _set_window_icon(self):
        try:
            import base64 as _b64, io as _io
            data = _b64.b64decode(_ICON_B64)
            img = Image.open(_io.BytesIO(data)).convert("RGBA")
            self._icon_photo = ImageTk.PhotoImage(img)
            self.iconphoto(True, self._icon_photo)
        except Exception:
            pass

    def _build_ui(self):
        top = tk.Frame(self, bg=PANEL, height=44)
        top.pack(side="top", fill="x")
        self.top_bar = top
        def btn(parent, text, cmd, w=10):
            b = tk.Button(parent, text=text, command=cmd, bg="#1a2338", fg=INK,
                          activebackground="#0d3b52", activeforeground="#d8fbff",
                          relief="flat", bd=0, padx=8, pady=5, width=w,
                          highlightthickness=1, highlightbackground=LINE)
            b.pack(side="left", padx=3, pady=6)
            return b

        def menubtn(parent, text, items, w=10):
            mb = tk.Menubutton(parent, text=text, bg="#1a2338", fg=INK,
                               activebackground="#0d3b52", activeforeground="#d8fbff",
                               relief="flat", bd=0, padx=8, pady=5, width=w,
                               highlightthickness=1, highlightbackground=LINE)
            mb.pack(side="left", padx=3, pady=6)
            m = tk.Menu(mb, tearoff=0, bg="#131c2e", fg=INK,
                        activebackground="#0d3b52", activeforeground="#d8fbff")
            for label, cmd in items:
                m.add_command(label=label, command=cmd)
            mb.configure(menu=m)
            return mb, m
        btn(top, "打开地图", self.open_map)
        btn(top, "打开 PSD…", self.open_psd)
        btn(top, "导入图层", self.import_layer)
        btn(top, "打开参考图", self.open_ref)
        btn(top, "清除参考图", self.clear_ref)
        tk.Frame(top, bg=LINE, width=1).pack(side="left", fill="y", padx=6, pady=8)
        self.decode_menu, self.decode_menu_obj = menubtn(
            top, "解码 ▾",
            [("当前图层 → 原分辨率", self.decode_active_full),
             ("视野内图层 → 原分辨率", self.decode_view_full),
             ("全部图层 → 原分辨率（很慢）", self.decode_all_full),
             ("停止解码", self.cancel_decode)])

        self.extract_menu, self.extract_menu_obj = menubtn(
            top, "高级提取 ▾",
            [("提取河流…", lambda: self.extract_dialog("river")),
             ("提取国界…", lambda: self.extract_dialog("border")),
             ("提取海岸线…", self.coastline_dialog)])

        btn(top, "高级筛选…", self.filter_dialog)
        self.crop_btn = btn(top, "裁剪选区", self.start_crop)
        btn(top, "颜色转透明…", self.color_to_alpha_dialog)
        btn(top, "一键换色…", self.replace_color_dialog)
        btn(top, "线条清晰化", self.sharpen_lines)
        self.size_menu, self.size_menu_obj = menubtn(
            top, "大小 ▾",
            [("图像大小…（缩放内容）", self.image_size_dialog),
             ("画布大小…（不缩放内容）", self.canvas_size_dialog)])
        self.export_btn = btn(top, "导出…", self.export_dialog)
        tk.Frame(top, bg=LINE, width=1).pack(side="left", fill="y", padx=6, pady=8)
        self.window_menu, self.window_menu_obj = menubtn(
            top, "窗口 ▾",
            [("适应窗口", self.fit_view),
             ("全屏 / 退出全屏 (F11)", self.toggle_fullscreen)])

        # 底部状态栏（toast 显示在这里）
        statusbar = tk.Frame(self, bg="#0c1424")
        statusbar.pack(side="bottom", fill="x")
        tk.Button(statusbar, text="说明 / 快捷键 (F1)", command=self.show_help,
                  bg="#1a2338", fg="#d8fbff", relief="flat", bd=0, padx=10, pady=2,
                  font=("Microsoft YaHei", 9),
                  activebackground="#0d3b52", activeforeground="#ffffff").pack(side="right", padx=6, pady=2)
        self.status = tk.Label(statusbar, text="", bg="#0c1424", fg=DIM, anchor="w",
                               padx=10, pady=3, font=("Microsoft YaHei", 9))
        self.status.pack(side="left", fill="x", expand=True)

        # left tool panel
        left = tk.Frame(self, bg=PANEL, width=196)
        left.pack(side="left", fill="y")
        self.left_bar = left
        left.pack_propagate(False)

        # —— 顶部固定：撤销 / 重做 ——
        toprow = tk.Frame(left, bg=PANEL)
        toprow.pack(fill="x", padx=8, pady=(10, 4))
        toprow.columnconfigure(0, weight=1)
        toprow.columnconfigure(1, weight=1)
        tk.Button(toprow, text="撤销", command=self.undo, bg="#1a2338", fg=INK, relief="flat",
                  bd=0, pady=5).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        tk.Button(toprow, text="重做", command=self.redo, bg="#1a2338", fg=INK, relief="flat",
                  bd=0, pady=5).grid(row=0, column=1, sticky="ew", padx=(3, 0))
        tk.Frame(left, bg=LINE, height=1).pack(fill="x", padx=8, pady=4)

        # —— 工具选择 ——
        tk.Label(left, text="工具", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10, pady=(2, 2))
        tf = tk.Frame(left, bg=PANEL); tf.pack(fill="x", padx=8)
        for col in range(3):
            tf.columnconfigure(col, weight=1)
        self.tool_btns = {}
        tools = (("平移", "pan"), ("画笔", "brush"), ("橡皮", "eraser"),
                 ("色擦", "color_erase"), ("吸色", "pick"), ("框选", "rect"),
                 ("拖参考", "ref_move"), ("油漆桶", "bucket"), ("蒙版", "mask_tool"),
                 ("移动层", "move_layer"), ("缩放层", "scale_layer"),
                 ("文字", "text"))
        for idx, (name, key) in enumerate(tools):
            b = tk.Button(tf, text=name, command=lambda k=key: self.set_tool(k),
                          bg="#1a2338", fg=INK, relief="flat", bd=0, pady=4)
            b.grid(row=idx // 3, column=idx % 3, padx=2, pady=2, sticky="ew")
            self.tool_btns[key] = b
        try:
            self.tool_btns["brush"].bind("<Button-3>", self.brush_menu)
        except Exception:
            pass

        tk.Frame(left, bg=LINE, height=1).pack(fill="x", padx=8, pady=6)
        self.opt_holder = tk.Frame(left, bg=PANEL)
        self.opt_holder.pack(fill="x")

        # —— 工具专属选项面板（按需显示） ——
        self.opt_frames = {}

        # 画笔 / 橡皮
        f = tk.Frame(self.opt_holder, bg=PANEL)
        tk.Label(f, text="笔刷粗细", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10)
        self.size_var = tk.IntVar(value=self.brush)
        tk.Scale(f, from_=1, to=300, orient="horizontal", variable=self.size_var,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "brush", int(float(v)))).pack(fill="x", padx=8)
        tk.Label(f, text="不透明度", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10, pady=(4, 0))
        self.op_var = tk.IntVar(value=100)
        tk.Scale(f, from_=1, to=100, orient="horizontal", variable=self.op_var,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "opacity", float(v) / 100)).pack(fill="x", padx=8)
        self.brush_label = tk.Label(f, text="当前笔刷：圆形", bg=PANEL, fg=DIM, anchor="w")
        self.brush_label.pack(fill="x", padx=10, pady=(4, 0))
        tk.Button(f, text="选择笔刷（右键也可）", command=lambda: self.brush_menu(
            type("E", (), {"x_root": self.winfo_pointerx(), "y_root": self.winfo_pointery()})()),
            bg="#1a2338", fg=INK, relief="flat", bd=0, pady=4).pack(fill="x", padx=8, pady=2)
        tk.Button(f, text="导入笔刷…", command=self.load_brush, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=4).pack(fill="x", padx=8, pady=2)
        tk.Button(f, text="导入 .abr 笔刷集…", command=self.load_abr, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=4).pack(fill="x", padx=8, pady=2)
        self.opt_frames["brush"] = f

        # 色擦
        f = tk.Frame(self.opt_holder, bg=PANEL)
        tk.Label(f, text="色擦大小", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10)
        self.cerase_size_var = tk.IntVar(value=self.cerase_size)
        tk.Scale(f, from_=1, to=400, orient="horizontal", variable=self.cerase_size_var,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "cerase_size", max(1, int(float(v))))).pack(fill="x", padx=8)
        tk.Label(f, text="色擦容差", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10)
        self.ctol_var = tk.IntVar(value=36)
        tk.Scale(f, from_=0, to=160, orient="horizontal", variable=self.ctol_var,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "color_tol", int(float(v)))).pack(fill="x", padx=8)
        tk.Button(f, text="吸取要擦的颜色", command=self.pick_from_canvas, bg="#1a2338",
                  fg=INK, relief="flat", bd=0, pady=3).pack(fill="x", padx=8, pady=(2, 0))
        self.cerase_invert = tk.BooleanVar(value=False)
        tk.Checkbutton(f, text="反选：保护该颜色，擦掉其他", variable=self.cerase_invert,
                       command=self._on_cerase_invert, bg=PANEL, fg=INK, selectcolor="#1a2338",
                       activebackground=PANEL, anchor="w",
                       font=("Microsoft YaHei", 9)).pack(fill="x", padx=6)
        self.opt_frames["color_erase"] = f

        # 油漆桶
        f = tk.Frame(self.opt_holder, bg=PANEL)
        tk.Label(f, text="油漆桶容差", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10)
        self.btol_var = tk.IntVar(value=32)
        tk.Scale(f, from_=0, to=160, orient="horizontal", variable=self.btol_var,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "bucket_tol", int(float(v)))).pack(fill="x", padx=8)
        self.bucket_layer_only = tk.BooleanVar(value=True)
        tk.Checkbutton(f, text="只按当前图层判断边界", variable=self.bucket_layer_only,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL,
                       font=("Microsoft YaHei", 9)).pack(anchor="w", padx=8, pady=(2, 0))
        tk.Label(f, text="勾选：其他图层画的内容不会挡住填充\n"
                         "取消：按整幅画面颜色判断（旧行为）",
                 bg=PANEL, fg=DIM, font=("Microsoft YaHei", 8),
                 justify="left", anchor="w").pack(fill="x", padx=10, pady=(0, 4))
        self.opt_frames["bucket"] = f

        # 蒙版
        f = tk.Frame(self.opt_holder, bg=PANEL)
        tk.Button(f, text="创建蒙版…", command=self.mask_dialog, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", bd=0, pady=5).pack(fill="x", padx=8, pady=2)
        tk.Button(f, text="移除当前层蒙版", command=self.clear_mask, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=4).pack(fill="x", padx=8, pady=2)
        tk.Label(f, text="蒙版限制笔刷不越线", bg=PANEL, fg=DIM,
                 font=("Microsoft YaHei", 9), anchor="w").pack(fill="x", padx=10, pady=4)
        self.opt_frames["mask_tool"] = f

        f = tk.Frame(self.opt_holder, bg=PANEL)
        tk.Label(f, text="拖动 = 移动当前图层在画布上的位置\n"
                         "方向键 = 微调 1 像素\nShift+方向键 = 微调 10 像素",
                 bg=PANEL, fg=DIM, justify="left",
                 font=("Microsoft YaHei", 9)).pack(fill="x", padx=10, pady=6)
        self.opt_frames["move_layer"] = f

        f = tk.Frame(self.opt_holder, bg=PANEL)
        tk.Label(f, text="左右拖动 = 缩放当前图层（以中心为准）\n"
                         "Shift+拖动 = 只按水平/垂直一轴缩放\n"
                         "精确数值：图层右键 →「图层大小…」",
                 bg=PANEL, fg=DIM, justify="left",
                 font=("Microsoft YaHei", 9)).pack(fill="x", padx=10, pady=6)
        self.opt_frames["scale_layer"] = f

        # 文字
        f = tk.Frame(self.opt_holder, bg=PANEL)
        self.build_text_options(f)
        self.opt_frames["text"] = f

        # 提示类
        for kind, text in (("pan", "拖动平移画布\n滚轮缩放"),
                           ("pick", "点击画布取色\n自动加入调色板"),
                           ("rect", "拖动框选区域\n框好后点「确认」"),
                           ("ref_move", "拖动参考图定位\n滚轮缩放参考图")):
            f = tk.Frame(self.opt_holder, bg=PANEL)
            tk.Label(f, text=text, bg=PANEL, fg=DIM, justify="left",
                     font=("Microsoft YaHei", 9)).pack(fill="x", padx=10, pady=6)
            self.opt_frames[kind] = f

        # —— 底部固定：颜色 / 调色板 / 透明色 ——
        tk.Frame(left, bg=LINE, height=1).pack(side="bottom", fill="x", padx=8, pady=4)
        self.fake_alpha_var = tk.BooleanVar(value=False)
        tk.Checkbutton(left, text="把某颜色视作透明", variable=self.fake_alpha_var,
                       command=self._on_fake_alpha, bg=PANEL, fg=INK, selectcolor="#1a2338",
                       activebackground=PANEL, anchor="w",
                       font=("Microsoft YaHei", 9)).pack(side="bottom", fill="x", padx=6)
        fa = tk.Frame(left, bg=PANEL); fa.pack(side="bottom", fill="x", padx=8)
        self.fa_sw = tk.Label(fa, bg="#ffffff", width=3, relief="solid", bd=1)
        self.fa_sw.pack(side="left", padx=2)
        tk.Button(fa, text="吸取", command=self._pick_fake_alpha, bg="#1a2338", fg=INK,
                  relief="flat", padx=4, pady=1).pack(side="left", padx=2)
        self.fa_tol_var = tk.IntVar(value=24)
        tk.Scale(fa, from_=0, to=120, orient="horizontal", variable=self.fa_tol_var, length=60,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "fake_alpha_tol", int(float(v)))).pack(side="left", fill="x", expand=True)

        tk.Button(left, text="清空调色板", command=self.clear_palette, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=2).pack(side="bottom", fill="x", padx=8, pady=(2, 4))
        self.palette_frame = tk.Frame(left, bg=PANEL)
        self.palette_frame.pack(side="bottom", fill="x", padx=8)

        cf = tk.Frame(left, bg=PANEL); cf.pack(side="bottom", fill="x", padx=8)
        for c in (NATO, WP, NEU, SEA, CYAN, "#FFFFFF", "#000000", "#7A8699"):
            b = tk.Button(cf, bg=c, width=2, relief="flat", bd=0, command=lambda c=c: self.set_color(c))
            b.pack(side="left", padx=2, pady=2)
        tk.Button(left, text="吸管：从图中取色", command=self.pick_from_canvas, bg="#0d3b52",
                  fg="#d8fbff", relief="flat", bd=0, pady=4).pack(side="bottom", fill="x", padx=8, pady=(4, 2))
        tk.Label(left, text="颜色", bg=PANEL, fg=DIM, anchor="w").pack(side="bottom", fill="x", padx=10)
        # right panel: layers + reference
        right = tk.Frame(self, bg=PANEL, width=232)
        right.pack(side="right", fill="y")
        self.right_bar = right
        right.pack_propagate(False)
        tk.Label(right, text="图层", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10, pady=(10, 2))
        lf = tk.Frame(right, bg=PANEL); lf.pack(fill="x", padx=8)
        tk.Button(lf, text="新建图层", command=self.layer_new, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=3).pack(side="left", padx=1, fill="x", expand=True)
        tk.Button(lf, text="向下合并", command=self.merge_down, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=3).pack(side="left", padx=1, fill="x", expand=True)
        mf2 = tk.Frame(right, bg=PANEL); mf2.pack(fill="x", padx=8, pady=(2, 0))
        tk.Button(mf2, text="高级合并…", command=self.merge_dialog, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", bd=0, pady=3).pack(side="left", padx=1, fill="x", expand=True)
        tk.Button(mf2, text="创建蒙版…", command=self.mask_dialog, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=3).pack(side="left", padx=1, fill="x", expand=True)
        vf = tk.Frame(right, bg=PANEL); vf.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(right, text="左键拖 = 框选多个图层；Alt+拖 = 移动顺序；右键 = 更多操作",
                 bg=PANEL, fg=DIM, anchor="w", justify="left", wraplength=210,
                 font=("Microsoft YaHei", 8)).pack(fill="x", padx=10, pady=(2, 0))
        vf = tk.Frame(right, bg=PANEL); vf.pack(fill="x", padx=8, pady=(4, 0))
        for text, cmd in (("全部显示", self.show_all_layers), ("全部隐藏", self.hide_all_layers),
                          ("选中显示", lambda: self.set_selected_visible(True)),
                          ("选中隐藏", lambda: self.set_selected_visible(False))):
            tk.Button(vf, text=text, command=cmd, bg="#1a2338", fg=INK, relief="flat",
                      bd=0, pady=2, font=("Microsoft YaHei", 8)).pack(side="left", padx=1,
                                                                     fill="x", expand=True)
        mf3 = tk.Frame(right, bg=PANEL); mf3.pack(fill="x", padx=8, pady=(2, 0))
        tk.Button(mf3, text="移除蒙版", command=self.clear_mask, bg="#1a2338", fg=INK,
                  relief="flat", bd=0, pady=3).pack(side="left", padx=1, fill="x", expand=True)

        self.layer_list = tk.Listbox(right, bg="#0f1626", fg=INK, selectbackground="#12365a",
                                     selectmode="extended",
                                     activestyle="none", highlightthickness=0, bd=0, height=10)
        self.layer_list.pack(fill="x", padx=8, pady=6)
        self.layer_list.bind("<<ListboxSelect>>", self.on_layer_select)
        self.layer_list.bind("<Button-1>", self._lb_press, add="+")
        self.layer_list.bind("<B1-Motion>", self._lb_motion, add="+")
        self.layer_list.bind("<ButtonRelease-1>", self._lb_release, add="+")
        self.layer_list.bind("<Double-Button-1>", self.toggle_layer_visible)
        self.layer_list.bind("<Button-3>", self.on_layer_right_click)

        tk.Label(right, text="图层不透明度", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10)
        self.layer_op = tk.IntVar(value=100)
        tk.Scale(right, from_=0, to=100, orient="horizontal", variable=self.layer_op,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=self.on_layer_opacity).pack(fill="x", padx=8)

        tk.Label(right, text="对比", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10, pady=(10, 0))
        mf = tk.Frame(right, bg=PANEL); mf.pack(fill="x", padx=8)
        for text, m in (("并排", "split"), ("叠加", "overlay"), ("单图", "single")):
            tk.Button(mf, text=text, command=lambda m=m: self.set_mode(m), bg="#1a2338", fg=INK,
                      relief="flat", bd=0, width=5, pady=3).pack(side="left", padx=2)
        self.ref_canvas_chk = tk.BooleanVar(value=False)
        tk.Checkbutton(right, text="参考图叠在画布上（可拖动）", variable=self.ref_canvas_chk,
                       command=self.toggle_ref_on_canvas, bg=PANEL, fg=INK, selectcolor="#1a2338",
                       activebackground=PANEL, anchor="w").pack(fill="x", padx=8, pady=(6, 0))
        self.ref_op = tk.IntVar(value=55)
        tk.Scale(right, from_=0, to=100, orient="horizontal", variable=self.ref_op,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: setattr(self, "ref_alpha", float(v) / 100)).pack(fill="x", padx=8)

        # central area
        self.center = tk.Frame(self, bg="#ffffff")
        self.center.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(self.center, bg="#ffffff", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.ref_canvas = tk.Canvas(self.center, bg="#ffffff", highlightthickness=0, width=380)

        self.confirm_bar = tk.Frame(self.center, bg="#0d3b52", bd=0)
        self.confirm_lbl = tk.Label(self.confirm_bar, text="", bg="#0d3b52", fg="#d8fbff",
                                    font=("Microsoft YaHei", 10))
        self.confirm_lbl.pack(side="left", padx=(10, 8), pady=6)
        tk.Button(self.confirm_bar, text="确认", command=self.confirm_pending,
                  bg="#39e7ff", fg="#04222b", relief="flat", padx=10, pady=3).pack(side="left", padx=2, pady=4)
        tk.Button(self.confirm_bar, text="取消", command=self.cancel_pending,
                  bg="#1a2338", fg=INK, relief="flat", padx=10, pady=3).pack(side="left", padx=(2, 8), pady=4)

        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<ButtonPress-3>", self.on_right_press)
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<ButtonPress-2>", self.on_mid)
        self.canvas.bind("<B2-Motion>", self.on_mid_drag)
        self.canvas.bind("<Motion>", self.on_motion)
        self.canvas.bind("<Double-Button-1>", lambda e: self.crop_to_sel())
        self.bind("<Configure>", lambda e: self.redraw())

    def _on_enter(self, event=None):
        if self.pending_action:
            self.confirm_pending()
            return
        self.crop_to_sel()

    def _on_escape(self, event=None):
        if self.fullscreen:
            self.toggle_fullscreen()
            return
        self.pending_action = None
        self.hide_confirm()
        if self.crop_mode:
            self.crop_mode = False
            try:
                self.crop_btn.configure(text="裁剪选区")
            except Exception:
                pass
            self.clear_sel()
            return
        self.clear_sel()

    def show_confirm(self, text):
        try:
            self.confirm_lbl.configure(text=text)
            self.confirm_bar.place(relx=0.5, y=8, anchor="n")
            self.confirm_bar.lift()
        except Exception:
            pass

    def hide_confirm(self):
        try:
            self.confirm_bar.place_forget()
        except Exception:
            pass

    def confirm_pending(self, event=None):
        act = self.pending_action
        self.pending_action = None
        self.hide_confirm()
        if not self.sel_rect():
            self.toast("没有有效选区")
            return
        if act == "sharpen":
            self.sharpen_lines()
        elif act == "crop":
            self.crop_to_sel()
        elif act == "filter":
            self.filter_dialog()
        elif act == "extract_river":
            self.extract_dialog("river")
        elif act == "extract_border":
            self.extract_dialog("border")
        elif act == "coastline":
            self.coastline_dialog()
        elif act == "recolor":
            self.replace_color_dialog()

    def cancel_pending(self, event=None):
        self.pending_action = None
        self.hide_confirm()
        self.clear_sel()

    def toggle_fullscreen(self, event=None):
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.top_bar.pack_forget()
            self.left_bar.pack_forget()
            self.right_bar.pack_forget()
            self.center.pack_forget()
            self.center.pack(side="top", fill="both", expand=True)
            try:
                self.attributes("-fullscreen", True)
            except Exception:
                pass
        else:
            try:
                self.attributes("-fullscreen", False)
            except Exception:
                pass
            self.center.pack_forget()
            self.top_bar.pack(side="top", fill="x")
            self.left_bar.pack(side="left", fill="y")
            self.right_bar.pack(side="right", fill="y")
            self.center.pack(side="left", fill="both", expand=True)
        self.after(80, self.fit_view)

    def active_layer(self):
        if 0 <= self.active < len(self.layers):
            return self.layers[self.active]
        return None

    def toast(self, msg):
        try:
            self.status.configure(text=msg)
        except Exception:
            pass
        try:
            self.after(3000, lambda: self.status.configure(text=""))
        except Exception:
            pass

    @staticmethod
    def hex_rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

    def set_color(self, c):
        self.color = c
        self.toast("颜色 " + c)

    def pick_color(self):
        from tkinter import colorchooser, ttk, filedialog
        c = colorchooser.askcolor(color=self.color)[1]
        if c:
            self.set_color(c)

    def _show_tool_options(self):
        try:
            for w in self.opt_frames.values():
                w.pack_forget()
            key = "brush" if self.tool in ("brush", "eraser") else self.tool
            f = self.opt_frames.get(key)
            if f is not None:
                f.pack(fill="x", padx=2, pady=2)
        except Exception:
            pass

    def set_tool(self, t):
        self.tool = t
        for k, b in self.tool_btns.items():
            b.configure(bg="#0d3b52" if k == t else "#1a2338")
        self._show_tool_options()
        if t == "color_erase":
            self.toast("颜色橡皮：只擦除与当前颜色接近的像素（容差在左侧）")

    def touch(self):
        """标记画面内容已变化（用于缓存失效）。"""
        self._content_version += 1

    def request_redraw(self, force=False):
        """合并重绘请求：拖动时最多每 33ms 重画一次，避免事件洪水把界面拖卡。"""
        import time as _t
        now = _t.time()
        if not force and (now - self._last_render_t) < 0.033:
            if not self._pending_render:
                self._pending_render = True
                self.after(34, self._deferred_redraw)
            return
        self._pending_render = False
        self._plate_below = None
        self._plate_above = None
        self._plate_keys = None
        self._loading = False
        self._load_total = 0
        self._load_done = 0
        self._decoded_bytes = 0
        self._mem_limit = 900 * 1024 * 1024
        self._upgrade_view_only = False
        self._upgrade_queue = []
        self._upgrade_scale = 1.0
        self._last_render_t = now
        self.redraw()

    def _deferred_redraw(self):
        if not self._pending_render:
            return
        self._pending_render = False
        self._plate_below = None
        self._plate_above = None
        self._plate_keys = None
        self._loading = False
        self._load_total = 0
        self._load_done = 0
        self._decoded_bytes = 0
        self._mem_limit = 900 * 1024 * 1024
        self._upgrade_view_only = False
        self._upgrade_queue = []
        self._upgrade_scale = 1.0
        import time as _t
        self._last_render_t = _t.time()
        self.redraw()

    def push_undo(self):
        if not self.layers:
            return
        self.undo_stack.append(self._snapshot())
        if len(self.undo_stack) > 20:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self._mark_shared()

    def _snapshot(self):
        return {
            "w": self.doc_w, "h": self.doc_h, "active": self.active,
            "layers": [(L.name, L.img, L.visible, L.opacity, L.mask, L.offset, L.group) for L in self.layers],
        }

    def _mark_shared(self):
        for L in self.layers:
            L._shared = True

    def _ensure_writable(self, layer):
        """图层图像被撤销快照引用时，先复制一份再改，保证快照不被破坏。"""
        if layer is None:
            return
        if getattr(layer, "_shared", False):
            layer.img = layer.img.copy()
            layer._shared = False

    def _restore(self, snap):
        self.doc_w, self.doc_h = snap["w"], snap["h"]
        layers = []
        for item in snap["layers"]:
            name, img, vis, op = item[0], item[1], item[2], item[3]
            mk = item[4] if len(item) > 4 else None
            off = item[5] if len(item) > 5 else (0, 0)
            grp = item[6] if len(item) > 6 else None
            L = Layer(name, img, off)
            L.visible = vis
            L.opacity = op
            L.mask = mk
            L.group = grp
            layers.append(L)
        self.layers = layers
        self.active = min(snap["active"], len(layers) - 1) if layers else 0
        self._mark_shared()
        self.refresh_layers()
        self.fit_view() if not self.doc_w else self.redraw()

    def undo(self):
        if not self.undo_stack:
            self.toast("没有可撤销的操作")
            return
        self.redo_stack.append(self._snapshot())
        self._restore(self.undo_stack.pop())
        self.refresh_layers()
        self.redraw()
        self.toast("已撤销")

    def redo(self):
        if not self.redo_stack:
            self.toast("没有可重做的操作")
            return
        self.undo_stack.append(self._snapshot())
        self._restore(self.redo_stack.pop())
        self.refresh_layers()
        self.redraw()
        self.toast("已重做")

    def last_dir_path(self):
        return os.path.join(self.data_dir(), "last_dir.txt")

    def load_last_dir(self):
        try:
            with open(self.last_dir_path(), "r", encoding="utf-8") as f:
                d = f.read().strip()
            if d and os.path.isdir(d):
                self.last_dir = d
        except Exception:
            pass

    def remember_dir(self, path):
        try:
            d = os.path.dirname(os.path.abspath(path))
            if not os.path.isdir(d):
                return
            self.last_dir = d
            with open(self.last_dir_path(), "w", encoding="utf-8") as f:
                f.write(d)
        except Exception:
            pass

    def fd_initdir(self):
        d = getattr(self, "last_dir", None)
        if d and os.path.isdir(d):
            return d
        try:
            return self.app_dir()          # 默认从程序目录开始，而不是 C 盘用户目录
        except Exception:
            return None

    def ask_open(self, **kw):
        kw.setdefault("initialdir", self.fd_initdir())
        path = filedialog.askopenfilename(**kw)
        if path:
            self.remember_dir(path)
        return path

    def ask_save(self, **kw):
        kw.setdefault("initialdir", self.fd_initdir())
        path = filedialog.asksaveasfilename(**kw)
        if path:
            self.remember_dir(path)
        return path
