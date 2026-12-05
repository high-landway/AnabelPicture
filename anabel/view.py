"""AnabelPicture — view 相关功能"""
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

class ViewMixin:
    def canvas_size(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 50 or h < 50:          # 窗口尚未布局完成时给个合理的默认值
            w, h = max(w, 1200), max(h, 800)
        return int(w), int(h)

    def screen_to_doc(self, sx, sy):
        return (self.ox + sx / self.zoom, self.oy + sy / self.zoom)

    def fit_view(self):
        if not self.doc_w:
            return
        vw, vh = self.canvas_size()
        self.zoom = min(vw / self.doc_w, vh / self.doc_h) * 0.998
        self.ox = (self.doc_w - vw / self.zoom) / 2
        self.oy = (self.doc_h - vh / self.zoom) / 2
        self.redraw()

    def _mip(self, layer, level):
        """按 2^k 逐级缩小的缓存，缩小显示时从低分辨率层采样，避免整层重采样。"""
        if level <= 0 or layer.img.width <= 0:
            return layer.img
        mips = getattr(layer, "_mips", None)
        src_id = id(layer.img)
        if mips is None or getattr(layer, "_mips_src", None) != src_id:
            layer._mips = mips = {}
            layer._mips_src = src_id
        if level not in mips:
            base = self._mip(layer, level - 1)
            mips[level] = base.reduce(2) if base.width > 64 and base.height > 64 else base
        return mips[level]

    def prewarm_mips(self, level=None):
        """预先构建 mipmap 缓存，避免首帧对整幅大图反复重采样。"""
        if not self.layers or not self.doc_w:
            return 0
        if level is None:
            level = min(4, max(0, int(math.floor(math.log2(
                max(1.0, max(self.doc_w, self.doc_h) / 900.0))))))
        built = 0
        for L in self.layers:
            if L.img.width <= 1 or getattr(L, "pending", False):
                continue
            try:
                self._mip(L, max(0, level))
            except Exception:
                continue
            built += 1
        return built

    def _layer_sig(self, L):
        return (id(L.img), getattr(L, "version", 0), L.visible,
                round(L.opacity, 3), L.offset, L.img.size)

    def _plate_scale(self):
        """底板分辨率：最多约 2048 像素，巨型文档用它做快速合成。"""
        if not self.doc_w or not self.doc_h:
            return 1.0
        s = 2048.0 / float(max(self.doc_w, self.doc_h))
        return max(0.015625, min(1.0, s))

    def _plate(self, start, end):
        """把 [start,end) 范围合成到一张低分辨率底板上，带缓存。"""
        ps = self._plate_scale()
        pw = max(1, int(round(self.doc_w * ps)))
        ph = max(1, int(round(self.doc_h * ps)))
        key = (pw, ph, self.doc_w, self.doc_h,
               tuple(self._layer_sig(self.layers[i]) for i in range(start, end)))
        cache_attr = "_plate_below" if start == 0 else "_plate_above"
        key_attr = "_plate_below_key" if start == 0 else "_plate_above_key"
        if getattr(self, key_attr, None) == key and getattr(self, cache_attr, None) is not None:
            return getattr(self, cache_attr)
        img = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        for i in range(start, end):
            L = self.layers[i]
            if not L.visible or getattr(L, "pending", False):
                continue
            layer = L.img
            src_scale = getattr(L, "scale", 1.0) or 1.0
            f = ps / src_scale
            if abs(f - 1.0) > 1e-6:
                layer = layer.resize((max(1, int(round(layer.width * f))),
                                      max(1, int(round(layer.height * f)))), Image.BILINEAR)
            if L.opacity < 0.999:
                layer = layer.copy()
                layer.putalpha(layer.split()[3].point(lambda v: int(v * L.opacity)))
            pos = (int(round(L.offset[0] * ps)), int(round(L.offset[1] * ps)))
            img.alpha_composite(layer, pos) if (pos[0] >= 0 and pos[1] >= 0 and
                                                pos[0] + layer.width <= img.width and
                                                pos[1] + layer.height <= img.height) \
                else img.paste(layer, pos, layer)
        setattr(self, cache_attr, img)
        setattr(self, key_attr, key)
        return img

    def _draw_one(self, base, src, offset, opacity, z, level, view, src_scale=1.0):
        """把 src 画到 base。src_scale = src 像素 / 文档像素。

        level > 0 说明 src 是 1/2^level 的 mipmap，必须把比例折算进去，
        否则图层会按 1/2^k 绘制，画面看起来“缩到某个角落”。
        """
        if level and abs(src_scale - 1.0) < 1e-9:
            # 兜底：调用方没给比例时，按“该图层 1/2^level 的 mipmap”估算
            src_scale = 1.0 / float(1 << int(level))
        lx0 = offset[0]
        ly0 = offset[1]
        lw = src.width / float(src_scale)
        lh = src.height / float(src_scale)
        lx1 = lx0 + lw
        ly1 = ly0 + lh
        if lx1 <= view[0] or ly1 <= view[1] or lx0 >= view[2] or ly0 >= view[3]:
            return
        f = float(src_scale)
        x0 = max(lx0, view[0]); y0 = max(ly0, view[1])
        x1 = min(lx1, view[2]); y1 = min(ly1, view[3])
        if x1 <= x0 or y1 <= y0:
            return
        box = (int((x0 - lx0) * f), int((y0 - ly0) * f),
               int(math.ceil((x1 - lx0) * f)), int(math.ceil((y1 - ly0) * f)))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        sw = max(1, int(round((x1 - x0) * z)))
        sh = max(1, int(round((y1 - y0) * z)))
        crop = src.crop(box)
        if crop.size != (sw, sh):
            crop = crop.resize((sw, sh), Image.NEAREST if z * f >= 1 else Image.BILINEAR)
        if opacity < 0.999:
            crop.putalpha(crop.split()[3].point(lambda v: int(v * opacity)))
        base.alpha_composite(crop, (max(0, int(round((x0 - self.ox) * z))),
                                    max(0, int(round((y0 - self.oy) * z)))))

    def compose(self, vw, vh):
        base = Image.new("RGBA", (vw, vh), (255, 255, 255, 255))
        z = self.zoom
        if not self.doc_w or not self.doc_h:
            return base
        level = 0
        if z < 0.5:
            level = min(4, max(0, int(math.floor(math.log2(1.0 / max(z, 1e-6))))))
        view = (self.ox, self.oy, self.ox + vw / z, self.oy + vh / z)
        n = len(self.layers)
        act = self.active if 0 <= self.active < n else n

        if self._loading:
            drawn = 0
            for layer in self.layers:
                if not layer.visible or getattr(layer, "pending", False):
                    continue
                if not self._layer_in_view(layer):
                    continue
                self._draw_one(base, self._mip(layer, level), layer.offset,
                               layer.opacity, z, level, view,
                               src_scale=(getattr(layer, "scale", 1.0) or 1.0) / (1 << level))
                drawn += 1
                if drawn > 120:
                    break
            return base

        ps = self._plate_scale()
        use_plate = (n > 8) and (z <= ps * 2.2)

        if not use_plate:
            for layer in self.layers:
                if not layer.visible or getattr(layer, "pending", False):
                    continue
                if not self._layer_in_view(layer):
                    continue
                self._draw_one(base, self._mip(layer, level), layer.offset,
                               layer.opacity, z, level, view,
                               src_scale=(getattr(layer, "scale", 1.0) or 1.0) / (1 << level))
            return base

        below = self._plate(0, act) if act > 0 else None
        above = self._plate(act + 1, n) if act < n - 1 else None
        if below is not None:
            self._draw_one(base, below, (0, 0), 1.0, z, 0, view, src_scale=ps)
        if 0 <= act < n:
            L = self.layers[act]
            if L.visible and not getattr(L, "pending", False):
                self._draw_one(base, self._mip(L, level), L.offset, L.opacity, z, level, view,
                               src_scale=(getattr(L, "scale", 1.0) or 1.0) / (1 << level))
        if above is not None:
            self._draw_one(base, above, (0, 0), 1.0, z, 0, view, src_scale=ps)
        return base

    def redraw(self):
        vw, vh = self.canvas_size()
        if not self.doc_w:
            self.canvas.delete("all")
            self.canvas.create_text(vw / 2, vh / 2 - 12, text="点击「打开地图」导入图片",
                                    fill="#8a94a6", font=("Microsoft YaHei", 16))
            return
        img = self.compose(vw, vh)
        self._draw_ref_overlay(img, vw, vh)
        if self.preview_img is not None:
            z = self.zoom
            x0 = max(0.0, self.ox); y0 = max(0.0, self.oy)
            x1 = min(float(self.doc_w), self.ox + vw / z)
            y1 = min(float(self.doc_h), self.oy + vh / z)
            if x1 > x0 and y1 > y0:
                box = (int(x0), int(y0), int(math.ceil(x1)), int(math.ceil(y1)))
                ov = self.preview_img.crop(box)
                ov = ov.resize((max(1, int(round(ov.width * z))), max(1, int(round(ov.height * z)))),
                               Image.NEAREST if z >= 1 else Image.BILINEAR)
                ov.putalpha(ov.split()[3].point(lambda v: int(v * 0.55)))
                img.alpha_composite(ov, (int(round((box[0] - self.ox) * z)),
                                         int(round((box[1] - self.oy) * z))))
        if self.sel:
            d = ImageDraw.Draw(img)
            a = (int((self.sel[0] - self.ox) * self.zoom), int((self.sel[1] - self.oy) * self.zoom))
            b = (int((self.sel[2] - self.ox) * self.zoom), int((self.sel[3] - self.oy) * self.zoom))
            d.rectangle([a, b], outline=(57, 231, 255, 255), width=2)
        self.photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.draw_ref()

    def toggle_ref_on_canvas(self):
        self.ref_on_canvas = bool(self.ref_canvas_chk.get())
        if self.ref_on_canvas:
            if self.ref_img is None:
                self.toast("请先打开参考图")
                self.ref_canvas_chk.set(False)
                self.ref_on_canvas = False
                return
            self.ref_scale = min(self.doc_w / self.ref_img.width,
                                 self.doc_h / self.ref_img.height) if self.doc_w else 1.0
            self.ref_pos = [(self.doc_w - self.ref_img.width * self.ref_scale) / 2,
                            (self.doc_h - self.ref_img.height * self.ref_scale) / 2]
            self.set_tool("ref_move")
            self.toast("参考图已叠到画布：用「拖参考」拖动，滚轮可缩放参考图")
        self._sync_ref_visible()
        self.redraw()

    def _draw_ref_overlay(self, img, vw, vh):
        if not self.ref_on_canvas or self.ref_img is None:
            return
        z = self.zoom
        rw = self.ref_img.width * self.ref_scale
        rh = self.ref_img.height * self.ref_scale
        rx, ry = self.ref_pos
        x0 = max(rx, self.ox); y0 = max(ry, self.oy)
        x1 = min(rx + rw, self.ox + vw / z); y1 = min(ry + rh, self.oy + vh / z)
        if x1 <= x0 or y1 <= y0:
            return
        sx0 = (x0 - rx) / self.ref_scale; sy0 = (y0 - ry) / self.ref_scale
        sx1 = (x1 - rx) / self.ref_scale; sy1 = (y1 - ry) / self.ref_scale
        box = (max(0, int(sx0)), max(0, int(sy0)),
               min(self.ref_img.width, int(math.ceil(sx1))),
               min(self.ref_img.height, int(math.ceil(sy1))))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        crop = self.ref_img.crop(box).convert("RGBA")
        tw = max(1, int(round((x1 - x0) * z)))
        th = max(1, int(round((y1 - y0) * z)))
        crop = crop.resize((tw, th), Image.BILINEAR if z < 1 else Image.NEAREST)
        crop.putalpha(crop.split()[3].point(lambda v: int(v * self.ref_alpha)))
        img.alpha_composite(crop, (int(round((x0 - self.ox) * z)), int(round((y0 - self.oy) * z))))

    def _sync_ref_visible(self):
        need = (self.ref_img is not None and self.mode in ("split", "overlay")
                and not self.ref_on_canvas)
        try:
            mapped = bool(self.ref_canvas.winfo_ismapped())
            if need and not mapped:
                self.ref_canvas.pack(side="right", fill="y")
                self.ref_canvas.configure(width=380)
            elif not need and mapped:
                self.ref_canvas.pack_forget()
        except Exception:
            pass

    def draw_ref(self):
        self._sync_ref_visible()
        self.ref_canvas.delete("all")
        if self.ref_img is None or self.mode == "single":
            return
        vw = max(1, self.ref_canvas.winfo_width())
        vh = max(1, self.ref_canvas.winfo_height())
        if self.mode == "overlay":
            main = self.compose(vw, vh)
            ref = self.ref_img.convert("RGBA")
            ref = ref.resize((vw, vh), Image.BILINEAR)
            blended = Image.blend(main, ref, 1 - self.ref_alpha)
            self.ref_photo = ImageTk.PhotoImage(blended)
        else:
            zoom = min(vw / self.ref_img.width, vh / self.ref_img.height) * 0.96
            w = max(1, int(self.ref_img.width * zoom)); h = max(1, int(self.ref_img.height * zoom))
            self.ref_photo = ImageTk.PhotoImage(self.ref_img.convert("RGB").resize((w, h), Image.BILINEAR))
        self.ref_canvas.create_image(vw // 2, vh // 2, anchor="center", image=self.ref_photo)

    def on_wheel(self, e):
        if not self.doc_w:
            return
        if not self._loading:
            self.maybe_upgrade()
        if self.tool == "ref_move" and self.ref_on_canvas and self.ref_img is not None:
            f = 1.08 if e.delta > 0 else 1 / 1.08
            self.ref_scale = max(0.02, min(30, self.ref_scale * f))
            self.redraw()
            return
        mx, my = e.x, e.y
        dx, dy = self.screen_to_doc(mx, my)
        factor = 1.15 if e.delta > 0 else 1 / 1.15
        self.zoom = max(0.02, min(40, self.zoom * factor))
        self.ox = dx - mx / self.zoom
        self.oy = dy - my / self.zoom
        self.redraw()

    def on_mid(self, e):
        self.drag_mode = "pan"
        self.drag = (e.x, e.y)

    def on_mid_drag(self, e):
        if self.drag_mode != "pan":
            return
        dx = (e.x - self.drag[0]) / self.zoom
        dy = (e.y - self.drag[1]) / self.zoom
        self.ox -= dx; self.oy -= dy
        self.drag = (e.x, e.y)
        self.redraw()

    def on_motion(self, e):
        if not self.doc_w:
            return
        x, y = self.screen_to_doc(e.x, e.y)
        self.title(f"{APP_TITLE} — x {int(x)} y {int(y)} · {int(self.zoom*100)}% · {self.doc_w}×{self.doc_h}")

    def on_press(self, e):
        if not self.doc_w:
            return
        x, y = self.screen_to_doc(e.x, e.y)
        cb = getattr(self, "_pick_cb", None)
        if cb is not None:
            self._pick_cb = None
            img = self.flatten()
            px = img.getpixel((max(0, min(img.width - 1, int(x))),
                               max(0, min(img.height - 1, int(y)))))
            cb(px[:3])
            return
        if self.tool == "pan":
            self.drag_mode = "pan"; self.drag = (e.x, e.y); return
        if self.tool == "rect":
            self.drag_mode = "rect"; self.drag = (x, y); self.sel = (x, y, x, y); return
        if self.tool == "pick":
            self.pick_color_at(int(x), int(y)); return
        if self.tool == "text":
            self.text_dialog(x, y); return
        if self.tool == "ref_move":
            self.drag_mode = "ref"; self.drag = (x, y); return
        if self.tool == "bucket":
            self.bucket_fill(x, y); return
        if self.tool == "move_layer":
            L = self.active_layer()
            if L is None:
                return
            self.push_undo()
            self.drag_mode = "movelayer"
            self.drag = (x, y)
            self._move_start = L.offset
            return
        if self.tool == "scale_layer":
            L = self.active_layer()
            if L is None:
                return
            self.push_undo()
            self.drag_mode = "scalelayer"
            self.drag = (x, y)
            self._scale_start = (L.img.size, L.offset)
            return
        if self.tool == "mask_tool":
            self.mask_dialog(); self.set_tool("brush"); return
        if self.tool in ("brush", "eraser", "color_erase"):
            self.push_undo()
            self.stroke_region = None
            L0 = self.active_layer()
            if L0 is not None and getattr(L0, "mask", None) is not None:
                allowed = np.asarray(L0.mask) > 127
                if not (0 <= int(y) < allowed.shape[0] and 0 <= int(x) < allowed.shape[1]
                        and allowed[int(y), int(x)]):
                    # 起点在禁止区，找一个最近的可画点
                    ys, xs = np.nonzero(allowed)
                    if xs.size:
                        d2 = (xs - x) ** 2 + (ys - y) ** 2
                        k = int(np.argmin(d2))
                        x, y = float(xs[k]), float(ys[k])
                self.stroke_region = self._flood(allowed, int(x), int(y))
            self.drag_mode = "paint"; self.last_doc = (x, y)
            self.paint_at(x, y)

    def on_drag(self, e):
        if not self.doc_w or not self.drag_mode:
            return
        if self.drag_mode == "pan":
            dx = (e.x - self.drag[0]) / self.zoom
            dy = (e.y - self.drag[1]) / self.zoom
            self.ox -= dx; self.oy -= dy; self.drag = (e.x, e.y)
            self.request_redraw(); return
        x, y = self.screen_to_doc(e.x, e.y)
        if self.drag_mode == "rect":
            self.sel = (min(self.drag[0], x), min(self.drag[1], y),
                        max(self.drag[0], x), max(self.drag[1], y))
            self.redraw(); return
        if self.drag_mode == "scalelayer":
            L = self.active_layer()
            if L is None:
                return
            (sw, sh), (sx, sy) = getattr(self, "_scale_start", (L.img.size, L.offset))
            dx = x - self.drag[0]; dy = y - self.drag[1]
            f = max(0.05, min(20.0, 1.0 + (dx - dy) / 200.0))
            nw = max(1, int(round(sw * f))); nh = max(1, int(round(sh * f)))
            if nw == L.img.width and nh == L.img.height:
                return
            self.apply_layer_size(L, nw, nh, anchor="center", filt=Image.BILINEAR, undo=False)
            self.request_redraw()
            try:
                self.status.configure(text="图层尺寸：%d × %d（%.0f%%）"
                                      % (nw, nh, f * 100))
            except Exception:
                pass
            return
        if self.drag_mode == "movelayer":
            L = self.active_layer()
            if L is None:
                return
            st = getattr(self, "_move_start", L.offset)
            dx = int(round(x - self.drag[0])); dy = int(round(y - self.drag[1]))
            L.offset = (st[0] + dx, st[1] + dy)
            L.version = getattr(L, "version", 0) + 1
            self.touch()
            self.request_redraw()
            try:
                self.status.configure(text="图层位置：%d, %d" % L.offset)
            except Exception:
                pass
            return
        if self.drag_mode == "ref":
            dx = x - self.drag[0]; dy = y - self.drag[1]
            self.ref_pos[0] += dx; self.ref_pos[1] += dy
            self.drag = (x, y)
            self.request_redraw(); return
        if self.drag_mode == "paint" and self.last_doc:
            self.stroke(self.last_doc, (x, y))
            self.last_doc = (x, y)
            self.request_redraw()

    def on_release(self, e):
        was = self.drag_mode
        self.drag_mode = None
        self.drag = None
        self.last_doc = None
        self.stroke_region = None
        self.request_redraw(force=True)
        if was == "rect" and self.rect_purpose == "layers" and self.sel_rect():
            self.select_layers_in_rect(self.sel_rect())
            return
        if was == "rect" and self.pending_action and self.sel_rect():
            names = {"sharpen": "线条清晰化", "crop": "裁剪", "filter": "高级筛选",
                     "extract_river": "提取河流", "extract_border": "提取国界",
                     "coastline": "提取海岸线", "recolor": "一键换色"}
            r = self.sel_rect()
            self.show_confirm("选区 %d × %d  ·  %s  —  点“确认”执行 / Esc 取消"
                              % (r[2] - r[0], r[3] - r[1], names.get(self.pending_action, "操作")))

    def on_right_press(self, e):
        m = tk.Menu(self, tearoff=0)
        has = self.sel_rect() is not None
        m.add_command(label="裁剪到选区", command=self.crop_to_sel, state="normal" if has else "disabled")
        m.add_command(label="取消选区", command=self.clear_sel, state="normal" if self.sel else "disabled")
        m.add_separator()
        m.add_command(label="复制选区", command=self.copy_sel, state="normal" if has else "disabled")
        m.add_command(label="粘贴", command=self.paste, state="normal" if self.clip_img else "disabled")
        m.add_command(label="删除选区内容", command=self.delete_sel, state="normal" if has else "disabled")
        m.add_command(label="填充选区", command=self.fill_sel, state="normal" if has else "disabled")
        m.add_separator()
        m.add_command(label="复制图层", command=self.layer_dup)
        m.add_command(label="高级合并…", command=self.merge_dialog)
        m.add_command(label="提取海岸线…", command=self.coastline_dialog)
        m.add_command(label="高级筛选…", command=self.filter_dialog)
        m.add_command(label="一键换色…", command=self.replace_color_dialog)
        m.add_command(label="线条清晰化（选区）", command=self.sharpen_lines, state="normal" if has else "disabled")
        m.add_separator()
        m.add_command(label="提取河流（高级选项）", command=lambda: self.extract_dialog("river"))
        m.add_command(label="提取边界（高级选项）", command=lambda: self.extract_dialog("border"))
        m.add_separator()
        m.add_command(label="导出选区 PNG", command=self.export_sel, state="normal" if has else "disabled")
        m.add_command(label="缩放到选区", command=self.zoom_to_sel, state="normal" if has else "disabled")
        m.add_command(label="适应窗口", command=self.fit_view)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def set_mode(self, m):
        self.mode = m
        self.draw_ref()

    def open_ref(self):
        path = self.ask_open(filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp"), ("全部", "*.*")])
        if not path:
            return
        self.ref_img = Image.open(path).convert("RGB")
        self.draw_ref()

    def clear_ref(self):
        self.ref_img = None
        self.ref_canvas.delete("all")

    def zoom_to_sel(self):
        r = self.sel_rect()
        if not r:
            return
        vw, vh = self.canvas_size()
        w = r[2] - r[0]; h = r[3] - r[1]
        self.zoom = min(vw / w, vh / h) * 0.92
        self.ox = r[0] - (vw / self.zoom - w) / 2
        self.oy = r[1] - (vh / self.zoom - h) / 2
        self.redraw()
