"""AnabelPicture — image_ops 相关功能"""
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
from .layers import LayersMixin
import psd_io

class ImageOpsMixin:
    @staticmethod
    def _otsu(values):
        if values.size == 0:
            return 0.0
        hist, edges = np.histogram(values, bins=64)
        total = hist.sum()
        if total == 0:
            return 0.0
        sum_all = np.dot(hist, (edges[:-1] + edges[1:]) / 2)
        w_b = 0.0
        sum_b = 0.0
        best = 0.0
        best_var = -1.0
        for i in range(len(hist)):
            w_b += hist[i]
            if w_b == 0:
                continue
            w_f = total - w_b
            if w_f == 0:
                break
            sum_b += hist[i] * (edges[i] + edges[i + 1]) / 2
            m_b = sum_b / w_b
            m_f = (sum_all - sum_b) / w_f
            var = w_b * w_f * (m_b - m_f) ** 2
            if var > best_var:
                best_var = var
                best = (edges[i] + edges[i + 1]) / 2
        return best

    def _border_mask(self, rgb, min_thr=4.0):
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        gray = Image.fromarray(np.uint8(np.clip(lum, 0, 255)))
        blur = np.asarray(gray.filter(ImageFilter.GaussianBlur(2))).astype(np.float32)
        diff = blur - lum                      # 比周围暗 = 线
        pos = diff[diff > 1.5]
        thr = self._otsu(pos) if pos.size > 200 else 6.0
        thr = max(float(min_thr), min(thr, 40.0))
        mask = diff > thr
        # 连续性：闭运算（先膨胀再腐蚀），把断点接上，同时去掉孤立噪点
        mi = Image.fromarray((mask * 255).astype(np.uint8))
        mi = mi.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
        mi = mi.filter(ImageFilter.MaxFilter(3))
        return np.asarray(mi) > 0

    @staticmethod
    def _most_common_color(px, quant=8):
        if px.size == 0:
            return (255, 255, 255)
        q = (px.reshape(-1, 3) // quant) * quant + quant // 2
        vals, counts = np.unique(q, axis=0, return_counts=True)
        c = vals[int(np.argmax(counts))]
        return tuple(int(v) for v in c)

    def auto_sea_land_colors(self, layer):
        """取画面中最主要的几种颜色，偏蓝的那支当海，最常见的那支当陆。"""
        arr = np.asarray(layer.img)
        px = arr[:, :, :3].reshape(-1, 3)
        if px.shape[0] > 400000:
            step = px.shape[0] // 400000 + 1
            px = px[::step]
        q = (px // 8) * 8 + 4
        vals, counts = np.unique(q, axis=0, return_counts=True)
        order = np.argsort(-counts)[:8]
        top = vals[order]
        blueness = top[:, 2].astype(np.int32) - top[:, 0].astype(np.int32)
        counts_top = counts[order]
        cand = [i for i in range(len(top)) if blueness[i] >= 12]
        if cand:
            sea = top[max(cand, key=lambda i: counts_top[i])]     # 偏蓝且面积最大
        else:
            sea = top[int(np.argmax(blueness))]
        land = None
        for idx in order:
            c = vals[idx]
            if not np.array_equal(c, sea):
                land = c
                break
        if land is None:
            land = np.array([245, 240, 225], dtype=vals.dtype)
        return tuple(int(v) for v in land), tuple(int(v) for v in sea)

    def classify_sea_land(self, rgb, land_color, sea_color, tol=40):
        rgbf = rgb.astype(np.float32)
        dl = np.sqrt(((rgbf - np.array(land_color, np.float32)) ** 2).sum(axis=2))
        ds = np.sqrt(((rgbf - np.array(sea_color, np.float32)) ** 2).sum(axis=2))
        if np.array_equal(np.array(land_color), np.array(sea_color)):
            return np.zeros_like(dl, dtype=bool), np.ones_like(dl, dtype=bool)
        sea = (ds <= tol) & (ds <= dl)
        land = (dl <= tol) & (dl < ds)
        return sea, land

    def coast_band(self, sea, land, pad=1):
        if not sea.any() or not land.any():
            return np.zeros_like(sea)
        size = max(3, pad * 2 + 1)
        s_img = Image.fromarray((sea * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(size))
        l_img = Image.fromarray((land * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(size))
        sd = np.asarray(s_img) > 0
        ld = np.asarray(l_img) > 0
        return (sd & land) | (ld & sea)

    def _sea_band(self, rgb, lum, pad=3):
        """从图像边缘向内连通的浅色水域 → 膨胀成海岸带，返回布尔掩膜。"""
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        water = (b > r + 8) & (b > g + 2) & (lum > 175)
        if not water.any():
            return np.zeros_like(water)
        h, w = water.shape
        sea = np.zeros_like(water)
        for (area, x0, y0, x1, y1, runs) in self._components(water):
            touches = (y0 <= 0) or (x0 <= 0) or (x1 >= w - 1) or (y1 >= h - 1)
            if not touches:
                continue
            for (y, xs, xe) in runs:
                sea[y, xs:xe] = True
        if not sea.any():
            return sea
        img = Image.fromarray((sea * 255).astype(np.uint8))
        size = pad * 2 + 1
        img = img.filter(ImageFilter.MaxFilter(size if size % 2 else size + 1))
        return np.asarray(img) > 0

    def _river_band(self, rgb, lum, pad=2, exclude=None):
        """蓝色水系 → 膨胀成河流带，用于从国界提取中剔除河流。"""
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        riv = (b > r + 12) & (b > g + 4) & (lum > 40) & (lum < 215)
        if exclude is not None:
            riv &= ~exclude          # 海面/海岸不属于河流
        if not riv.any():
            return riv
        img = Image.fromarray((riv * 255).astype(np.uint8))
        size = pad * 2 + 1
        img = img.filter(ImageFilter.MaxFilter(size if size % 2 else size + 1))
        return np.asarray(img) > 0

    def _compute_mask(self, kind, mode="auto", color=None, tol=30, lum_lo=55, lum_hi=195,
                      contrast=4.0, use_sel=False, exclude=True, land_color=None,
                      sea_color=None, sea_tol=40, include_coast=False):
        L = self.active_layer()
        if L is None:
            return None
        arr = np.asarray(L.img).astype(np.int32)
        rgb = arr[:, :, :3]
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        lum = 0.299 * r + 0.587 * g + 0.114 * b

        if mode == "color":
            tgt = np.array(color if color else (0, 0, 0), dtype=np.float32)
            d = np.sqrt(((rgb.astype(np.float32) - tgt) ** 2).sum(axis=2))
            mask = d <= max(1, tol)
            if kind == "river":
                mask &= (lum >= lum_lo) & (lum <= lum_hi)
        else:
            if kind == "river":
                mask = (b > r + 15) & (b > g + 5) & (lum < lum_hi) & (lum > lum_lo)
            else:
                mask = self._border_mask(rgb, contrast)

        mask = mask & self.opaque_mask(arr)

        sea = land = None
        if land_color is not None and sea_color is not None:
            sea, land = self.classify_sea_land(rgb, land_color, sea_color, sea_tol)

        if kind == "river" and exclude:
            if sea is not None and sea.any():
                band = self.coast_band(sea, land if land is not None else ~sea, pad=2)
                mask = mask & ~(sea | band)
            else:
                mask = mask & ~self._sea_band(rgb, lum, pad=3)

        if kind == "border" and exclude:
            if sea is not None:
                excl = sea | self.coast_band(sea, land if land is not None else ~sea, pad=1)
            else:
                excl = self._sea_band(rgb, lum, pad=1)     # 无海陆设定时用启发式海面
            band = self._river_band(rgb, lum, pad=2, exclude=excl)
            mask = mask & ~band

        if use_sel:
            sel = self.sel_rect()
            if sel:
                lx, ly = (0, 0)
                try:
                    lx, ly = self.active_layer().offset
                except Exception:
                    pass
                keep = np.zeros_like(mask)
                kx0 = max(0, sel[0] - lx); ky0 = max(0, sel[1] - ly)
                kx1 = min(mask.shape[1], sel[2] - lx); ky1 = min(mask.shape[0], sel[3] - ly)
                if kx1 > kx0 and ky1 > ky0:
                    keep[ky0:ky1, kx0:kx1] = True
                mask = mask & keep
        return mask

    def extract(self, kind, mode="auto", color=None, tol=30, lum_lo=55, lum_hi=195,
                contrast=4.0, use_sel=False, exclude_coast=True, exclude_river=True,
                land_color=None, sea_color=None, sea_tol=40, include_coast=False, out_color=None):
        L = self.active_layer()
        if L is None:
            self.toast("请先选中一个图层")
            return
        arr = np.asarray(L.img).astype(np.int32)
        rgb = arr[:, :, :3]
        kind_exclude = exclude_coast if kind == "river" else exclude_river
        mask = self._compute_mask(kind, mode, color, tol, lum_lo, lum_hi, contrast,
                                  use_sel, kind_exclude, land_color, sea_color,
                                  sea_tol, include_coast)
        if mask is None:
            return
        self.preview_img = None

        col = tuple(out_color) if out_color else {"river": (0, 200, 255), "border": (25, 25, 35)}[kind]
        name = {"river": "河流", "border": "国界"}[kind]
        out = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
        out[mask] = (col[0], col[1], col[2], 255)

        self.push_undo()
        self.layers.insert(self.active + 1, Layer(name, Image.fromarray(out, "RGBA")))
        self.active += 1
        self.refresh_layers()
        self.redraw()
        self.toast("%s 提取完成：%d 像素" % (name, int(mask.sum())))

    @staticmethod
    def _drop_small(mask, min_area=0, min_thick=0):
        """去掉面积过小或“太细”的连通块；细长条（河流）会被厚度判据剔除。"""
        out = np.zeros_like(mask)
        if not mask.any():
            return out
        for (area, x0, y0, x1, y1, runs) in LayersMixin._components(mask):
            side = max(1, x1 - x0, y1 - y0)
            thick = area / float(side)          # 平均厚度
            if area < min_area:
                continue
            if thick < min_thick:
                continue
            for (y, xs, xe) in runs:
                out[y, xs:xe] = True
        return out

    def extract_coastline(self, land_color, sea_color, tol=40, min_area=200, min_thick=8, pad=1, use_sel=False, out_color=None):
        L = self.active_layer()
        if L is None:
            self.toast("请先选中一个图层")
            return None
        arr = np.asarray(L.img).astype(np.int32)
        rgb = arr[:, :, :3]
        sea, land = self.classify_sea_land(rgb, land_color, sea_color, tol)
        # 只看“大色块”：河流这种细长小块会被剔除
        sea_big = self._drop_small(sea, min_area, min_thick)
        land_big = self._drop_small(land, min_area, min_thick)
        if not sea_big.any() or not land_big.any():
            self.toast("没有找到足够大的海陆色块，试着调小“最小色块面积”或调大色差容差")
            return None
        mask = self.coast_band(sea_big, land_big, pad=pad)
        mask &= self.opaque_mask(arr)
        if use_sel:
            sel = self.sel_rect()
            if sel:
                keep = np.zeros_like(mask)
                keep[sel[1]:sel[3], sel[0]:sel[2]] = True
                mask &= keep
        return mask

    def coastline_dialog(self):
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        win = tk.Toplevel(self)
        win.title("提取海岸线")
        win.configure(bg=PANEL)
        win.geometry("480x600")
        win.transient(self)

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=14, pady=10)
        info = tk.Label(win, text="", bg=PANEL, fg=CYAN, anchor="w")
        info.pack(side="bottom", fill="x", padx=14)

        colors = {"land": [245, 240, 225], "sea": [190, 220, 240]}
        try:
            land0, sea0 = self.auto_sea_land_colors(self.active_layer())
            colors["land"] = list(land0); colors["sea"] = list(sea0)
        except Exception:
            pass

        tk.Label(win, text="海陆颜色（识别大色块，不看线条）", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14, pady=(12, 0))
        hf = tk.Frame(win, bg=PANEL); hf.pack(fill="x", padx=14, pady=6)
        land_sw = tk.Label(hf, bg="#%02x%02x%02x" % tuple(colors["land"]), width=4, relief="solid", bd=1)
        sea_sw = tk.Label(hf, bg="#%02x%02x%02x" % tuple(colors["sea"]), width=4, relief="solid", bd=1)

        def set_hl(kind_):
            win.withdraw()
            self.toast("点击图像上%s的颜色" % ("陆地" if kind_ == "land" else "海洋"))
            def cb(c):
                colors[kind_] = list(c)
                (land_sw if kind_ == "land" else sea_sw).configure(bg="#%02x%02x%02x" % c)
                win.deiconify()
            self._pick_cb = cb

        tk.Label(hf, text="陆地", bg=PANEL, fg=INK).pack(side="left")
        land_sw.pack(side="left", padx=4)
        tk.Button(hf, text="吸取", command=lambda: set_hl("land"), bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=(0, 10))
        tk.Label(hf, text="海洋", bg=PANEL, fg=INK).pack(side="left")
        sea_sw.pack(side="left", padx=4)
        tk.Button(hf, text="吸取", command=lambda: set_hl("sea"), bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=(0, 10))

        def auto_colors():
            try:
                land0, sea0 = self.auto_sea_land_colors(self.active_layer())
                colors["land"] = list(land0); colors["sea"] = list(sea0)
                land_sw.configure(bg="#%02x%02x%02x" % land0)
                sea_sw.configure(bg="#%02x%02x%02x" % sea0)
            except Exception as ex:
                self.toast("自动识别失败：%s" % ex)

        tk.Button(hf, text="自动识别", command=auto_colors, bg="#1a2338", fg=INK, relief="flat").pack(side="left")

        # ---- 输出颜色 ----
        oc = {"c": [20, 90, 160]}
        of = tk.Frame(win, bg=PANEL); of.pack(fill="x", padx=14, pady=(8, 0))
        tk.Label(of, text="提取颜色", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        oc_sw = tk.Label(of, bg="#%02x%02x%02x" % tuple(oc["c"]), width=4, relief="solid", bd=1)
        oc_sw.pack(side="left", padx=4)

        def oc_choose():
            from tkinter import colorchooser, ttk, filedialog
            c = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(oc["c"]))[1]
            if c:
                oc["c"] = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
                oc_sw.configure(bg=c)

        def oc_pick():
            win.withdraw()
            self.toast("点击图像上要作为输出颜色的颜色")
            def cb(c):
                oc["c"] = list(c)
                oc_sw.configure(bg="#%02x%02x%02x" % tuple(c))
                win.deiconify()
            self._pick_cb = cb

        tk.Button(of, text="选择…", command=oc_choose, bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=2)
        tk.Button(of, text="吸取", command=oc_pick, bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=2)
        for preset_name, preset in (("蓝", (20, 90, 160)), ("青", (0, 200, 255)),
                                    ("黑", (25, 25, 35)), ("红", (200, 40, 40)),
                                    ("白", (255, 255, 255))):
            tk.Button(of, text=preset_name, bg="#%02x%02x%02x" % preset,
                      fg="#ffffff" if sum(preset) < 380 else "#000000", width=2, relief="flat",
                      command=lambda pr=preset: (oc.__setitem__("c", list(pr)),
                                                 oc_sw.configure(bg="#%02x%02x%02x" % pr))).pack(side="left", padx=1)

        def slider(parent, text, lo, hi, val, unit=""):
            row = tk.Frame(parent, bg=PANEL); row.pack(fill="x", padx=14, pady=2)
            tk.Label(row, text=text, bg=PANEL, fg=INK, width=12, anchor="w").pack(side="left")
            v = tk.IntVar(value=val)
            tk.Scale(row, from_=lo, to=hi, orient="horizontal", variable=v, bg=PANEL, fg=INK,
                     highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)
            return v

        tol = slider(win, "色差容差", 5, 160, 40)
        min_thick = slider(win, "最小厚度(px)", 1, 60, 8)
        min_area = slider(win, "最小面积(px)", 0, 20000, 200)
        pad = slider(win, "线宽(px)", 0, 5, 1)

        sel_only = tk.BooleanVar(value=bool(self.sel_rect()))
        tk.Checkbutton(win, text="只处理当前选区", variable=sel_only, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14, pady=(8, 0))

        def preview():
            mask = self.extract_coastline(tuple(colors["land"]), tuple(colors["sea"]),
                                          tol.get(), min_area.get(), min_thick.get(), pad.get(), sel_only.get())
            if mask is None:
                return
            a = np.zeros((mask.shape[0], mask.shape[1], 4), dtype=np.uint8)
            a[mask] = (255, 60, 90, 255)
            self.preview_img = Image.fromarray(a, "RGBA")
            self.redraw()
            info.configure(text="预览：海岸线 %d 像素" % int(mask.sum()))

        def apply():
            mask = self.extract_coastline(tuple(colors["land"]), tuple(colors["sea"]),
                                          tol.get(), min_area.get(), min_thick.get(), pad.get(), sel_only.get())
            self.preview_img = None
            if mask is None:
                self.redraw(); return
            out = np.zeros((mask.shape[0], mask.shape[1], 4), dtype=np.uint8)
            out[mask] = tuple(oc["c"]) + (255,)
            self.push_undo()
            self.layers.insert(self.active + 1, Layer("海岸线", Image.fromarray(out, "RGBA")))
            self.active += 1
            self.refresh_layers(); self.redraw()
            self.toast("海岸线 提取完成：%d 像素" % int(mask.sum()))
            win.destroy()

        tk.Button(bar, text="预览", command=preview, bg="#1a2338", fg=INK, relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="开始提取", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def extract_dialog(self, kind):
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        title = "提取河流 — 高级选项" if kind == "river" else "提取国界 — 高级选项"
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=PANEL)
        win.geometry("460x620")
        win.transient(self)

        tk.Label(win, text="判定方式", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        mode = tk.StringVar(value="auto")
        if kind == "river":
            tk.Radiobutton(win, text="自动：识别蓝色水系（默认）", variable=mode, value="auto",
                           bg=PANEL, fg=INK, selectcolor="#1a2338", anchor="w").pack(fill="x", padx=18)
            tk.Radiobutton(win, text="按颜色：只有接近指定颜色的才算河流", variable=mode, value="color",
                           bg=PANEL, fg=INK, selectcolor="#1a2338", anchor="w").pack(fill="x", padx=18)
        else:
            tk.Radiobutton(win, text="自动：按局部对比度（默认）", variable=mode, value="auto",
                           bg=PANEL, fg=INK, selectcolor="#1a2338", anchor="w").pack(fill="x", padx=18)
            tk.Radiobutton(win, text="按颜色：只有接近指定颜色的才算国界", variable=mode, value="color",
                           bg=PANEL, fg=INK, selectcolor="#1a2338", anchor="w").pack(fill="x", padx=18)

        row = tk.Frame(win, bg=PANEL); row.pack(fill="x", padx=14, pady=(10, 2))
        tk.Label(row, text="目标颜色", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        target = {"c": (0, 200, 255) if kind == "river" else (30, 30, 40)}
        sw = tk.Label(row, bg="#%02x%02x%02x" % target["c"], width=6, relief="solid", bd=1)
        sw.pack(side="left", padx=6)

        def set_color(c, sw=sw, target=target):
            target["c"] = c
            sw.configure(bg="#%02x%02x%02x" % c)

        def choose():
            from tkinter import colorchooser, ttk, filedialog
            c = colorchooser.askcolor(color="#%02x%02x%02x" % target["c"])[1]
            if c:
                set_color(tuple(int(c[i:i+2], 16) for i in (1, 3, 5)))

        tk.Button(row, text="选择…", command=choose, bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=2)

        def eyedrop():
            win.withdraw()
            self.toast("点击图像上一条线条来取色")
            def cb(c):
                set_color(c)
                win.deiconify()
            self._pick_cb = cb

        tk.Button(row, text="从图中吸取", command=eyedrop, bg="#0d3b52", fg="#d8fbff",
                  relief="flat").pack(side="left", padx=2)

        row2 = tk.Frame(win, bg=PANEL); row2.pack(fill="x", padx=14, pady=4)
        tk.Label(row2, text="颜色容差", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        tol = tk.IntVar(value=45)
        tk.Scale(row2, from_=0, to=180, orient="horizontal", variable=tol, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

        if kind == "river":
            row3 = tk.Frame(win, bg=PANEL); row3.pack(fill="x", padx=14, pady=4)
            tk.Label(row3, text="亮度范围", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
            lo = tk.IntVar(value=55); hi = tk.IntVar(value=195)
            tk.Scale(row3, from_=0, to=255, orient="horizontal", variable=lo, bg=PANEL, fg=INK,
                     highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)
            tk.Scale(row3, from_=0, to=255, orient="horizontal", variable=hi, bg=PANEL, fg=INK,
                     highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)
        else:
            row3 = tk.Frame(win, bg=PANEL); row3.pack(fill="x", padx=14, pady=4)
            tk.Label(row3, text="对比阈值", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
            contrast = tk.DoubleVar(value=4.0)
            tk.Scale(row3, from_=1, to=30, resolution=0.5, orient="horizontal", variable=contrast,
                     bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)


        # ---- 输出颜色 ----
        oc = {"c": list({kind: (0, 200, 255), "border": (25, 25, 35)}.get(kind, (20, 90, 160)))}
        of = tk.Frame(win, bg=PANEL); of.pack(fill="x", padx=14, pady=(8, 0))
        tk.Label(of, text="提取颜色", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        oc_sw = tk.Label(of, bg="#%02x%02x%02x" % tuple(oc["c"]), width=4, relief="solid", bd=1)
        oc_sw.pack(side="left", padx=4)

        def oc_choose():
            from tkinter import colorchooser, ttk, filedialog
            c = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(oc["c"]))[1]
            if c:
                oc["c"] = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
                oc_sw.configure(bg=c)

        def oc_pick():
            win.withdraw()
            self.toast("点击图像上要作为输出颜色的颜色")
            def cb(c):
                oc["c"] = list(c)
                oc_sw.configure(bg="#%02x%02x%02x" % tuple(c))
                win.deiconify()
            self._pick_cb = cb

        tk.Button(of, text="选择…", command=oc_choose, bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=2)
        tk.Button(of, text="吸取", command=oc_pick, bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=2)
        for preset_name, preset in (("青", (0, 200, 255)), ("黑", (25, 25, 35)),
                                    ("蓝", (20, 90, 160)), ("红", (200, 40, 40)),
                                    ("白", (255, 255, 255))):
            tk.Button(of, text=preset_name, bg="#%02x%02x%02x" % preset, fg="#ffffff" if sum(preset) < 380 else "#000000",
                      width=2, relief="flat",
                      command=lambda pr=preset: (oc.__setitem__("c", list(pr)),
                                                 oc_sw.configure(bg="#%02x%02x%02x" % pr))).pack(side="left", padx=1)

        # ---- 海陆颜色（仅河流提取需要：用来排除海岸线） ----
        colors = {"land": [245, 240, 225], "sea": [190, 220, 240]}
        sea_tol = tk.IntVar(value=40)
        if kind == "river":
            try:
                land0, sea0 = self.auto_sea_land_colors(self.active_layer())
                colors["land"] = list(land0)
                colors["sea"] = list(sea0)
            except Exception:
                pass

            hl = tk.Frame(win, bg=PANEL)
            hl.pack(fill="x", pady=2)
            tk.Label(hl, text="海陆颜色（用于识别海岸线）", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14)

            hf = tk.Frame(hl, bg=PANEL); hf.pack(fill="x", padx=14, pady=4)
            land_sw = tk.Label(hf, bg="#%02x%02x%02x" % tuple(colors["land"]), width=4, relief="solid", bd=1)
            sea_sw = tk.Label(hf, bg="#%02x%02x%02x" % tuple(colors["sea"]), width=4, relief="solid", bd=1)

            def set_hl(kind_):
                win.withdraw()
                self.toast("点击图像上%s的颜色" % ("陆地" if kind_ == "land" else "海洋"))
                def cb(c):
                    colors[kind_] = list(c)
                    (land_sw if kind_ == "land" else sea_sw).configure(bg="#%02x%02x%02x" % c)
                    win.deiconify()
                self._pick_cb = cb

            tk.Label(hf, text="陆地", bg=PANEL, fg=INK).pack(side="left")
            land_sw.pack(side="left", padx=4)
            tk.Button(hf, text="吸取", command=lambda: set_hl("land"), bg="#1a2338", fg=INK,
                      relief="flat").pack(side="left", padx=(0, 10))
            tk.Label(hf, text="海洋", bg=PANEL, fg=INK).pack(side="left")
            sea_sw.pack(side="left", padx=4)
            tk.Button(hf, text="吸取", command=lambda: set_hl("sea"), bg="#1a2338", fg=INK,
                      relief="flat").pack(side="left", padx=(0, 10))

            hf2 = tk.Frame(hl, bg=PANEL); hf2.pack(fill="x", padx=14, pady=2)
            tk.Label(hf2, text="色差容差", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
            tk.Scale(hf2, from_=5, to=160, orient="horizontal", variable=sea_tol, bg=PANEL, fg=INK,
                     highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

            def auto_colors():
                try:
                    land0, sea0 = self.auto_sea_land_colors(self.active_layer())
                    colors["land"] = list(land0); colors["sea"] = list(sea0)
                    land_sw.configure(bg="#%02x%02x%02x" % land0)
                    sea_sw.configure(bg="#%02x%02x%02x" % sea0)
                    self.toast("已自动识别海陆颜色")
                except Exception as ex:
                    self.toast("自动识别失败：%s" % ex)

            tk.Button(hf2, text="自动识别", command=auto_colors, bg="#1a2338", fg=INK,
                      relief="flat").pack(side="left", padx=6)

        if kind == "river":
            excl = tk.BooleanVar(value=True)
            tk.Checkbutton(win, text="排除海岸线（不把海边一圈当河流）", variable=excl, bg=PANEL, fg=INK,
                           selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14, pady=(6, 0))
            inc = tk.BooleanVar(value=False)
        else:
            excl = tk.BooleanVar(value=True)
            tk.Checkbutton(win, text="排除河流（不把蓝色水系当国界）", variable=excl, bg=PANEL, fg=INK,
                           selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14, pady=(6, 0))
            inc = tk.BooleanVar(value=False)

        sel_only = tk.BooleanVar(value=bool(self.sel_rect()))
        tk.Checkbutton(win, text="只处理当前选区", variable=sel_only, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14, pady=(2, 0))

        def preview():
            try:
                mask = self._compute_mask(kind, mode.get(), target["c"], tol.get(),
                                          lo.get() if kind == "river" else 55,
                                          hi.get() if kind == "river" else 195,
                                          contrast.get() if kind != "river" else 4.0,
                                          sel_only.get(),
                                          excl.get(),
                                          (tuple(colors["land"]) if kind == "river" else None),
                                          (tuple(colors["sea"]) if kind == "river" else None),
                                          sea_tol.get(), False)
                if mask is None:
                    return
                arr = np.zeros((mask.shape[0], mask.shape[1], 4), dtype=np.uint8)
                arr[mask] = (255, 60, 90, 255)
                self.preview_img = Image.fromarray(arr, "RGBA")
                self.redraw()
                info_lbl.configure(text="预览：命中 %d 像素（红色为将要提取的部分）" % int(mask.sum()))
            except Exception as ex:
                messagebox.showerror("预览失败", str(ex))

        def apply():
            self.preview_img = None
            self.extract(kind,
                         mode=mode.get(),
                         color=target["c"],
                         tol=tol.get(),
                         lum_lo=lo.get() if kind == "river" else 55,
                         lum_hi=hi.get() if kind == "river" else 195,
                         contrast=contrast.get() if kind != "river" else 4.0,
                         use_sel=sel_only.get(),
                         exclude_coast=(excl.get() if kind == "river" else True),
                         exclude_river=(excl.get() if kind == "border" else True),
                         out_color=tuple(oc["c"]),
                         land_color=(tuple(colors["land"]) if kind == "river" else None),
                         sea_color=(tuple(colors["sea"]) if kind == "river" else None),
                         sea_tol=sea_tol.get(),
                         include_coast=False)
            win.destroy()

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=14, pady=10)
        tk.Button(bar, text="预览", command=preview, bg="#1a2338", fg=INK, relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="开始提取", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))
        info_lbl = tk.Label(win, text="", bg=PANEL, fg=CYAN, anchor="w")
        info_lbl.pack(side="bottom", fill="x", padx=14)

    def replace_color_dialog(self):
        if not self.doc_w:
            return
        win = tk.Toplevel(self)
        win.title("一键换色")
        win.configure(bg=PANEL)
        win.geometry("430x600")
        win.transient(self)

        src = {"c": (255, 255, 255)}
        dst = {"c": (77, 128, 235)}

        def mkrow(label, key, color):
            row = tk.Frame(win, bg=PANEL); row.pack(fill="x", padx=14, pady=5)
            tk.Label(row, text=label, bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
            sw = tk.Label(row, bg=color, width=6, relief="solid", bd=1)
            sw.pack(side="left", padx=6)
            def choose(k=key, sw=sw):
                from tkinter import colorchooser, ttk, filedialog
                cur = "#%02x%02x%02x" % src["c"] if k == "src" else "#%02x%02x%02x" % dst["c"]
                c = colorchooser.askcolor(color=cur)[1]
                if c:
                    rgb = tuple(int(c[i:i+2], 16) for i in (1, 3, 5))
                    (src if k == "src" else dst)["c"] = rgb
                    sw.configure(bg=c)
            tk.Button(row, text="选择…", command=choose, bg="#1a2338", fg=INK, relief="flat").pack(side="left")

            def eyedrop(k=key, sw=sw):
                win.withdraw()
                self.toast("点击图像上要替换的颜色" if k == "src" else "点击图像上要变成的颜色")
                def cb(c):
                    (src if k == "src" else dst)["c"] = tuple(c)
                    sw.configure(bg="#%02x%02x%02x" % tuple(c))
                    win.deiconify()
                self._pick_cb = cb
            tk.Button(row, text="吸取", command=eyedrop, bg="#0d3b52", fg="#d8fbff",
                      relief="flat").pack(side="left", padx=4)

        mkrow("原色", "src", "#ffffff")
        mkrow("新色", "dst", "#4d80eb")

        row = tk.Frame(win, bg=PANEL); row.pack(fill="x", padx=14, pady=8)
        tk.Label(row, text="容差", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        tol = tk.IntVar(value=24)
        tk.Scale(row, from_=0, to=120, orient="horizontal", variable=tol, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

        row2 = tk.Frame(win, bg=PANEL); row2.pack(fill="x", padx=14, pady=4)
        scope = tk.StringVar(value="layer")
        tk.Radiobutton(row2, text="当前图层", variable=scope, value="layer", bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left")
        tk.Radiobutton(row2, text="所有图层", variable=scope, value="all", bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left", padx=8)
        use_sel = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="只在选区内", variable=use_sel, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14)

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=14, pady=10)

        tk.Frame(win, bg=LINE, height=1).pack(fill="x", padx=14, pady=(8, 2))
        adv = tk.BooleanVar(value=False)
        tk.Checkbutton(win, text="高级：按线条粗细区分（只换某一粗细的线）", variable=adv,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL,
                       anchor="w").pack(fill="x", padx=14)

        rowt = tk.Frame(win, bg=PANEL); rowt.pack(fill="x", padx=14)
        tk.Label(rowt, text="最细", bg=PANEL, fg=DIM, width=4, anchor="w").pack(side="left")
        wmin = tk.IntVar(value=1)
        tk.Scale(rowt, from_=1, to=40, orient="horizontal", variable=wmin, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)
        tk.Label(rowt, text="最粗", bg=PANEL, fg=DIM, width=4, anchor="w").pack(side="left")
        wmax = tk.IntVar(value=3)
        tk.Scale(rowt, from_=1, to=40, orient="horizontal", variable=wmax, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

        stat = tk.Label(win, text="", bg=PANEL, fg=CYAN, anchor="w")
        stat.pack(fill="x", padx=14)

        def stats():
            try:
                hist, total = self.thickness_histogram(src["c"], tol.get())
                if total == 0:
                    stat.configure(text="当前原色没有找到线条")
                    messagebox.showinfo("线条粗细统计",
                                        "以当前「原色」在图中没有找到符合条件的线条。\n"
                                        "试着调大「容差」，或先用「吸取」取准原色。")
                    return
                txt = "共 %d 条：" % total + "   ".join("%s ×%d" % (k, v) for k, v in hist)
                stat.configure(text=txt)
                messagebox.showinfo("线条粗细统计", txt +
                                    "\n\n把「最细 / 最粗」调到想要的区间，\n勾选高级选项后点「应用」即可只换这一类线条。")
            except Exception as ex:
                messagebox.showerror("统计失败", "%s" % ex)

        tk.Button(bar, text="统计线条粗细", command=stats, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))

        def apply():
            th = (min(wmin.get(), wmax.get()), max(wmin.get(), wmax.get())) if adv.get() else None
            self.do_replace_color(src["c"], dst["c"], tol.get(), scope.get(), use_sel.get(), th)
            win.destroy()

        tk.Button(bar, text="应用", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _component_width(self, runs, x0, y0, x1, y1, limit=60):
        """单个连通块的粗细：四周补边后反复腐蚀，腐蚀次数 ×2。"""
        hgt = y1 - y0 + 1
        wid = x1 - x0 + 1
        padp = 3
        sub = np.zeros((hgt + padp * 2, wid + padp * 2), dtype=np.uint8)
        for (y, xs, xe) in runs:
            sub[y - y0 + padp, xs - x0 + padp:xe - x0 + padp] = 255
        cur = Image.fromarray(sub)
        depth = 0
        while depth < limit:
            cur = cur.filter(ImageFilter.MinFilter(3))
            depth += 1
            if not np.asarray(cur).any():
                break
        return max(1, depth * 2)

    def component_widths(self, mask, min_area=6):
        res = []
        if not mask.any():
            return res
        for (area, x0, y0, x1, y1, runs) in self._components(mask):
            if area < min_area:
                continue
            res.append((self._component_width(runs, x0, y0, x1, y1), runs))
        return res

    def thickness_histogram(self, color, tol):
        """按指定颜色统计线条粗细分布，返回 ([(标签, 条数)], 总条数)。"""
        L = self.active_layer()
        if L is None:
            return [], 0
        arr = np.asarray(L.img).astype(np.int32)
        d = np.sqrt(((arr[:, :, :3] - np.array(color, dtype=np.int32)) ** 2).sum(axis=2))
        mask = (d <= max(1, tol)) & self.opaque_mask(arr)
        if not mask.any():
            return [], 0
        names = ["1-2 px", "3-4 px", "5-8 px", "9-16 px", "17-32 px", "33+ px"]
        counts = [0] * 6
        total = 0
        for (area, x0, y0, x1, y1, runs) in self._components(mask):
            if area < 3:
                continue
            w = self._component_width(runs, x0, y0, x1, y1, limit=40)
            total += 1
            if w <= 2: counts[0] += 1
            elif w <= 4: counts[1] += 1
            elif w <= 8: counts[2] += 1
            elif w <= 16: counts[3] += 1
            elif w <= 32: counts[4] += 1
            else: counts[5] += 1
        return [(names[i], counts[i]) for i in range(6) if counts[i] > 0], total

    def thickness_map(self, mask, limit=32, spread=5):
        """逐像素局部粗细图：腐蚀到消失的层数 ≈ 半宽，再局部取最大值消除边缘误判。"""
        h, w = mask.shape
        pad = 4
        m = np.zeros((h + pad * 2, w + pad * 2), dtype=np.uint8)
        m[pad:pad + h, pad:pad + w] = (mask * 255).astype(np.uint8)
        cur = Image.fromarray(m)
        depth = np.zeros_like(m, dtype=np.uint8)
        d = 0
        while d < limit:
            arr_cur = np.asarray(cur)
            if not arr_cur.any():
                break
            nxt = cur.filter(ImageFilter.MinFilter(3))
            arr_nxt = np.asarray(nxt)
            gone = (arr_cur > 0) & (arr_nxt == 0)
            d += 1
            depth[gone] = d
            cur = nxt
        dimg = Image.fromarray(depth)
        size = spread if spread % 2 == 1 else spread + 1
        dimg = dimg.filter(ImageFilter.MaxFilter(size))
        depth = np.asarray(dimg)
        return depth[pad:pad + h, pad:pad + w].astype(np.int32) * 2

    def thickness_mask(self, mask, wmin, wmax):
        """逐像素按局部粗细筛选：同一条渐变线上更细的段落也会被排除。"""
        if not mask.any():
            return np.zeros_like(mask)
        tmap = self.thickness_map(mask)
        core = mask & (tmap >= wmin) & (tmap <= wmax)
        if core.any():
            # 向外扩 2px 再与 mask 相交，补掉粗线两侧 1~2px 的深色边
            cimg = Image.fromarray((core * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
            core = (np.asarray(cimg) > 0) & mask
        return core

    def do_replace_color(self, src, dst, tol, scope="layer", use_sel=True, thickness=None):
        self.push_undo()
        targets = self.layers if scope == "all" else ([self.active_layer()] if self.active_layer() else [])
        r = self.sel_rect() if use_sel else None
        total = 0
        for L in targets:
            box = r if r else (0, 0, L.img.width, L.img.height)
            if box[2] - box[0] < 1 or box[3] - box[1] < 1:
                continue
            crop = L.img.crop(box)
            arr = np.asarray(crop).astype(np.int32)
            d = np.sqrt(((arr[:, :, :3] - np.array(src).reshape(1, 1, 3)) ** 2).sum(axis=2))
            m = (d <= max(1, tol)) & self.opaque_mask(arr)
            if thickness is not None and m.any():
                keep = self.thickness_mask(m, thickness[0], thickness[1])
                m = m & keep
            if m.any():
                self._ensure_writable(L)
                out = arr.copy()
                out[m, 0] = dst[0]; out[m, 1] = dst[1]; out[m, 2] = dst[2]; out[m, 3] = 255
                L.img.paste(Image.fromarray(out.astype(np.uint8), "RGBA"), (box[0], box[1]))
                total += int(m.sum())
        self.redraw()
        self.toast("换色完成：%d 像素" % total)

    def sharpen_lines(self):
        L = self.active_layer()
        if L is None:
            return
        r = self.sel_rect()
        if not r:
            # 没有选区：自动切到框选工具，框完后立即处理
            self.pending_action = "sharpen"
            self.set_tool("rect")
            self.toast("请框选要清晰化的区域，框好后点“确认”或按回车")
            return
        lx, ly = L.offset
        tx0 = max(0, r[0] - lx); ty0 = max(0, r[1] - ly)
        tx1 = min(L.img.width, r[2] - lx); ty1 = min(L.img.height, r[3] - ly)
        if tx1 <= tx0 or ty1 <= ty0:
            self.toast("选区不在该图层范围内")
            return
        crop = L.img.crop((tx0, ty0, tx1, ty1)).convert("RGBA")
        arr = np.asarray(crop).astype(np.float32)
        rgb = arr[:, :, :3]
        lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        bg = float(np.median(lum))

        # 主线条：明显比背景暗的细结构
        dark = bg - lum
        pos = dark[dark > 3]
        thr = max(10.0, float(np.percentile(pos, 88)) if pos.size > 100 else 14.0)
        lines = dark > thr
        # 连接断点：闭运算，避免阈值切得太硬导致断线
        if lines.any():
            mi = Image.fromarray((lines * 255).astype(np.uint8))
            mi = mi.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
            lines = np.asarray(mi) > 0
        if not lines.any():
            self.toast("该区域内没有找到明显线条")
            return

        # 线条的主色（取线条像素的中位色）
        line_px = rgb[lines]
        line_color = np.median(line_px, axis=0)
        bg_color = np.median(rgb[~lines], axis=0) if (~lines).any() else np.array([255, 255, 255])

        # 泛化带：线条周围 2px 内的“同色系但更浅”的像素
        line_img = Image.fromarray((lines * 255).astype(np.uint8))
        dil = np.asarray(line_img.filter(ImageFilter.MaxFilter(5))) > 0
        halo = dil & (~lines)

        # 只擦除与线条同色系（色相差小）且比线条浅的像素
        with np.errstate(invalid="ignore", divide="ignore"):
            def hue_of(c):
                mx = c.max(axis=-1); mn = c.min(axis=-1)
                delta = np.maximum(mx - mn, 1e-6)
                h = np.zeros_like(mx)
                rm = (mx == c[..., 0]); gm = (mx == c[..., 1]); bm = (mx == c[..., 2])
                h[rm] = ((c[..., 1][rm] - c[..., 2][rm]) / delta[rm]) % 6
                h[gm] = ((c[..., 2][gm] - c[..., 0][gm]) / delta[gm]) + 2
                h[bm] = ((c[..., 0][bm] - c[..., 1][bm]) / delta[bm]) + 4
                return h * 60
            h_all = hue_of(rgb)
            h_line = float(hue_of(line_color.reshape(1, 3))[0])
            dh = np.abs(((h_all - h_line + 180) % 360) - 180)
        same_hue = dh < 28
        # 只清除“明显更浅”的泛化像素，别误伤线条本体
        lighter = lum > (line_color.mean() + 10)
        edge_guard = dark > thr * 0.55
        erase = halo & same_hue & lighter & (~edge_guard)
        out = rgb.copy()
        out[erase] = bg_color
        # 顺带把主线条压实为纯色，去掉毛边
        out[lines] = line_color

        result = np.dstack([out, arr[:, :, 3]]).astype(np.uint8)
        self.push_undo()
        self._ensure_writable(L)
        L.img.paste(Image.fromarray(result, "RGBA"), (tx0, ty0))
        self.redraw()
        self.toast("线条清晰化：强化 %d 像素，清除泛化 %d 像素" % (int(lines.sum()), int(erase.sum())))

    def image_size_dialog(self):
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        win = tk.Toplevel(self)
        win.title("图像大小（会缩放内容）")
        win.configure(bg=PANEL)
        win.geometry("380x300")
        win.transient(self)

        ow, oh = self.doc_w, self.doc_h
        tk.Label(win, text="当前：%d × %d 像素" % (ow, oh), bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=16, pady=(12, 6))

        rf = tk.Frame(win, bg=PANEL); rf.pack(fill="x", padx=16, pady=4)
        tk.Label(rf, text="宽", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        wv = tk.StringVar(value=str(ow))
        tk.Entry(rf, textvariable=wv, width=8, bg="#0f1626", fg=INK, insertbackground=INK,
                 relief="flat").pack(side="left", padx=(0, 12))
        tk.Label(rf, text="高", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        hv = tk.StringVar(value=str(oh))
        tk.Entry(rf, textvariable=hv, width=8, bg="#0f1626", fg=INK, insertbackground=INK,
                 relief="flat").pack(side="left")

        keep = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="保持宽高比", variable=keep, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=16, pady=(8, 0))

        mf = tk.Frame(win, bg=PANEL); mf.pack(fill="x", padx=16, pady=6)
        tk.Label(mf, text="插值", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        meth = tk.StringVar(value="双线性")
        tk.OptionMenu(mf, meth, "邻近(像素风)", "双线性", "Lanczos(平滑)").pack(side="left")

        def on_w(_=None):
            if not keep.get():
                return
            try:
                nw = int(wv.get())
                hv.set(str(max(1, round(oh * nw / ow))))
            except Exception:
                pass

        def on_h(_=None):
            if not keep.get():
                return
            try:
                nh = int(hv.get())
                wv.set(str(max(1, round(ow * nh / oh))))
            except Exception:
                pass

        wv.trace_add("write", lambda *a: on_w())
        hv.trace_add("write", lambda *a: on_h())

        def apply():
            try:
                nw = max(1, int(float(wv.get())))
                nh = max(1, int(float(hv.get())))
            except Exception:
                messagebox.showerror("输入无效", "宽高必须是正整数")
                return
            filt = {"邻近(像素风)": Image.NEAREST, "双线性": Image.BILINEAR,
                    "Lanczos(平滑)": Image.LANCZOS}[meth.get()]
            self.push_undo()
            kx = nw / float(max(1, self.doc_w))
            ky = nh / float(max(1, self.doc_h))
            for L in self.layers:
                L.img = L.img.resize((max(1, int(round(L.img.width * kx))),
                                      max(1, int(round(L.img.height * ky)))), filt)
                L.offset = (int(round(L.offset[0] * kx)), int(round(L.offset[1] * ky)))
                if getattr(L, "mask", None) is not None:
                    L.mask = L.mask.resize(L.img.size, Image.BILINEAR)
            self.doc_w, self.doc_h = nw, nh
            self.fit_view()
            self.refresh_layers()
            self.toast("图像已调整为 %d × %d" % (nw, nh))
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK, relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="应用", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def canvas_size_dialog(self):
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        win = tk.Toplevel(self)
        win.title("画布大小（不缩放内容）")
        win.configure(bg=PANEL)
        win.geometry("400x330")
        win.transient(self)

        ow, oh = self.doc_w, self.doc_h
        tk.Label(win, text="当前：%d × %d 像素" % (ow, oh), bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=16, pady=(12, 6))

        rf = tk.Frame(win, bg=PANEL); rf.pack(fill="x", padx=16, pady=4)
        tk.Label(rf, text="宽", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        wv = tk.StringVar(value=str(ow))
        tk.Entry(rf, textvariable=wv, width=8, bg="#0f1626", fg=INK, insertbackground=INK,
                 relief="flat").pack(side="left", padx=(0, 12))
        tk.Label(rf, text="高", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        hv = tk.StringVar(value=str(oh))
        tk.Entry(rf, textvariable=hv, width=8, bg="#0f1626", fg=INK, insertbackground=INK,
                 relief="flat").pack(side="left")

        af = tk.Frame(win, bg=PANEL); af.pack(fill="x", padx=16, pady=8)
        tk.Label(af, text="内容锚点", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        anchor_v = tk.StringVar(value="居中")
        tk.OptionMenu(af, anchor_v, "左上", "上中", "右上", "左中", "居中", "右中",
                      "左下", "下中", "右下").pack(side="left")

        ff = tk.Frame(win, bg=PANEL); ff.pack(fill="x", padx=16, pady=4)
        tk.Label(ff, text="新增区域", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        fill_v = tk.StringVar(value="透明")
        tk.OptionMenu(ff, fill_v, "透明", "白色", "当前颜色").pack(side="left")

        def apply():
            try:
                nw = max(1, int(float(wv.get())))
                nh = max(1, int(float(hv.get())))
            except Exception:
                messagebox.showerror("输入无效", "宽高必须是正整数")
                return
            ax, ay = anchor_v.get(), None
            horiz, vert = "左", "上"
            if "中" in ax and ax in ("上中", "居中", "下中"):
                horiz = "中"
            if ax in ("右上", "右中", "右下"):
                horiz = "右"
            if ax in ("左中", "居中", "右中"):
                vert = "中"
            if ax in ("左下", "下中", "右下"):
                vert = "下"
            ox = 0 if horiz == "左" else ((nw - ow) // 2 if horiz == "中" else nw - ow)
            oy = 0 if vert == "上" else ((nh - oh) // 2 if vert == "中" else nh - oh)

            fill = {"透明": (0, 0, 0, 0), "白色": (255, 255, 255, 255),
                    "当前颜色": self.hex_rgb(self.color) + (255,)}[fill_v.get()]
            self.push_undo()
            for L in self.layers:
                bg = Image.new("RGBA", (nw, nh), fill)
                bg.paste(L.img, (L.offset[0] + ox, L.offset[1] + oy), L.img)
                L.img = bg
                L.offset = (0, 0)
                if getattr(L, "mask", None) is not None:
                    nm = Image.new("L", (nw, nh), 0)
                    nm.paste(L.mask, (L.offset[0] + ox, L.offset[1] + oy))
                    L.mask = nm
            self.doc_w, self.doc_h = nw, nh
            self.fit_view()
            self.refresh_layers()
            self.toast("画布已调整为 %d × %d" % (nw, nh))
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK, relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="应用", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def do_color_to_alpha(self, color, tol=24, scope="active", feather=0):
        """把与 color 相近的像素变成透明。scope: active / all / selection"""
        targets = []
        if scope == "all":
            targets = list(range(len(self.layers)))
        else:
            targets = [self.active]
        if not targets:
            return 0
        self.push_undo()
        total = 0
        sel = self.sel_rect() if scope == "selection" else None
        tgt = np.array([int(c) for c in color[:3]], dtype=np.int32)
        for idx in targets:
            if not (0 <= idx < len(self.layers)):
                continue
            L = self.layers[idx]
            self.materialize(L)
            if L.img.width <= 1:
                continue
            self._ensure_writable(L)
            arr = np.asarray(L.img).astype(np.int32)
            d = np.sqrt(((arr[:, :, :3] - tgt) ** 2).sum(axis=2))
            m = (d <= max(1, int(tol))) & (arr[:, :, 3] > 0)
            if sel:
                keep = np.zeros_like(m)
                kx0 = max(0, sel[0] - L.offset[0]); ky0 = max(0, sel[1] - L.offset[1])
                kx1 = min(m.shape[1], sel[2] - L.offset[0]); ky1 = min(m.shape[0], sel[3] - L.offset[1])
                if kx1 > kx0 and ky1 > ky0:
                    keep[ky0:ky1, kx0:kx1] = True
                m &= keep
            if not m.any():
                continue
            total += int(m.sum())
            if feather and feather > 0:
                mi = Image.fromarray((m.astype(np.uint8) * 255), "L")
                mi = mi.filter(ImageFilter.GaussianBlur(float(feather)))
                alpha = arr[:, :, 3].astype(np.float32) * (1.0 - np.asarray(mi).astype(np.float32) / 255.0)
                arr[:, :, 3] = np.clip(alpha, 0, 255).astype(np.int32)
            else:
                arr[m, 3] = 0
            L.img = Image.fromarray(arr.astype(np.uint8), "RGBA")
            L.version = getattr(L, "version", 0) + 1
        self.touch()
        self.refresh_layers()
        self.redraw()
        return total

    def color_to_alpha_dialog(self):
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        win = tk.Toplevel(self)
        win.title("把颜色变为透明")
        win.configure(bg=PANEL)
        win.geometry("440x360")
        win.transient(self)

        col = {"c": list(self.hex_rgb(self.color))}
        tk.Label(win, text="要变透明的颜色", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=16, pady=(14, 2))
        cf = tk.Frame(win, bg=PANEL); cf.pack(fill="x", padx=16)
        sw = tk.Label(cf, bg="#%02x%02x%02x" % tuple(col["c"]), width=4, relief="solid", bd=1)
        sw.pack(side="left", padx=4)

        def pick():
            win.withdraw()
            self.toast("点击图像上要变透明的颜色")
            def cb(c):
                col["c"] = [int(v) for v in c[:3]]
                sw.configure(bg="#%02x%02x%02x" % tuple(col["c"]))
                win.deiconify()
            self._pick_cb = cb

        def choose():
            from tkinter import colorchooser
            c = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(col["c"]))[1]
            if c:
                col["c"] = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
                sw.configure(bg=c)

        tk.Button(cf, text="吸取", command=pick, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", padx=8).pack(side="left", padx=4)
        tk.Button(cf, text="选择…", command=choose, bg="#1a2338", fg=INK,
                  relief="flat", padx=8).pack(side="left", padx=4)

        def slider(text, lo, hi, val):
            row = tk.Frame(win, bg=PANEL); row.pack(fill="x", padx=16, pady=4)
            tk.Label(row, text=text, bg=PANEL, fg=INK, width=10, anchor="w").pack(side="left")
            v = tk.IntVar(value=val)
            tk.Scale(row, from_=lo, to=hi, orient="horizontal", variable=v, bg=PANEL, fg=INK,
                     highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)
            return v

        tol = slider("颜色容差", 0, 160, 24)
        feather = slider("边缘羽化", 0, 8, 0)

        scope = tk.StringVar(value="active")
        sf = tk.Frame(win, bg=PANEL); sf.pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(sf, text="范围", bg=PANEL, fg=INK, width=6, anchor="w").pack(side="left")
        for text, val in (("当前图层", "active"), ("所有图层", "all"), ("仅选区", "selection")):
            tk.Radiobutton(sf, text=text, value=val, variable=scope, bg=PANEL, fg=INK,
                           selectcolor="#1a2338", activebackground=PANEL).pack(side="left", padx=4)

        info = tk.Label(win, text="", bg=PANEL, fg=CYAN, anchor="w")
        info.pack(fill="x", padx=16, pady=(10, 0))

        def preview():
            n = self.do_color_to_alpha(tuple(col["c"]), tol.get(), scope.get(), feather.get())
            info.configure(text="已处理 %d 像素（可用 Ctrl+Z 撤销）" % n)

        def apply():
            n = self.do_color_to_alpha(tuple(col["c"]), tol.get(), scope.get(), feather.get())
            self.toast("已把颜色 %s 变透明：%d 像素"
                       % ("#%02x%02x%02x" % tuple(col["c"]), n))
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="应用并关闭", command=apply, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
