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

    def _has_pending(self):
        """是否还有需要解码的图层（不弹出升级队列）。"""
        if getattr(self, "_upgrade_queue", None):
            return True
        want = self._want_scale()
        for L in self.layers:
            if L.loader is None:
                continue
            if not getattr(L, "pending", False) and L.scale >= want * 0.99:
                continue
            if getattr(self, "_upgrade_view_only", False) and not self._layer_in_view(L):
                continue
            if not L.visible and not getattr(self, "_decode_hidden", False) and L.pending:
                continue
            return True
        return False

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
            # 大文件默认只解码可见图层；隐藏层在重新显示时按需解码
            if not L.visible and not getattr(self, "_decode_hidden", False) and L.pending:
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
        if self._has_pending() and self._load_done < self._load_total:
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
        hidden_ok = getattr(self, "_decode_hidden", False)
        self._load_total = sum(
            1 for L in self.layers
            if (getattr(L, "pending", False) or (L.loader is not None and L.scale < want * 0.99))
            and (L.visible or hidden_ok))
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

    # 超过这个体积的 PSD/PSB 会建议先转成本地缓存包（ZIP 图层包 / GMAP）
    PSD_CONVERT_BYTES = 100 * 1024 * 1024

    def should_convert_psd(self, path):
        """大文件是否需要先转换（供测试替换阈值）。"""
        try:
            return os.path.getsize(path) >= getattr(self, "PSD_CONVERT_BYTES", 100 * 1024 * 1024)
        except Exception:
            return False

    def psd_convert_dialog(self, path, size):
        """返回 ("zip"|"gmap"|"direct"|None, 目标路径)。"""
        import psd_io
        info = {}
        try:
            info = psd_io.probe_psd(path)
        except Exception:
            pass
        win = tk.Toplevel(self)
        win.title("超大 PSD / PSB")
        win.configure(bg=PANEL)
        win.geometry("460x360")
        win.transient(self)

        tk.Label(win, text="文件较大：%.0f MB" % (size / 1e6), bg=PANEL, fg="#ffd166",
                 anchor="w", font=("Microsoft YaHei", 11, "bold")).pack(fill="x", padx=16, pady=(14, 2))
        desc = "%s，%d×%d，%d 层" % (info.get("kind", "PSD/PSB"),
                                     info.get("width", 0), info.get("height", 0),
                                     info.get("layer_count", 0))
        tk.Label(win, text=desc, bg=PANEL, fg=DIM, anchor="w").pack(fill="x", padx=16)
        tk.Label(win, text="直接打开需要逐层解码，之后每次打开都要重来。\n"
                           "先转成本地缓存包再打开会快很多（只需转一次）。",
                 bg=PANEL, fg=INK, anchor="w", justify="left").pack(fill="x", padx=16, pady=(8, 0))

        mode = tk.StringVar(value="zip")
        for val, title, note in (
                ("zip", "转成 ZIP 图层包（推荐）", "保留图层、组、偏移；以后秒开，可继续编辑"),
                ("gmap", "转成 GMAP 地图包", "压平成瓦片地图，用于 GameMap；不再有图层"),
                ("direct", "直接打开", "不转换，按预览精度逐层解码")):
            tk.Radiobutton(win, text=title, value=val, variable=mode, bg=PANEL, fg=INK,
                           selectcolor="#1a2338", activebackground=PANEL,
                           anchor="w").pack(fill="x", padx=14)
            tk.Label(win, text="    " + note, bg=PANEL, fg=DIM, anchor="w",
                     font=("Microsoft YaHei", 8)).pack(fill="x", padx=14)

        result = {"mode": None, "out": None}

        def ok():
            m = mode.get()
            if m == "direct":
                result["mode"] = "direct"
                win.destroy()
                return
            ext = ".zip" if m == "zip" else ".gmap"
            types = [("ZIP 图层包", "*.zip")] if m == "zip" else [("GameMap 地图包", "*.gmap")]
            base = os.path.splitext(path)[0]
            out = self.ask_save(title="保存转换结果", initialfile=os.path.basename(base) + ext,
                                defaultextension=ext, filetypes=types)
            if not out:
                return
            result["mode"] = m
            result["out"] = out
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="继续", command=ok, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))
        win.wait_window()
        return result["mode"], result["out"]

    def convert_psd_pack(self, path, out_path, kind="zip"):
        """把 PSD/PSB 解码并写成缓存包：zip=图层包，gmap=瓦片地图。"""
        import psd_io
        win = tk.Toplevel(self)
        win.title("正在转换…")
        win.configure(bg=PANEL)
        win.geometry("400x150")
        win.transient(self)
        lbl = tk.Label(win, text="读取结构…", bg=PANEL, fg=INK, anchor="w")
        lbl.pack(fill="x", padx=14, pady=(14, 4))
        bar = ttk.Progressbar(win, maximum=100)
        bar.pack(fill="x", padx=14, pady=6)
        state = {"stop": False}
        tk.Button(win, text="取消", command=lambda: state.__setitem__("stop", True),
                  bg="#1a2338", fg=INK, relief="flat", pady=4).pack(fill="x", padx=14)
        win.update()

        try:
            doc_w, doc_h, items = psd_io.scan_psd(path, max_side=0, only_visible=False)
        except Exception as ex:
            win.destroy()
            messagebox.showerror("读取失败", str(ex))
            return None

        total = len(items)
        try:
            if kind == "zip":
                # 流式：解一层写一层，不把所有图层的像素都留在内存里
                import json
                manifest = {"width": int(doc_w), "height": int(doc_h), "layers": [],
                            "note": "每层 PNG 只包含自身内容，位置见 offset"}
                preview_k = min(1.0, 4096.0 / float(max(1, max(doc_w, doc_h))))
                pw = max(1, int(round(doc_w * preview_k)))
                ph = max(1, int(round(doc_h * preview_k)))
                preview = Image.new("RGBA", (pw, ph), (255, 255, 255, 0))
                with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
                    for i, it in enumerate(items):
                        if state["stop"]:
                            raise RuntimeError("cancelled")
                        img = it["loader"](1.0)
                        if img is None:
                            continue
                        safe = "".join(ch for ch in (it["name"] or "layer")
                                       if ch not in '\\/:*?"<>|') or "layer"
                        fn = "%02d_%s.png" % (i, safe)
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        z.writestr(fn, buf.getvalue())
                        off = it["offset"]
                        manifest["layers"].append({
                            "index": i, "name": it["name"], "file": fn,
                            "offset": [int(off[0]), int(off[1])],
                            "visible": bool(it["visible"]),
                            "opacity": float(it["opacity"]),
                            "group": it["group"]})
                        if it["visible"]:
                            pv = img
                            if abs(float(it["opacity"]) - 1.0) > 0.001:
                                pv = pv.copy()
                                pv.putalpha(pv.split()[3].point(
                                    lambda v: int(v * float(it["opacity"]))))
                            if preview_k != 1.0:
                                pv = pv.resize((max(1, int(round(pv.width * preview_k))),
                                                max(1, int(round(pv.height * preview_k)))),
                                               Image.BILINEAR)
                            try:
                                preview.alpha_composite(
                                    pv, (int(round(off[0] * preview_k)),
                                         int(round(off[1] * preview_k))))
                            except Exception:
                                pass
                        bar["value"] = int((i + 1) * 100 / max(1, total))
                        lbl.configure(text="解码 %d / %d  %s" % (i + 1, total, it["name"][:20]))
                        win.update()
                    buf = io.BytesIO()
                    preview.convert("RGB").save(buf, format="PNG")
                    z.writestr("composite.png", buf.getvalue())
                    manifest["previewScale"] = preview_k
                    z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            else:
                # gmap 需要整幅合成，图层多时同样流式解码后立即叠加并释放
                layers = []
                for i, it in enumerate(items):
                    if state["stop"]:
                        raise RuntimeError("cancelled")
                    img = it["loader"](1.0)
                    if img is None:
                        continue
                    layers.append({"name": it["name"], "img": img, "offset": it["offset"],
                                   "visible": it["visible"], "opacity": it["opacity"],
                                   "group": it["group"]})
                    bar["value"] = int((i + 1) * 100 / max(1, total))
                    lbl.configure(text="解码 %d / %d  %s" % (i + 1, total, it["name"][:20]))
                    win.update()
                lbl.configure(text="生成瓦片…"); win.update()
                self.build_gmap_from(layers, doc_w, doc_h, out_path)
                layers = None
        except RuntimeError:
            win.destroy()
            self.toast("已取消转换")
            return None
        except Exception as ex:
            win.destroy()
            messagebox.showerror("转换失败", "%s\n\n%s" % (type(ex).__name__, ex))
            return None
        win.destroy()
        self.toast("已转换：%s" % os.path.basename(out_path))
        return out_path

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
        if self.should_convert_psd(path):
            try:
                size = os.path.getsize(path)
            except Exception:
                size = 0
            mode, out = self.psd_convert_dialog(path, size)
            if mode is None:
                return
            if mode in ("zip", "gmap"):
                made = self.convert_psd_pack(path, out, mode)
                if made:
                    self.open_archive(made)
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
