"""AnabelPicture — psd_ops 相关功能"""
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

class PsdMixin:
    def materialize_all(self):
        """把仍在延迟状态的图层全部解码（导出/合并前调用）。"""
        n = 0
        for L in self.layers:
            if getattr(L, "pending", False) or (L.loader is not None and L.scale < 0.999):
                self.materialize(L, 1.0)
                n += 1
                if n % 20 == 0:
                    try:
                        self.status.configure(text="正在解码图层… %d" % n)
                        self.update_idletasks()
                    except Exception:
                        pass
        if n:
            self.redraw()

    def _layer_in_view(self, layer):
        vw, vh = self.canvas_size()
        z = self.zoom
        v = (self.ox, self.oy, self.ox + vw / z, self.oy + vh / z)
        b = layer.box()
        return not (b[2] <= v[0] or b[3] <= v[1] or b[0] >= v[2] or b[1] >= v[3])

    def _want_scale(self):
        """当前缩放需要的解码比例（不追求超过 1.0）。"""
        z = max(0.05, min(1.0, float(self.zoom)))
        if z >= 1.0:
            return 1.0
        # 向上取到 1/1、1/2、1/4、1/8…，避免频繁反复解码
        for step in (0.0625, 0.125, 0.25, 0.5, 1.0):
            if z <= step:
                return step
        return 1.0

    def materialize(self, layer, scale=None):
        """确保图层像素至少以 scale 比例解码（画笔等编辑前传 1.0）。"""
        if layer is None or layer.loader is None:
            return True
        need = scale if scale is not None else self._want_scale()
        if not getattr(layer, "pending", False) and layer.scale >= need * 0.99:
            return True
        try:
            img = layer.loader(float(min(1.0, need)))
        except Exception:
            img = None
        if img is None:
            layer.pending = False
            layer.loader = None
            return False
        old_bytes = 0 if getattr(layer, "pending", False) else layer.img.width * layer.img.height * 4
        self._decoded_bytes -= old_bytes
        layer.img = img
        layer.scale = float(min(1.0, need))
        layer.pending = False
        layer.version = getattr(layer, "version", 0) + 1
        self._decoded_bytes += img.width * img.height * 4
        self.touch()
        return True

    def _next_pending(self):
        """挑下一个要解码的图层：优先队列，其次视野内、可见、靠上的层。"""
        if getattr(self, "_upgrade_queue", None):
            return self._upgrade_queue.pop(0)
        best = None
        best_score = None
        want = self._want_scale()
        for i, L in enumerate(self.layers):
            if L.loader is None:
                continue
            if not getattr(L, "pending", False) and L.scale >= want * 0.99:
                continue
            if getattr(self, "_upgrade_view_only", False) and not self._layer_in_view(L):
                continue
            score = (0 if self._layer_in_view(L) else 1,
                     0 if L.visible else 1,
                     -i)
            if best_score is None or score < best_score:
                best_score = score
                best = L
        return best

    def _pump_decode(self):
        """每次解码一小批，然后重绘一次，界面始终可操作。"""
        if not self._loading:
            return
        import time as _t
        t0 = _t.time()
        decoded = 0
        while True:
            L = self._next_pending()
            if L is None:
                break
            self.materialize(L, self._upgrade_scale if getattr(self, "_upgrade_mode", False) else None)
            decoded += 1
            self._load_done += 1
            if _t.time() - t0 > 0.06:
                break
        # 内存上限：把最久未用的已解码层退回未解码状态
        if self._decoded_bytes > self._mem_limit:
            for i, L in enumerate(self.layers):
                if i == self.active or getattr(L, "pending", False) or L.loader is None:
                    continue
                if self._layer_in_view(L):
                    continue
                self._decoded_bytes -= L.img.width * L.img.height * 4
                L.img = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
                L.pending = True
                if self._decoded_bytes <= self._mem_limit * 0.8:
                    break
        if self._load_done < self._load_total:
            try:
                self.status.configure(text="正在解码图层… %d/%d（比例 %.3f）"
                                           % (self._load_done, self._load_total,
                                              getattr(self, "_upgrade_scale", 1.0)))
            except Exception:
                pass
            self.redraw()
            self.after(1, self._pump_decode)
        else:
            self._loading = False
            self._upgrade_view_only = False
            self._upgrade_mode = False
            self._upgrade_queue = []
            self._load_total = 0
            self._load_done = 0
            self.redraw()
            try:
                self.status.configure(text="")
            except Exception:
                pass
            self.toast("解码完成（比例 %.2f）" % getattr(self, "_upgrade_scale", 1.0))

    def queue_decode(self, layers, scale=1.0, label=""):
        """把一批图层排队按 scale 解码（在后台逐步进行）。"""
        self._upgrade_queue = [L for L in layers
                               if L.loader is not None and L.scale < scale * 0.999]
        self._upgrade_scale = float(scale)
        if not self._upgrade_queue:
            self.toast("所选图层已经是原分辨率" if label else "无需解码")
            return
        self._loading = True
        self._upgrade_mode = True
        self._load_total = len(self._upgrade_queue)
        self._load_done = 0
        try:
            self.status.configure(text="%s：0/%d" % (label or "正在解码", self._load_total))
        except Exception:
            pass
        self.after(1, self._pump_decode)

    def decode_active_full(self):
        if not (0 <= self.active < len(self.layers)):
            return
        L = self.layers[self.active]
        if L.loader is None:
            self.toast("该图层已是原分辨率")
            return
        self.materialize(L, 1.0)
        self.redraw()
        self.toast("当前图层已按原分辨率解码")

    def decode_view_full(self):
        if not self.layers:
            return
        seen = [L for L in self.layers if self._layer_in_view(L)]
        self.queue_decode(seen, 1.0, "按原分辨率解码视野内图层")

    def decode_all_full(self):
        if not self.layers:
            return
        if not messagebox.askyesno(
                "全部按原分辨率解码",
                "将把全部 %d 个图层解到原分辨率。\n"
                "超大 PSD 可能占用数 GB 内存并耗时数分钟。\n\n继续？" % len(self.layers)):
            return
        self._mem_limit = 4096 * 1024 * 1024
        self.queue_decode(list(self.layers), 1.0, "按原分辨率解码全部图层")

    def cancel_decode(self):
        self._upgrade_queue = []
        self._upgrade_mode = False
        self._loading = False
        self._load_total = 0
        self._load_done = 0
        self.toast("已停止解码")

    def maybe_upgrade(self):
        """放大后只把「当前图层」升到全分辨率；其余保持低分辨率以保证流畅。"""
        if not (0 <= self.active < len(self.layers)):
            return
        L = self.layers[self.active]
        if L.loader is None:
            return
        want = self._want_scale()
        if (not getattr(L, "pending", False) and L.scale >= want * 0.99) or want <= L.scale:
            return
        self._upgrade_view_only = True
        self.materialize(L, want)
        self.redraw()
        self.toast("巨型文档：仅当前图层按较高分辨率解码（其余保持低分辨率以保持流畅）")

    def start_progressive(self):
        want = self._want_scale()
        self._load_total = sum(1 for L in self.layers
                               if getattr(L, "pending", False) or (L.loader is not None and L.scale < want * 0.99))
        self._load_done = 0
        self._loading = self._load_total > 0
        if self._loading:
            self.fit_view()
            self.redraw()
            self.after(1, self._pump_decode)

    def _psd_import_worker(self, path, opts, dlg=None, prog=None, bar=None, lbl=None, state=None):
        import psd_io
        state = state or {"stop": False}

        def progress(i, total, name):
            if total and bar is not None and lbl is not None:
                bar["value"] = int(i * 100 / total)
                lbl.configure(text="%d/%d  %s" % (i, total, name[:24]))
                if dlg is not None:
                    dlg.update()

        t0 = __import__("time").time()
        doc_w, doc_h, items = psd_io.scan_psd(
            path, max_side=opts["max_side"], only_visible=opts["only_visible"],
            max_layers=opts["max_layers"])
        if not items:
            messagebox.showwarning("没有可导入的图层", "该 PSD 没有可识别的像素图层")
            return
        self.doc_w, self.doc_h = doc_w, doc_h
        self.layers = []
        for it in items:
            L = Layer(it["name"], Image.new("RGBA", (1, 1), (0, 0, 0, 0)), it["offset"])
            L.visible = it["visible"]
            L.opacity = it["opacity"]
            L.group = it["group"]
            L.loader = it["loader"]
            L.pending = True
            L._want_size = it["size"]
            self.layers.append(L)
        self.active = len(self.layers) - 1
        self.sel = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.psd_path = path
        self.source_path = path
        self._decoded_bytes = 0
        self.refresh_layers()
        self.start_progressive()
        try:
            import psd_io
            info = psd_io.probe_psd(path)
            kind = "%s（v%d）" % (info["kind"], info["version"])
            more = "，%d 通道，%d 位" % (info["channels"], info["depth"])
        except Exception:
            kind, more = "PSD/PSB", ""
        self.toast("%s 已打开：%d×%d，%d 层%s。当前为预览精度，用「解码 ▾」看原像素"
                   % (kind, self.doc_w, self.doc_h, len(items), more))

    def open_psd(self, path=None):
        try:
            import psd_io  # noqa: F401
        except Exception as ex:
            messagebox.showerror("PSD 支持不可用",
                                 "缺少 psd-tools / PhotoshopAPI 模块：\n%s" % ex)
            return
        if path is None:
            path = self.ask_open(
                title="打开 PSD / PSB",
                filetypes=[("Photoshop 文件 (PSD/PSB)", "*.psd *.psb"),
                           ("PSD 文件", "*.psd"),
                           ("PSB 大文档", "*.psb"),
                           ("所有文件", "*.*")])
            if not path:
                return
        win = tk.Toplevel(self)
        win.title("打开 PSD")
        win.configure(bg=PANEL)
        win.geometry("420x300")
        win.transient(self)
        tk.Label(win, text="文件：%s" % os.path.basename(path), bg=PANEL, fg=INK,
                 anchor="w").pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(win, text="最大边长（0 = 原始尺寸，不缩放；数值越大内存占用越高）",
                 bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=16)
        side = tk.IntVar(value=0)
        tk.Scale(win, from_=0, to=20000, resolution=500, orient="horizontal", variable=side,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338").pack(fill="x", padx=16)
        only_vis = tk.BooleanVar(value=False)
        tk.Checkbutton(win, text="只导入可见图层", variable=only_vis, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=16)
        tk.Label(win, text="图层数量上限（0 = 不限）", bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=16, pady=(6, 0))
        lim = tk.IntVar(value=0)
        tk.Entry(win, textvariable=lim, width=10, bg="#0f1626", fg=INK,
                 insertbackground=INK, relief="flat").pack(anchor="w", padx=16)

        def do_it():
            opts = {"max_side": int(side.get()), "only_visible": bool(only_vis.get()),
                    "max_layers": max(0, int(lim.get() or 0))}
            win.destroy()
            dlg = tk.Toplevel(self)
            dlg.title("读取 PSD…")
            dlg.configure(bg=PANEL)
            dlg.geometry("380x150")
            dlg.transient(self)
            lbl = tk.Label(dlg, text="准备中…", bg=PANEL, fg=INK, anchor="w")
            lbl.pack(fill="x", padx=14, pady=(14, 4))
            bar = ttk.Progressbar(dlg, maximum=100)
            bar.pack(fill="x", padx=14, pady=6)
            state = {"stop": False}
            tk.Button(dlg, text="取消", command=lambda: state.__setitem__("stop", True),
                      bg="#1a2338", fg=INK, relief="flat", pady=6).pack(fill="x", padx=14, pady=(0, 12))
            dlg.update()
            try:
                self._psd_import_worker(path, opts, dlg, bar, lbl, state)
                if state["stop"]:
                    self.toast("已取消导入")
            except Exception as ex:
                import traceback
                traceback.print_exc()
                messagebox.showerror("读取 PSD 失败", str(ex))
            finally:
                try:
                    dlg.destroy()
                except Exception:
                    pass

        bar2 = tk.Frame(win, bg=PANEL); bar2.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar2, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar2, text="开始导入", command=do_it, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))
