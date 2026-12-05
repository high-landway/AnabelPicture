"""AnabelPicture — 文字工具

扫描系统字体（Windows\\Fonts、用户字体目录、程序自带 fonts\\），
点击画布弹出输入框，按当前字体/字号/颜色把文字写入当前图层（可撤销）。
"""
from __future__ import annotations

import io
import json
import math
import os
import sys
import time

import numpy as np
import tkinter as tk
from tkinter import messagebox, filedialog, colorchooser, simpledialog, ttk
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageTk, ImageFont

from .const import (APP_TITLE, BG, PANEL, LINE, INK, DIM, CYAN, MAG,
                    NATO, WP, NEU, SEA)
from .layer import Layer
import psd_io

FONT_EXT = (".ttf", ".otf", ".ttc", ".otc")


class TextMixin:
    """字体枚举与加载（结果缓存到 data_dir/fonts.json）。"""

    def font_dirs(self):
        dirs = []
        win = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
        for d in (os.path.join(win, "Fonts"),
                  os.path.join(os.environ.get("LOCALAPPDATA", ""),
                               "Microsoft", "Windows", "Fonts"),
                  os.path.join(self.app_dir(), "fonts")):
            if d and os.path.isdir(d):
                dirs.append(d)
        return dirs

    def _font_cache_path(self):
        return os.path.join(self.data_dir(), "fonts.json")

    def ensure_fonts(self, force=False):
        """返回 [(family, style, path, index, bold, italic), ...]，带磁盘缓存。"""
        if getattr(self, "_fonts", None) and not force:
            return self._fonts
        cache = self._font_cache_path()
        stamp = self._fonts_stamp()
        if not force and os.path.exists(cache):
            try:
                with open(cache, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("stamp") == stamp and isinstance(data.get("fonts"), list):
                    self._fonts = [tuple(x) for x in data["fonts"]]
                    return self._fonts
            except Exception:
                pass
        t0 = time.time()
        out = []
        seen = set()
        for d in self.font_dirs():
            try:
                names = sorted(os.listdir(d))
            except Exception:
                continue
            for fn in names:
                if not fn.lower().endswith(FONT_EXT):
                    continue
                path = os.path.join(d, fn)
                for index in range(0, 8):
                    try:
                        f = ImageFont.truetype(path, 16, index=index)
                    except Exception:
                        break
                    try:
                        family, style = f.getname()
                    except Exception:
                        family, style = os.path.splitext(fn)[0], ""
                    if not family:
                        continue
                    family = " ".join(str(family).split())
                    style = " ".join(str(style).split())
                    low = style.lower()
                    bold = ("bold" in low) or ("black" in low) or ("heavy" in low)
                    italic = ("italic" in low) or ("oblique" in low)
                    key = (family.lower(), style.lower(), path, index)
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append((family, style or "Regular", path, index, bold, italic))
        out.sort(key=lambda x: (x[0].lower(), x[1].lower()))
        self._fonts = out
        try:
            with open(cache, "w", encoding="utf-8") as f:
                json.dump({"stamp": stamp, "count": len(out), "fonts": out},
                          f, ensure_ascii=False)
        except Exception:
            pass
        try:
            self.status.configure(text="已加载 %d 个字体（%.1fs）" % (len(out), time.time() - t0))
        except Exception:
            pass
        return out

    def _fonts_stamp(self):
        """字体目录的修改时间指纹，用于判断缓存是否过期。"""
        parts = []
        for d in self.font_dirs():
            try:
                parts.append("%s:%d" % (d, int(os.path.getmtime(d))))
            except Exception:
                pass
        return "|".join(parts)

    def refresh_fonts(self):
        self._fonts = None
        n = len(self.ensure_fonts(force=True))
        self.toast("已重新扫描字体：%d 个" % n)
        try:
            self._rebuild_font_combo()
        except Exception:
            pass
        return n

    # 首选字体：优先能显示中文的字体，避免默认落到纯拉丁字体导致中文变方块
    PREFERRED_FAMILIES = ("Microsoft YaHei", "微软雅黑", "Microsoft YaHei UI",
                          "SimSun", "宋体", "SimHei", "黑体", "Noto Sans CJK SC",
                          "Source Han Sans SC", "Segoe UI", "Arial", "Tahoma")

    def preferred_family(self):
        fams = self.font_families()
        if not fams:
            return ""
        low = [(f, f.lower()) for f in fams]
        for want in self.PREFERRED_FAMILIES:
            w = want.lower()
            for f, fl in low:
                if fl == w:
                    return f
        for want in self.PREFERRED_FAMILIES:
            w = want.lower()
            for f, fl in low:
                if w in fl:
                    return f
        return fams[0]

    def font_families(self):
        """去重后的字体族名（用于下拉框）。"""
        fams = []
        seen = set()
        for e in self.ensure_fonts():
            k = e[0].lower()
            if k not in seen:
                seen.add(k)
                fams.append(e[0])
        return fams

    def find_font(self, family=None, bold=False, italic=False):
        """按族名 + 粗/斜偏好挑一个字体条目。"""
        fonts = self.ensure_fonts()
        if not fonts:
            return None
        fam = (family or getattr(self, "text_font", "") or "").lower()
        cands = [e for e in fonts if e[0].lower() == fam] or fonts
        best = None
        best_score = -1
        for e in cands:
            score = 0
            if e[4] == bool(bold):
                score += 2
            if e[5] == bool(italic):
                score += 1
            if e[1].lower().startswith("regular"):
                score += 0.5
            if score > best_score:
                best, best_score = e, score
        return best

    def load_font(self, entry, size):
        size = max(4, int(round(size)))
        if entry is None:
            return ImageFont.load_default()
        path, index = entry[2], entry[3]
        try:
            return ImageFont.truetype(path, size, index=index)
        except Exception:
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                return ImageFont.load_default()

    # ---------------- 左侧选项面板 ----------------
    def build_text_options(self, f):
        cfg = self.text_cfg
        tk.Label(f, text="字体", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10)
        self.font_var = tk.StringVar(value=cfg.get("family", ""))
        self.font_combo = ttk.Combobox(f, textvariable=self.font_var, height=18)
        self._rebuild_font_combo()
        self.font_combo.pack(fill="x", padx=8, pady=2)
        self.font_combo.bind("<<ComboboxSelected>>", lambda e: self._on_font_pick())

        tk.Label(f, text="字号", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=10, pady=(4, 0))
        size_row = tk.Frame(f, bg=PANEL)
        size_row.pack(fill="x", padx=8)
        self.tfont_size = tk.IntVar(value=int(cfg.get("size", 64)))
        tk.Scale(size_row, from_=6, to=400, orient="horizontal", variable=self.tfont_size,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: self._on_text_param()).pack(side="left", fill="x", expand=True)

        style_row = tk.Frame(f, bg=PANEL)
        style_row.pack(fill="x", padx=8, pady=(2, 0))
        self.tbold = tk.BooleanVar(value=bool(cfg.get("bold", False)))
        self.titalic = tk.BooleanVar(value=bool(cfg.get("italic", False)))
        tk.Checkbutton(style_row, text="粗体", variable=self.tbold, command=self._on_text_param,
                       bg=PANEL, fg=INK, selectcolor="#1a2338",
                       activebackground=PANEL).pack(side="left")
        tk.Checkbutton(style_row, text="斜体", variable=self.titalic, command=self._on_text_param,
                       bg=PANEL, fg=INK, selectcolor="#1a2338",
                       activebackground=PANEL).pack(side="left")

        color_row = tk.Frame(f, bg=PANEL)
        color_row.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(color_row, text="颜色", bg=PANEL, fg=DIM).pack(side="left")
        self.text_color_btn = tk.Button(color_row, text="      ", relief="flat", bd=0,
                                        command=self.pick_text_color,
                                        bg=self._text_cfg_color_hex())
        self.text_color_btn.pack(side="left", padx=6)

        line_row = tk.Frame(f, bg=PANEL)
        line_row.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(line_row, text="行距", bg=PANEL, fg=DIM).pack(side="left")
        self.tline = tk.IntVar(value=int(cfg.get("line_spacing", 25)))
        tk.Scale(line_row, from_=100, to=200, orient="horizontal", variable=self.tline,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338",
                 command=lambda v: self._on_text_param()).pack(side="left", fill="x", expand=True)

        tk.Button(f, text="输入文字…", command=lambda: self.text_dialog(None, None),
                  bg="#0d3b52", fg="#d8fbff", relief="flat", bd=0, pady=6
                  ).pack(fill="x", padx=8, pady=(6, 2))
        tk.Button(f, text="重新扫描字体", command=self.refresh_fonts,
                  bg="#1a2338", fg=INK, relief="flat", bd=0, pady=4
                  ).pack(fill="x", padx=8, pady=2)
        self.text_info = tk.Label(f, text="点击画布插入文字", bg=PANEL, fg=DIM,
                                  anchor="w", font=("Microsoft YaHei", 8))
        self.text_info.pack(fill="x", padx=10, pady=(2, 6))

    def _rebuild_font_combo(self):
        if not hasattr(self, "font_combo"):
            return
        fams = self.font_families()
        self.font_combo["values"] = fams
        if fams and self.font_var.get() not in fams:
            self.font_var.set(self.preferred_family())
        try:
            self.text_info.configure(text="点击画布插入文字（%d 个字体）" % len(self.ensure_fonts()))
        except Exception:
            pass

    def _text_cfg_color_hex(self):
        c = tuple(self.text_cfg.get("color", (31, 60, 136)))
        return "#%02x%02x%02x" % c[:3]

    def _on_font_pick(self):
        self.text_cfg["family"] = self.font_var.get()
        self._save_text_cfg()

    def _on_text_param(self, *_):
        self.text_cfg["family"] = self.font_var.get()
        self.text_cfg["size"] = int(self.tfont_size.get())
        self.text_cfg["bold"] = bool(self.tbold.get())
        self.text_cfg["italic"] = bool(self.titalic.get())
        self.text_cfg["line_spacing"] = int(self.tline.get())
        self._save_text_cfg()

    def pick_text_color(self):
        rgb, _ = colorchooser.askcolor(color=self._text_cfg_color_hex(), title="文字颜色")
        if rgb:
            self.text_cfg["color"] = [int(round(v)) for v in rgb]
            self._save_text_cfg()
            try:
                self.text_color_btn.configure(bg=self._text_cfg_color_hex())
            except Exception:
                pass

    # ---------------- 配置持久化 ----------------
    def _text_cfg_path(self):
        return os.path.join(self.data_dir(), "text.json")

    def load_text_cfg(self):
        cfg = {"family": "", "size": 64, "color": [31, 60, 136],
               "bold": False, "italic": False, "line_spacing": 25}
        try:
            with open(self._text_cfg_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
        if not cfg.get("family"):
            try:
                cfg["family"] = self.preferred_family()
            except Exception:
                pass
        self.text_cfg = cfg
        return cfg

    def _save_text_cfg(self):
        try:
            with open(self._text_cfg_path(), "w", encoding="utf-8") as f:
                json.dump(self.text_cfg, f, ensure_ascii=False)
        except Exception:
            pass

    # ---------------- 绘制 ----------------
    def draw_text(self, doc_x, doc_y, text, family=None, size=None, color=None,
                  bold=None, italic=None, line_spacing=None, align="left", center=False):
        """把文字写入当前图层；返回写入的文档矩形。"""
        if not text:
            return None
        L = self.active_layer()
        if L is None:
            self.toast("请先选择图层")
            return None
        cfg = self.text_cfg
        family = family if family is not None else cfg.get("family")
        size = int(size if size is not None else cfg.get("size", 64))
        color = tuple(color if color is not None else cfg.get("color", (31, 60, 136)))[:3]
        bold = bool(bold if bold is not None else cfg.get("bold", False))
        italic = bool(italic if italic is not None else cfg.get("italic", False))
        spacing = float(line_spacing if line_spacing is not None
                        else cfg.get("line_spacing", 25)) / 100.0
        spacing_px = int(round(size * spacing))

        if L.loader is not None and (getattr(L, "pending", False) or
                                     (getattr(L, "scale", 1.0) or 1.0) < 0.999):
            try:
                self.materialize(L, 1.0)
            except Exception:
                pass

        entry = self.find_font(family, bold, italic)
        font = self.load_font(entry, size)
        probe = Image.new("L", (8, 8), 0)
        try:
            bbox = ImageDraw.Draw(probe).multiline_textbbox(
                (0, 0), text, font=font, spacing=spacing_px, align=align)
        except Exception as ex:
            messagebox.showerror("字形测量失败", str(ex))
            return None
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        x0 = doc_x - bbox[0] - (w / 2.0 if center else 0.0)
        y0 = doc_y - bbox[1] - (h / 2.0 if center else 0.0)

        box = (int(math.floor(x0 + bbox[0])), int(math.floor(y0 + bbox[1])),
               int(math.ceil(x0 + bbox[2])), int(math.ceil(y0 + bbox[3])))
        self.push_undo()
        self._ensure_writable(L)     # 快照共享时先复制，撤销才能还原
        self._grow_layer(L, box)
        L._shared = False
        tx = x0 - L.offset[0]
        ty = y0 - L.offset[1]
        d = ImageDraw.Draw(L.img)
        try:
            d.multiline_text((tx, ty), text, font=font, fill=color + (255,),
                             spacing=spacing_px, align=align)
        except Exception as ex:
            messagebox.showerror("写入文字失败", str(ex))
            return None
        L.version = getattr(L, "version", 0) + 1
        self.touch()
        self.request_redraw(force=True)
        return box

    # ---------------- 插入对话框 ----------------
    def text_dialog(self, doc_x=None, doc_y=None):
        cfg = self.text_cfg
        win = tk.Toplevel(self)
        win.title("添加文字")
        win.configure(bg=PANEL)
        win.geometry("620x520")
        win.minsize(520, 460)
        win.transient(self)

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=16, pady=12)

        top = tk.Frame(win, bg=PANEL)
        top.pack(side="top", fill="both", expand=True)

        tk.Label(top, text="文字内容（可多行）", bg=PANEL, fg=DIM, anchor="w").pack(
            fill="x", padx=16, pady=(14, 2))
        txt = tk.Text(top, height=5, bg="#0f1626", fg=INK, insertbackground=INK,
                      relief="flat", wrap="word", font=("Microsoft YaHei", 11))
        txt.pack(fill="x", padx=16)
        txt.focus_set()

        row = tk.Frame(top, bg=PANEL)
        row.pack(fill="x", padx=16, pady=(10, 0))
        tk.Label(row, text="字体", bg=PANEL, fg=DIM).pack(side="left")
        fam_var = tk.StringVar(value=cfg.get("family", ""))
        combo = ttk.Combobox(row, textvariable=fam_var, height=20,
                             values=self.font_families())
        if fam_var.get() not in combo["values"] and combo["values"]:
            fam_var.set(combo["values"][0])
        combo.pack(side="left", fill="x", expand=True, padx=(6, 10))

        tk.Label(row, text="字号", bg=PANEL, fg=DIM).pack(side="left")
        size_var = tk.IntVar(value=int(cfg.get("size", 64)))
        tk.Spinbox(row, from_=6, to=400, textvariable=size_var, width=6,
                   bg="#0f1626", fg=INK, insertbackground=INK, relief="flat").pack(side="left", padx=(6, 0))

        row2 = tk.Frame(top, bg=PANEL)
        row2.pack(fill="x", padx=16, pady=(8, 0))
        bold_var = tk.BooleanVar(value=bool(cfg.get("bold", False)))
        ital_var = tk.BooleanVar(value=bool(cfg.get("italic", False)))
        center_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row2, text="粗体", variable=bold_var, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left")
        tk.Checkbutton(row2, text="斜体", variable=ital_var, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left")
        tk.Checkbutton(row2, text="以点击处为中心", variable=center_var, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left", padx=(10, 0))

        color_state = {"rgb": tuple(cfg.get("color", (31, 60, 136)))[:3]}
        swatch = tk.Button(row2, text="   颜色   ", relief="flat", bd=0,
                           bg="#%02x%02x%02x" % color_state["rgb"])

        def choose_color():
            rgb, _ = colorchooser.askcolor(color="#%02x%02x%02x" % color_state["rgb"],
                                           title="文字颜色")
            if rgb:
                color_state["rgb"] = tuple(int(round(v)) for v in rgb)
                swatch.configure(bg="#%02x%02x%02x" % color_state["rgb"])
        swatch.configure(command=choose_color)
        swatch.pack(side="left", padx=(14, 0))

        preview = tk.Label(top, text="（预览）", bg="#0f1626", fg=DIM, anchor="center")
        preview.pack(fill="both", expand=True, padx=16, pady=10)

        def render_preview(*_):
            text = txt.get("1.0", "end").rstrip("\n")
            if not text.strip():
                preview.configure(text="（预览）", image="")
                return
            size = max(6, min(400, int(size_var.get() or 64)))
            entry = self.find_font(fam_var.get(), bold_var.get(), ital_var.get())
            font = self.load_font(entry, size)
            try:
                bb = ImageDraw.Draw(Image.new("L", (8, 8))).multiline_textbbox(
                    (0, 0), text, font=font, spacing=int(round(size * 0.25)))
            except Exception:
                return
            w = max(8, bb[2] - bb[0] + 8)
            h = max(8, bb[3] - bb[1] + 8)
            img = Image.new("RGBA", (w, h), (15, 22, 38, 255))
            ImageDraw.Draw(img).multiline_text(
                (4 - bb[0], 4 - bb[1]), text, font=font,
                fill=color_state["rgb"] + (255,), spacing=int(round(size * 0.25)))
            if img.width > 560 or img.height > 240:
                k = min(560.0 / img.width, 240.0 / img.height)
                img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))),
                                 Image.BILINEAR)
            ph = ImageTk.PhotoImage(img)
            preview.configure(image=ph, text="")
            preview.image = ph

        txt.bind("<KeyRelease>", render_preview)
        combo.bind("<<ComboboxSelected>>", render_preview)
        for v in (size_var, bold_var, ital_var):
            try:
                v.trace_add("write", lambda *a: render_preview())
            except Exception:
                pass

        def do_insert():
            text = txt.get("1.0", "end").rstrip("\n")
            if not text.strip():
                messagebox.showwarning("没有内容", "请输入要插入的文字")
                return
            cfg2 = self.text_cfg
            cfg2["family"] = fam_var.get()
            cfg2["size"] = max(6, int(size_var.get() or 64))
            cfg2["bold"] = bool(bold_var.get())
            cfg2["italic"] = bool(ital_var.get())
            cfg2["color"] = list(color_state["rgb"])
            self._save_text_cfg()
            cx, cy = doc_x, doc_y
            if cx is None or cy is None:
                vw, vh = self.canvas_size()
                cx, cy = self.screen_to_doc(vw / 2, vh / 2)
            box = self.draw_text(cx, cy, text, family=cfg2["family"], size=cfg2["size"],
                                 color=tuple(cfg2["color"]), bold=cfg2["bold"],
                                 italic=cfg2["italic"],
                                 line_spacing=cfg2.get("line_spacing", 25),
                                 center=bool(center_var.get()))
            if box:
                win.destroy()
                self.toast("已插入文字：%d 字" % len(text))

        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="插入文字", command=do_insert, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8,
                  font=("Microsoft YaHei", 11, "bold")).pack(side="left", fill="x",
                                                              expand=True, padx=(4, 0))
        return win
