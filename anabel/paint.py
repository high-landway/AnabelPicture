"""AnabelPicture — paint 相关功能"""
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
from .core import CoreMixin
import psd_io

class PaintMixin:
    @staticmethod
    def brush_dir():
        d = os.path.join(CoreMixin.data_dir(), "brushes")
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
        return d

    def load_custom_brushes(self):
        self.custom_brushes = []
        d = self.brush_dir()
        try:
            for fn in sorted(os.listdir(d)):
                if not fn.lower().endswith(".png"):
                    continue
                path = os.path.join(d, fn)
                img = Image.open(path).convert("L")
                self.custom_brushes.append({"name": os.path.splitext(fn)[0], "path": path, "mask": img})
        except Exception:
            pass

    def save_custom_brush(self, mask, name):
        try:
            safe = "".join(ch for ch in name if ch not in '\\/:*?"<>|')[:40] or "brush"
            path = os.path.join(self.brush_dir(), safe + ".png")
            mask.convert("L").save(path)
            self.custom_brushes.append({"name": safe, "path": path, "mask": mask.convert("L")})
            return safe
        except Exception:
            return name

    def set_brush(self, kind, mask=None, name=None):
        self.brush_kind = kind
        self.brush_img = mask
        self._tip_cache = None
        if name:
            self.brush_name = name
        elif kind == "round":
            self.brush_name = "圆形"
        elif kind == "pixel":
            self.brush_name = "像素"
        elif kind == "binary":
            self.brush_name = "二值"
        try:
            self.brush_label.configure(text="当前笔刷：" + self.brush_name[:20])
        except Exception:
            pass

    def brush_menu(self, event):
        m = tk.Menu(self, tearoff=0)
        for kind, label in (("round", "圆形笔刷"), ("pixel", "像素笔刷"), ("binary", "二值笔刷")):
            mark = "● " if (self.brush_kind == kind and self.brush_img is None) else "○ "
            m.add_command(label=mark + label,
                          command=lambda k=kind: self.set_brush(k))
        if self.custom_brushes:
            m.add_separator()
            for b in self.custom_brushes:
                mark = "● " if (self.brush_img is b["mask"]) else "○ "
                m.add_command(label=mark + b["name"],
                              command=lambda bb=b: self.set_brush("custom", bb["mask"], bb["name"]))
        m.add_separator()
        m.add_command(label="导入笔刷图片…", command=self.load_brush)
        m.add_command(label="导入 .abr 笔刷集…", command=self.load_abr)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def load_brush(self):
        from tkinter import filedialog as fd
        path = fd.askopenfilename(title="选择笔刷图片（PNG 最佳，透明=不画）",
                                  filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"),
                                             ("全部", "*.*")])
        if not path:
            return
        try:
            img = Image.open(path).convert("RGBA")
        except Exception as ex:
            messagebox.showerror("笔刷导入失败", str(ex))
            return
        alpha = img.split()[3]
        if alpha.getextrema()[0] >= 250:        # 没有透明通道 → 用亮度取反当蒙版
            lum = img.convert("L")
            alpha = Image.eval(lum, lambda v: 255 - v)
        if alpha.getextrema()[1] == 0:
            messagebox.showwarning("笔刷无效", "这张图是全透明的，无法当笔刷")
            return
        added = self.save_custom_brush(alpha, os.path.splitext(os.path.basename(path))[0])
        self.set_brush("custom", alpha, added)
        self.toast("笔刷已导入并加入笔刷列表：" + added)

    @staticmethod
    def _abr_packbits(data, expect):
        """解 PackBits，返回 (bytes, 消耗长度)。"""
        out = bytearray()
        i = 0
        n = len(data)
        while i < n and len(out) < expect:
            b = data[i]; i += 1
            if b < 128:
                cnt = b + 1
                out += data[i:i + cnt]; i += cnt
            elif b > 128:
                cnt = 257 - b
                if i >= n:
                    break
                out += bytes([data[i]]) * cnt; i += 1
            else:
                break
        return bytes(out), i

    def _abr_decode_bitmap(self, payload):
        """在 brush 块里寻找并解码 8 位灰度位图，返回 PIL L 图或 None。"""
        import struct
        n = len(payload)
        if n < 16:
            return None
        best = None
        for pos in range(0, min(n - 12, 80)):
            comp = payload[pos]
            if comp not in (0, 1):
                continue
            for dim_pos in (pos + 1, pos + 3, pos + 5, pos + 9):
                if dim_pos + 4 > n:
                    continue
                w, h = struct.unpack(">HH", payload[dim_pos:dim_pos + 4])
                if not (1 <= w <= 4096 and 1 <= h <= 4096):
                    continue
                body_start = dim_pos + 4
                body = payload[body_start:]
                if comp == 0:
                    need = w * h
                    if len(body) < need:
                        continue
                    img = Image.frombytes("L", (w, h), body[:need])
                    return img
                # RLE：先试 u16 行长度表，再试无表
                for table_bytes in (2 * h, 4 * h, 0):
                    if table_bytes and len(body) < table_bytes:
                        continue
                    data_start = body_start + table_bytes
                    data = payload[data_start:]
                    rows = []
                    cursor = 0
                    ok = True
                    for y in range(h):
                        if table_bytes:
                            if table_bytes == 2 * h:
                                ln = struct.unpack(">H", body[2 * y:2 * y + 2])[0]
                            else:
                                ln = struct.unpack(">I", body[4 * y:4 * y + 4])[0]
                            chunk = data[cursor:cursor + ln]
                            cursor += ln
                        else:
                            chunk = data
                        row, used = self._abr_packbits(chunk, w)
                        if len(row) < w:
                            ok = False
                            break
                        rows.append(row[:w])
                        if not table_bytes:
                            data = data[used:]
                    if ok and len(rows) == h:
                        buf = b"".join(rows)
                        img = Image.frombytes("L", (w, h), buf)
                        if best is None or img.width * img.height > best.width * best.height:
                            best = img
                        break
        return best

    def _parse_abr(self, path):
        import struct
        raw = open(path, "rb").read()
        if raw[:4] != b"8BPS":
            raise ValueError("不是 Photoshop 笔刷文件（缺少 8BPS 标记）")
        version = struct.unpack(">H", raw[4:6])[0]
        pos = 6
        if version == 2:
            pos += 6
        if pos + 2 > len(raw):
            raise ValueError("文件长度异常")
        count = struct.unpack(">H", raw[pos:pos + 2])[0]
        pos += 2
        brushes = []
        for i in range(count):
            if pos + 6 > len(raw):
                break
            btype, bsize = struct.unpack(">HI", raw[pos:pos + 6])
            pos += 6
            payload = raw[pos:pos + bsize]
            pos += bsize
            if btype == 2 and payload:
                img = self._abr_decode_bitmap(payload)
                if img is not None:
                    brushes.append((img.width, img.height, img))
        return brushes

    def load_abr(self):
        from tkinter import filedialog as fd
        path = fd.askopenfilename(title="选择 Photoshop 笔刷集", filetypes=[("Photoshop 笔刷", "*.abr"), ("全部", "*.*")])
        if not path:
            return
        try:
            brushes = self._parse_abr(path)
        except Exception as ex:
            messagebox.showerror("无法解析 .abr", "%s\n\n建议：在 Photoshop/Krita 中把笔刷导出为 PNG，再用「导入笔刷…」。\n\n%s"
                                 % (ex, ""))
            return
        if not brushes:
            messagebox.showwarning("没有可用笔刷",
                                   "没有从该文件中解析出位图笔刷（可能是计算类笔刷或版本较新）。\n"
                                   "建议在 Photoshop/Krita 中导出笔刷为 PNG 后，用「导入笔刷…」。")
            return
        # 选择对话框
        win = tk.Toplevel(self)
        win.title("选择笔刷")
        win.configure(bg=PANEL)
        win.geometry("320x420")
        win.transient(self)
        lb = tk.Listbox(win, bg="#0f1626", fg=INK, selectbackground="#12365a", bd=0, highlightthickness=0)
        lb.pack(fill="both", expand=True, padx=12, pady=12)
        for i, (w, h, _img) in enumerate(brushes):
            lb.insert("end", "笔刷 %d    %d×%d" % (i + 1, w, h))
        lb.selection_set(0)

        def use():
            sel = lb.curselection()
            if not sel:
                return
            img = brushes[sel[0]][2]
            added = self.save_custom_brush(img, "%s_%d" % (os.path.splitext(os.path.basename(path))[0], sel[0] + 1))
            self.set_brush("custom", img, added)
            self.toast("已导入笔刷并加入列表：" + added)
            win.destroy()

        tk.Button(win, text="使用这个笔刷", command=use, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=6).pack(fill="x", padx=12, pady=(0, 12))

    def clear_brush(self):
        self.set_brush("round")
        self.toast("已恢复圆形笔刷")

    def _tip(self):
        key = (int(self.brush), self.color, round(self.opacity, 3))
        if self._tip_cache and self._tip_cache[0] == key:
            return self._tip_cache[1]
        size = max(2, int(self.brush))
        mask = self.brush_img.resize((size, size), Image.LANCZOS)
        rgb = self.hex_rgb(self.color)
        tip = Image.new("RGBA", (size, size), rgb + (0,))
        tip.putalpha(mask.point(lambda v: int(v * self.opacity)))
        self._tip_cache = (key, tip)
        return tip

    def _brush_tile(self):
        """生成笔尖形状（白色不透明，后面再上色）。"""
        size = max(2, int(self.brush))
        tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        if self.brush_img is None:
            if self.brush_kind == "pixel":
                td.rectangle([0, 0, size - 1, size - 1], fill=(255, 255, 255, 255))
            else:
                td.ellipse([0, 0, size - 1, size - 1], fill=(255, 255, 255, 255))
        else:
            mask = self.brush_img.resize((size, size), Image.LANCZOS)
            tile.putalpha(mask)
        return tile

    def paint_at(self, x, y):
        layer = self.active_layer()
        if layer is None:
            return
        self.materialize(layer)
        self._ensure_writable(layer)

        if self.tool == "color_erase":
            self.color_erase_at(layer, x, y)
            return

        size = max(2, int(self.brush))
        tile = self._brush_tile()

        if self.tool != "eraser":
            rgb = self.hex_rgb(self.color)
            alpha = 255 if self.brush_kind == "binary" else int(255 * self.opacity)
            solid = Image.new("RGBA", tile.size, rgb + (0,))
            solid.putalpha(tile.getchannel("A").point(lambda v: int(v * alpha / 255)))
            tile = solid

        # 文档坐标下的笔刷范围
        sx0 = int(round(x - size / 2)); sy0 = int(round(y - size / 2))
        lx0, ly0, lx1, ly1 = layer.box()
        if sx0 < lx0 or sy0 < ly0 or sx0 + size > lx1 or sy0 + size > ly1:
            self._grow_layer(layer, (min(sx0, lx0), min(sy0, ly0),
                                     max(sx0 + size, lx1), max(sy0 + size, ly1)))
            lx0, ly0, lx1, ly1 = layer.box()

        tx = sx0 - lx0; ty = sy0 - ly0
        W, H = layer.img.size
        bx0 = max(0, tx); by0 = max(0, ty)
        bx1 = min(W, tx + size); by1 = min(H, ty + size)
        if bx1 <= bx0 or by1 <= by0:
            return
        piece = tile.crop((bx0 - tx, by0 - ty, bx1 - tx, by1 - ty))

        allowed = self._allowed_crop(layer, (bx0, by0, bx1, by1))
        if allowed is not None:
            piece.putalpha(ImageChops.multiply(piece.getchannel("A"), allowed))

        if self.tool == "eraser":
            region = layer.img.crop((bx0, by0, bx1, by1))
            region.putalpha(ImageChops.subtract(region.getchannel("A"), piece.getchannel("A")))
            layer.img.paste(region, (bx0, by0))
        else:
            layer.img.alpha_composite(piece, (bx0, by0))
        layer.version = getattr(layer, "version", 0) + 1
        self.touch()

    def _on_cerase_invert(self):
        self.color_erase_invert = bool(self.cerase_invert.get())
        if self.color_erase_invert:
            self.toast("颜色橡皮：保护当前颜色，擦除其他颜色")
        else:
            self.toast("颜色橡皮：只擦除当前颜色")

    def color_erase_at(self, layer, x, y):
        """只擦除笔刷范围内符合颜色条件的像素，且受蒙版限制（支持稀疏图层）。"""
        r = max(1, int(getattr(self, "cerase_size", self.brush))) / 2.0
        lx, ly = layer.offset
        tx = x - lx; ty = y - ly
        W, H = layer.img.size
        x0 = max(0, int(tx - r)); y0 = max(0, int(ty - r))
        x1 = min(W, int(tx + r) + 1); y1 = min(H, int(ty + r) + 1)
        if x1 <= x0 or y1 <= y0:
            return
        region = layer.img.crop((x0, y0, x1, y1))
        arr = np.asarray(region).astype(np.int32)
        tgt = np.array(self.hex_rgb(self.color), dtype=np.int32)
        d = np.sqrt(((arr[:, :, :3] - tgt) ** 2).sum(axis=2))
        near = d <= max(1, self.color_tol)
        if getattr(self, "color_erase_invert", False):
            mask = (~near) & (arr[:, :, 3] > 0)
        else:
            mask = near & (arr[:, :, 3] > 0)
        if not mask.any():
            return
        yy, xx = np.ogrid[y0:y1, x0:x1]
        circle = ((xx - tx) ** 2 + (yy - ty) ** 2) <= r * r
        mask &= circle
        allowed = self._allowed_crop(layer, (x0, y0, x1, y1))
        if allowed is not None:
            mask &= np.asarray(allowed) > 127
        if not mask.any():
            return
        arr[mask, 3] = 0
        layer.img.paste(Image.fromarray(arr.astype(np.uint8), "RGBA"), (x0, y0))
        layer.version = getattr(layer, "version", 0) + 1
        self.touch()

    def stroke(self, a, b):
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        step = max(1.0, self.brush * 0.25)
        n = max(1, int(dist / step))
        for i in range(1, n + 1):
            t = i / n
            self.paint_at(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    def _flood(self, match, x, y):
        h, w = match.shape
        out = np.zeros_like(match)
        stack = [(x, y)]
        while stack:
            sx, sy = stack.pop()
            if not (0 <= sx < w and 0 <= sy < h) or out[sy, sx] or not match[sy, sx]:
                continue
            x1 = sx
            while x1 > 0 and match[sy, x1 - 1] and not out[sy, x1 - 1]:
                x1 -= 1
            x2 = sx
            while x2 < w - 1 and match[sy, x2 + 1] and not out[sy, x2 + 1]:
                x2 += 1
            out[sy, x1:x2 + 1] = True
            for ny in (sy - 1, sy + 1):
                if not (0 <= ny < h):
                    continue
                seg = match[ny, x1:x2 + 1] & (~out[ny, x1:x2 + 1])
                idx = np.nonzero(seg)[0]
                if idx.size:
                    starts = idx[np.r_[True, np.diff(idx) > 1]]
                    for st in starts:
                        stack.append((x1 + int(st), ny))
        return out

    def bucket_fill(self, x, y):
        """油漆桶：默认只按当前图层的像素判断边界，不受其他图层遮挡影响。"""
        L = self.active_layer()
        if L is None:
            return
        self.stroke_region = None
        self.materialize(L)
        W, H = self.doc_w, self.doc_h
        xi, yi = int(x), int(y)
        if not (0 <= xi < W and 0 <= yi < H):
            return
        flag = getattr(self, "bucket_layer_only", True)
        try:
            flag = bool(flag.get())        # Tk 变量
        except AttributeError:
            flag = bool(flag)
        if flag:
            self.bucket_fill_layer(L, xi, yi)
        else:
            self.bucket_fill_composite(L, xi, yi)

    def _flood_fill_into(self, L, region, local_origin=None):
        """把 region（True 的位置）按当前颜色/不透明度写进图层。"""
        arr = np.asarray(L.img).copy()
        col = self.hex_rgb(self.color)
        arr[..., 0][region] = col[0]
        arr[..., 1][region] = col[1]
        arr[..., 2][region] = col[2]
        arr[..., 3][region] = int(255 * self.opacity)
        L.img = Image.fromarray(arr, "RGBA")
        L.version = getattr(L, "version", 0) + 1
        self.touch()
        self.redraw()
        self.refresh_layers()

    def bucket_fill_layer(self, L, xi, yi):
        """按当前图层自身像素填充（图层坐标），别的图层画了什么都不影响边界。"""
        lx, ly = int(L.offset[0]), int(L.offset[1])
        w, h = L.img.size
        xa, ya = xi - lx, yi - ly
        if not (0 <= xa < w and 0 <= ya < h):
            self.toast("点击处在当前图层范围外：油漆桶按当前图层填充，请点在图层内容上")
            return False

        self.push_undo()
        self._ensure_writable(L)
        arr = np.asarray(L.img)
        alpha = arr[:, :, 3].astype(np.int32)
        tol = max(0, int(getattr(self, "bucket_tol", 32)))
        seed_alpha = int(alpha[ya, xa])
        if seed_alpha <= 8:
            # 点在透明处：填满与该点连通的透明区域
            match = alpha <= 8
        else:
            rgb = arr[:, :, :3].astype(np.int32)
            seed = rgb[ya, xa]
            match = (np.abs(rgb - seed).max(axis=2) <= tol) & (alpha > 8)

        if getattr(L, "mask", None) is not None:
            try:
                sub = np.asarray(L.mask) > 127
                if sub.shape == match.shape:
                    match = match & sub
                    if not match[ya, xa]:
                        ys, xs = np.nonzero(match)
                        if not xs.size:
                            return False
                        k = int(np.argmin((xs - xa) ** 2 + (ys - ya) ** 2))
                        xa, ya = int(xs[k]), int(ys[k])
            except Exception:
                pass

        region = self._flood(match, xa, ya)
        if not region.any():
            return False
        self._flood_fill_into(L, region)
        return True

    def bucket_fill_composite(self, L, xi, yi):
        """旧行为：按整幅合成图像判断边界（其他图层的内容会挡住填充）。"""
        self.push_undo()
        self._ensure_writable(L)
        W, H = self.doc_w, self.doc_h
        comp = np.asarray(self.flatten().convert("RGB")).astype(np.int32)
        seed = comp[yi, xi]
        match = (np.abs(comp - seed).max(axis=2) <= max(0, self.bucket_tol))

        if getattr(L, "mask", None) is not None:
            allowed = np.zeros((H, W), dtype=bool)
            mx, my = L.offset
            mw, mh = L.mask.size
            sub = np.asarray(L.mask) > 127
            gx0, gy0 = max(0, mx), max(0, my)
            gx1, gy1 = min(W, mx + mw), min(H, my + mh)
            if gx1 > gx0 and gy1 > gy0:
                allowed[gy0:gy1, gx0:gx1] = sub[gy0 - my:gy1 - my, gx0 - mx:gx1 - mx]
            if not allowed[yi, xi]:
                ys, xs = np.nonzero(allowed)
                if not xs.size:
                    return
                k = int(np.argmin((xs - xi) ** 2 + (ys - yi) ** 2))
                xi, yi = int(xs[k]), int(ys[k])
            match &= allowed

        region = self._flood(match, xi, yi)
        if not region.any():
            return
        ys, xs = np.nonzero(region)
        bx0, by0 = int(xs.min()), int(ys.min())
        bx1, by1 = int(xs.max()) + 1, int(ys.max()) + 1
        self._grow_layer(L, (bx0, by0, bx1, by1))
        lx, ly = L.offset
        sub = region[by0:by1, bx0:bx1]
        arr = np.asarray(L.img).copy()
        t = arr[by0 - ly:by1 - ly, bx0 - lx:bx1 - lx]
        rgb = self.hex_rgb(self.color)
        t[sub, 0] = rgb[0]; t[sub, 1] = rgb[1]; t[sub, 2] = rgb[2]
        t[sub, 3] = int(255 * self.opacity)
        arr[by0 - ly:by1 - ly, bx0 - lx:bx1 - lx] = t
        L.img = Image.fromarray(arr, "RGBA")
        L.version = getattr(L, "version", 0) + 1
        self.touch()
        self.redraw()
        self.refresh_layers()

    def _grow_layer(self, layer, doc_box):
        """把图层内容范围扩展到覆盖 doc_box（画到图层边界外时用）。"""
        lx0, ly0, lx1, ly1 = layer.box()
        nx0 = min(lx0, int(math.floor(doc_box[0])))
        ny0 = min(ly0, int(math.floor(doc_box[1])))
        nx1 = max(lx1, int(math.ceil(doc_box[2])))
        ny1 = max(ly1, int(math.ceil(doc_box[3])))
        if (nx0, ny0, nx1, ny1) == (lx0, ly0, lx1, ly1):
            return
        new = Image.new("RGBA", (nx1 - nx0, ny1 - ny0), (0, 0, 0, 0))
        new.paste(layer.img, (lx0 - nx0, ly0 - ny0))
        if getattr(layer, "mask", None) is not None:
            nm = Image.new("L", (nx1 - nx0, ny1 - ny0), 0)
            nm.paste(layer.mask, (lx0 - nx0, ly0 - ny0))
            layer.mask = nm
        layer.img = new
        layer.offset = (nx0, ny0)

    def _doc_to_tile(self, layer, x, y):
        return x - layer.offset[0], y - layer.offset[1]

    def _allowed_crop(self, layer, box):
        """box 是“瓦片坐标”；返回该区域的允许绘制蒙版（L），无蒙版返回 None。"""
        x0, y0, x1, y1 = box
        if getattr(self, "stroke_region", None) is not None:
            ox, oy = layer.offset
            dx0, dy0 = x0 + ox, y0 + oy
            dx1, dy1 = x1 + ox, y1 + oy
            H, W = self.stroke_region.shape[:2]
            dx0 = max(0, min(W, dx0)); dx1 = max(0, min(W, dx1))
            dy0 = max(0, min(H, dy0)); dy1 = max(0, min(H, dy1))
            sr = self.stroke_region[dy0:dy1, dx0:dx1]
            if sr.size == 0:
                return None
            out = Image.new("L", (max(1, x1 - x0), max(1, y1 - y0)), 0)
            out.paste(Image.fromarray((sr.astype(np.uint8) * 255), "L"),
                      (dx0 - (x0 + ox), dy0 - (y0 + oy)))
            return out
        if getattr(layer, "mask", None) is not None:
            return layer.mask.crop((x0, y0, x1, y1))
        return None

    def opaque_mask(self, arr):
        """不透明像素判定；开启“视作透明色”后，接近该颜色的像素也当作透明。"""
        a = arr[:, :, 3] > 8
        if getattr(self, "use_fake_alpha", False):
            rgb = arr[:, :, :3].astype(np.int32)
            tgt = np.array(getattr(self, "fake_alpha_color", (255, 255, 255)), dtype=np.int32)
            d = np.sqrt(((rgb - tgt) ** 2).sum(axis=2))
            a = a & (d > max(1, getattr(self, "fake_alpha_tol", 24)))
        return a

    def pick_color_at(self, x, y):
        """吸管：从合成图取色（所见即所得），并加入自定义调色板。"""
        try:
            img = self.flatten()
            if 0 <= x < img.width and 0 <= y < img.height:
                px = img.getpixel((x, y))
                hexv = "#%02x%02x%02x" % px[:3]
                self.set_color(hexv)
                self.add_palette_color(hexv)
        except Exception:
            pass

    def guess_line_color(self, layer):
        """猜线条颜色：取最暗 3% 像素的平均色。"""
        try:
            arr = np.asarray(layer.img).astype(np.int32)
            rgb = arr[:, :, :3]
            lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
            thr = max(1.0, float(np.percentile(lum, 3)))
            m = lum <= thr
            if not m.any():
                return None
            c = rgb[m].mean(axis=0)
            return tuple(int(v) for v in c)
        except Exception:
            return None

    def make_mask_from_layer(self, src_idx, dst_idx, grow=1, line_color=None, line_tol=32):
        src = self.layers[src_idx]
        dst = self.layers[dst_idx]
        sa = np.asarray(src.img)
        if line_color is not None:
            rgb = sa[:, :, :3].astype(np.int32)
            d = np.sqrt(((rgb - np.array(line_color, dtype=np.int32)) ** 2).sum(axis=2))
            blocked = (d <= max(1, int(line_tol))).astype(np.uint8) * 255
        else:
            blocked = self.opaque_mask(sa).astype(np.uint8) * 255
        if grow > 0:
            img = Image.fromarray(blocked)
            img = img.filter(ImageFilter.MaxFilter(grow * 2 + 1))
            blocked = np.asarray(img)
        allowed = (255 - blocked).astype(np.uint8)
        ratio_blocked = float((blocked > 0).mean())
        if ratio_blocked < 0.0005:
            messagebox.showwarning("蒙版无效",
                                   "作为“限制线条”的图层几乎是空的（没有可用线条）。\n"
                                   "请选择提取出来的线条图层，例如“国界”或“河流”。")
            return
        if ratio_blocked > 0.995:
            messagebox.showwarning("蒙版无效",
                                   "作为“限制线条”的图层几乎全是不透明内容（例如整张底图）。\n\n"
                                   "可以在对话框里勾选「按线条颜色识别」，用吸管取线条颜色；\n"
                                   "或者先开启左侧「把某颜色视作透明」。")
            return
        mask_doc = Image.fromarray(allowed, "L")
        dx, dy = dst.offset
        dw, dh = dst.img.size
        mask_L = Image.new("L", (dw, dh), 255)
        left = max(0, -dx); top = max(0, -dy)
        right = min(mask_doc.width, dw - dx); bottom = min(mask_doc.height, dh - dy)
        if right > left and bottom > top:
            mask_L.paste(mask_doc.crop((left, top, right, bottom)),
                         (left + dx, top + dy))
        self.push_undo()
        dst.mask = mask_L

        # 生成可视化的蒙版图层（红色 = 被禁止的区域）
        vis = np.zeros((allowed.shape[0], allowed.shape[1], 4), dtype=np.uint8)
        vis[blocked > 0] = (255, 60, 90, 90)
        ml = Layer("蒙版 · " + dst.name, Image.fromarray(vis, "RGBA"))
        self.layers.insert(dst_idx + 1, ml)
        self.active = dst_idx          # 自动选中被蒙版的图层，马上就能体验限制效果
        self.refresh_layers()
        self.redraw()
        self.toast("已为「%s」创建蒙版：禁止 %d 像素（%.1f%%），现在在该层上画会被限制在线条内"
                   % (dst.name, int((blocked > 0).sum()), ratio_blocked * 100))

    def clear_mask(self):
        L = self.active_layer()
        if L is None:
            return
        if L.mask is None:
            self.toast("当前图层没有蒙版")
            return
        self.push_undo()
        L.mask = None
        for i in range(len(self.layers) - 1, -1, -1):
            if self.layers[i].name == "蒙版 · " + L.name:
                self.layers.pop(i)
                break
        self.refresh_layers()
        self.redraw()
        self.toast("已移除蒙版")

    def mask_dialog(self):
        if len(self.layers) < 2:
            self.toast("至少需要两个图层（一个提供线条，一个被限制）")
            return
        win = tk.Toplevel(self)
        win.title("创建蒙版")
        win.configure(bg=PANEL)
        win.geometry("440x470")
        win.transient(self)

        tk.Label(win, text="用哪一层作为“限制线条”", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=16, pady=(14, 2))
        src_var = tk.StringVar(value="#%d %s" % (self.active + 1, self.active_layer().name))
        tk.OptionMenu(win, src_var, *["#%d %s" % (i + 1, L.name) for i, L in enumerate(self.layers)]).pack(fill="x", padx=16)

        tk.Label(win, text="给哪一层加蒙版", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=16, pady=(10, 2))
        dst_default = 0
        dst_var = tk.StringVar(value="#%d %s" % (dst_default + 1, self.layers[dst_default].name))
        tk.OptionMenu(win, dst_var, *["#%d %s" % (i + 1, L.name) for i, L in enumerate(self.layers)]).pack(fill="x", padx=16)

        grow = tk.IntVar(value=1)
        tk.Checkbutton(win, text="线条向外扩 1 像素（更严格，笔刷绝对不碰线）", variable=grow,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=16, pady=(10, 0))

        # ---- 按颜色识别线条（适合不透明底图） ----
        use_color = tk.BooleanVar(value=False)
        tk.Checkbutton(win, text="按线条颜色识别（不透明底图也能用）", variable=use_color,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL,
                       anchor="w").pack(fill="x", padx=16, pady=(6, 0))

        lc = {"c": [0, 0, 0]}
        try:
            g = self.guess_line_color(self.active_layer())
            if g:
                lc["c"] = list(g)
        except Exception:
            pass

        cf = tk.Frame(win, bg=PANEL); cf.pack(fill="x", padx=16, pady=2)
        tk.Label(cf, text="线条色", bg=PANEL, fg=INK, width=6, anchor="w").pack(side="left")
        lc_sw = tk.Label(cf, bg="#%02x%02x%02x" % tuple(lc["c"]), width=4, relief="solid", bd=1)
        lc_sw.pack(side="left", padx=4)

        def lc_choose():
            from tkinter import colorchooser, ttk, filedialog
            c = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(lc["c"]))[1]
            if c:
                lc["c"] = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
                lc_sw.configure(bg=c)
                use_color.set(True)

        def lc_pick():
            win.withdraw()
            self.toast("点击图像上作为“限制线条”的颜色")
            def cb(c):
                lc["c"] = list(c)
                lc_sw.configure(bg="#%02x%02x%02x" % tuple(c))
                use_color.set(True)
                win.deiconify()
            self._pick_cb = cb

        tk.Button(cf, text="选择…", command=lc_choose, bg="#1a2338", fg=INK, relief="flat").pack(side="left", padx=2)
        tk.Button(cf, text="吸取", command=lc_pick, bg="#0d3b52", fg="#d8fbff",
                  relief="flat").pack(side="left", padx=2)

        tf2 = tk.Frame(win, bg=PANEL); tf2.pack(fill="x", padx=16, pady=2)
        tk.Label(tf2, text="颜色容差", bg=PANEL, fg=INK, width=6, anchor="w").pack(side="left")
        lc_tol = tk.IntVar(value=40)
        tk.Scale(tf2, from_=0, to=160, orient="horizontal", variable=lc_tol, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

        def apply():
            try:
                si = int(src_var.get().split()[0][1:]) - 1
                di = int(dst_var.get().split()[0][1:]) - 1
            except Exception:
                messagebox.showerror("选择无效", "请选择有效的图层")
                return
            if si == di:
                messagebox.showwarning("无效", "限制线条层和被限制层不能是同一层")
                return
            self.make_mask_from_layer(si, di, 1 if grow.get() else 0,
                                      line_color=tuple(lc["c"]) if use_color.get() else None,
                                      line_tol=lc_tol.get())
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK, relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="创建蒙版", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _apply_layer_mask(self, layer, box):
        if layer is None or layer.mask is None:
            return
        if getattr(self, "stroke_region", None) is not None:
            box = (0, 0, layer.img.width, layer.img.height)
        W, H = layer.img.size
        x0 = max(0, int(box[0])); y0 = max(0, int(box[1]))
        x1 = min(W, int(box[2])); y1 = min(H, int(box[3]))
        if x1 <= x0 or y1 <= y0:
            return
        region = layer.img.crop((x0, y0, x1, y1))
        alpha = region.getchannel("A")
        if getattr(self, "stroke_region", None) is not None:
            sr = self.stroke_region[y0:y1, x0:x1]
            mk = Image.fromarray((sr.astype(np.uint8) * 255), "L")
        else:
            mk = layer.mask.crop((x0, y0, x1, y1))
        region.putalpha(ImageChops.multiply(alpha, mk))
        layer.img.paste(region, (x0, y0))
