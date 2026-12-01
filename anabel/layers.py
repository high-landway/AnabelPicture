"""AnabelPicture — layers 相关功能"""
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

class LayersMixin:
    def refresh_layers(self):
        self.touch()
        self.layer_list.delete(0, "end")
        for i, L in enumerate(self.layers):
            mark = "◉" if L.visible else "○"
            gname = ("[" + L.group + "] ") if getattr(L, "group", None) else ""
            self.layer_list.insert("end", f"{mark} {gname}{L.name}")
        if 0 <= self.active < self.layers.count if False else self.layers:
            pass
        if self.layers:
            keep = [i for i in getattr(self, "_multi_sel", []) if 0 <= i < len(self.layers)]
            self.active = max(0, min(self.active, len(self.layers) - 1))
            self.layer_list.selection_clear(0, "end")
            if len(keep) > 1:
                for i in keep:
                    self.layer_list.selection_set(i)
            else:
                self.layer_list.selection_set(self.active)
            self.layer_op.set(int(self.layers[self.active].opacity * 100))

    def move_layers_to(self, src, target):
        """把第 src 层移动（插入）到 target 位置；若多选则整组移动。"""
        if not self.layers:
            return
        if not (0 <= src < len(self.layers)):
            return
        target = max(0, min(int(target), len(self.layers) - 1))
        if target == src:
            return
        sel = [i for i in self.selected_layers() if 0 <= i < len(self.layers)]
        moving = sorted(sel) if (len(sel) > 1 and src in sel) else [src]
        self.push_undo()
        items = [self.layers[i] for i in moving]
        print("") if False else None
        before_target = sum(1 for i in moving if i < target)
        rest = [L for i, L in enumerate(self.layers) if i not in moving]
        pos = max(0, min(len(rest), target - before_target))
        self.layers = rest[:pos] + items + rest[pos:]
        self.active = pos
        self._multi_sel = list(range(pos, pos + len(items)))
        self.refresh_layers()
        self.layer_list.selection_clear(0, "end")
        for i in self._multi_sel:
            self.layer_list.selection_set(i)
        self.redraw()
        self.toast("已移动到第 %d 层" % (pos + 1))

    def _lb_press(self, event):
        idx = self.layer_list.nearest(event.y)
        self._lb_anchor = idx
        self._lb_add = bool(event.state & 0x0004)      # Ctrl = 追加选择
        # Alt + 拖动 = 移动图层顺序（不改变多选）
        if event.state & 0x20000:
            self._lb_drag_src = idx
            self._lb_drag_target = idx
            try:
                self.layer_list.configure(cursor="fleur")
            except Exception:
                pass
            return
        self._lb_update(event)

    def _lb_motion(self, event):
        if getattr(self, "_lb_drag_src", None) is not None:
            idx = self.layer_list.nearest(event.y)
            self._lb_drag_target = idx
            try:
                self.status.configure(text="移动到第 %d 层" % (idx + 1))
            except Exception:
                pass
            return
        if getattr(self, "_lb_anchor", None) is None:
            return
        self._lb_update(event)

    def _lb_release(self, event):
        src = getattr(self, "_lb_drag_src", None)
        if src is not None:
            target = getattr(self, "_lb_drag_target", src)
            self._lb_drag_src = None
            self._lb_drag_target = None
            try:
                self.layer_list.configure(cursor="")
                self.status.configure(text="")
            except Exception:
                pass
            self.move_layers_to(src, target)
        self._lb_anchor = None
        self._lb_add = False

    def _lb_update(self, event):
        anchor = getattr(self, "_lb_anchor", None)
        if anchor is None or not self.layers:
            return
        cur = max(0, min(self.layer_list.nearest(event.y), len(self.layers) - 1))
        lo, hi = (anchor, cur) if anchor <= cur else (cur, anchor)
        if not getattr(self, "_lb_add", False):
            self.layer_list.selection_clear(0, "end")
        for i in range(lo, hi + 1):
            self.layer_list.selection_set(i)
        self._multi_sel = list(self.layer_list.curselection())
        if self._multi_sel:
            self.active = self._multi_sel[0]
            self.layer_op.set(int(self.layers[self.active].opacity * 100))

    def on_layer_select(self, e):
        sel = self.layer_list.curselection()
        self._multi_sel = list(sel)
        if sel:
            self.active = sel[0]
            self.layer_op.set(int(self.layers[self.active].opacity * 100))

    def toggle_layer_visible(self, e):
        sel = self.layer_list.curselection()
        if sel:
            L = self.layers[sel[0]]
            self.push_undo()
            L.visible = not L.visible
            self.refresh_layers(); self.redraw()

    def on_layer_opacity(self, v):
        if self.layers and 0 <= self.active < len(self.layers):
            self.push_undo()
            self.layers[self.active].opacity = float(v) / 100
            self.redraw()

    def layer_new(self):
        if not self.doc_w:
            return
        self.push_undo()
        self.layers.insert(self.active + 1, Layer("图层 %d" % (len(self.layers) + 1),
                                                  Image.new("RGBA", (self.doc_w, self.doc_h), (0, 0, 0, 0))))
        self.active += 1
        self.refresh_layers(); self.redraw()

    def layer_dup(self):
        L = self.active_layer()
        if L is None:
            self.toast("没有可复制的图层")
            return
        self.push_undo()
        copy = Layer(L.name + " 副本", L.img.copy(), L.offset)
        copy.visible = L.visible
        copy.opacity = L.opacity
        copy.group = L.group
        if getattr(L, "mask", None) is not None:
            copy.mask = L.mask.copy()
        self.layers.insert(self.active + 1, copy)
        self.active += 1
        self.refresh_layers()
        self.redraw()
        self.toast("已复制图层：" + L.name)

    def layer_del(self):
        if not self.layers:
            return
        name = self.layers[self.active].name
        if not messagebox.askyesno("删除图层", f"删除图层「{name}」？"):
            return
        self.push_undo()
        self.layers.pop(self.active)
        self.active = max(0, min(self.active, len(self.layers) - 1))
        self.refresh_layers(); self.redraw()

    def layer_move(self, delta):
        i = self.active
        j = i + delta
        if 0 <= j < len(self.layers):
            self.push_undo()
            self.layers[i], self.layers[j] = self.layers[j], self.layers[i]
            self.active = j
            self.refresh_layers(); self.redraw()

    def on_layer_right_click(self, event):
        idx = self.layer_list.nearest(event.y)
        if not (0 <= idx < len(self.layers)):
            return
        self.active = idx
        self.layer_list.selection_clear(0, "end")
        self.layer_list.selection_set(idx)
        self.layer_op.set(int(self.layers[idx].opacity * 100))
        L = self.layers[idx]
        m = tk.Menu(self, tearoff=0)
        m.add_command(label=("隐藏该图层" if L.visible else "显示该图层"),
                      command=lambda: self.set_layer_visible(idx, not L.visible))
        m.add_command(label="只显示该图层", command=lambda: self.solo_layer(idx))
        m.add_command(label="显示全部图层", command=self.show_all_layers)
        m.add_separator()
        m.add_command(label="重命名…", command=lambda: self.rename_layer(idx))
        m.add_command(label="图层大小…", command=lambda: (setattr(self, "active", idx),
                                                          self.layer_size_dialog()))
        m.add_command(label="复制图层", command=self.layer_dup)
        m.add_command(label="删除图层", command=self.layer_del)
        m.add_separator()
        m.add_command(label="上移", command=lambda: self.layer_move(-1))
        m.add_command(label="下移", command=lambda: self.layer_move(1))
        m.add_command(label="向下合并", command=self.merge_down)
        m.add_command(label="高级合并…", command=self.merge_dialog)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def set_layer_visible(self, idx, visible):
        if not (0 <= idx < len(self.layers)):
            return
        self.push_undo()
        self.layers[idx].visible = visible
        self.refresh_layers()
        self.redraw()

    def solo_layer(self, idx):
        if not (0 <= idx < len(self.layers)):
            return
        self.push_undo()
        for i, L in enumerate(self.layers):
            L.visible = (i == idx)
        self.refresh_layers()
        self.redraw()

    def show_all_layers(self):
        self.push_undo()
        for L in self.layers:
            L.visible = True
        self.refresh_layers()
        self.redraw()

    def begin_layer_marquee(self):
        """进入“框选图层”模式：在画布上拖框，选中框内的所有图层。"""
        if not self.layers:
            self.toast("还没有图层")
            return
        self.rect_purpose = "layers"
        self.set_tool("rect")
        self.pending_action = None
        self.hide_confirm()
        try:
            self.marquee_btn.configure(text="框选中…拖框选择图层", bg="#155e75")
        except Exception:
            pass
        self.toast("在画布上拖出一个框，框内/相交的图层会被选中")

    def end_layer_marquee(self):
        self.rect_purpose = "sel"
        try:
            self.marquee_btn.configure(text="框选图层（在画布上拖框）", bg="#0d3b52")
        except Exception:
            pass

    def select_layers_in_rect(self, rect):
        x0, y0, x1, y1 = rect
        picked = []
        for i, L in enumerate(self.layers):
            bx0, by0, bx1, by1 = L.box()
            if bx1 <= x0 or by1 <= y0 or bx0 >= x1 or by0 >= y1:
                continue
            picked.append(i)
        self._multi_sel = picked
        self.layer_list.selection_clear(0, "end")
        for i in picked:
            self.layer_list.selection_set(i)
        if picked:
            self.active = picked[0]
            self.layer_list.see(picked[0])
            self.layer_op.set(int(self.layers[self.active].opacity * 100))
        self.end_layer_marquee()
        self.sel = None
        self.redraw()
        if picked:
            self.toast("框选到 %d 个图层，可用「选中显示 / 选中隐藏」批量处理" % len(picked))
        else:
            self.toast("框内没有图层")

    def hide_all_layers(self):
        if not self.layers:
            return
        self.push_undo()
        for L in self.layers:
            L.visible = False
        self.refresh_layers()
        self.redraw()
        self.toast("已隐藏全部 %d 个图层" % len(self.layers))

    def selected_layers(self):
        """当前列表里选中的图层下标（支持 Ctrl / Shift 多选）。"""
        try:
            return list(self.layer_list.curselection())
        except Exception:
            return []

    def set_selected_visible(self, vis):
        idxs = self.selected_layers()
        if not idxs:
            self.toast("请先在图层列表里选中图层（可 Ctrl/Shift 多选）")
            return
        self.push_undo()
        n = 0
        for i in idxs:
            if 0 <= i < len(self.layers):
                self.layers[i].visible = bool(vis)
                n += 1
        self.refresh_layers()
        self.redraw()
        self.toast(("已显示 %d 个图层" if vis else "已隐藏 %d 个图层") % n)

    def rename_layer(self, idx):
        if not (0 <= idx < len(self.layers)):
            return
        cur = self.layers[idx].name
        new = simpledialog.askstring("重命名图层", "新名称：", initialvalue=cur, parent=self)
        if new:
            self.push_undo()
            self.layers[idx].name = new
            self.refresh_layers()

    def merge_down(self):
        i = self.active
        if i <= 0:
            self.toast("下面没有图层可合并")
            return
        self.do_merge(upper=i, lower=i - 1, mode="blend", color=(255, 255, 255), tol=30, keep_original=False)

    def merge_dialog(self):
        if len(self.layers) < 2:
            self.toast("至少需要两个图层")
            return
        win = tk.Toplevel(self)
        win.title("高级合并")
        win.configure(bg=PANEL)
        win.geometry("460x640")
        win.minsize(460, 560)
        win.transient(self)

        # 底部按钮先放，保证永远可见
        btnbar = tk.Frame(win, bg=PANEL)
        btnbar.pack(side="bottom", fill="x", padx=14, pady=12)

        # 目标：当前图层 + 另一层
        cur = self.active
        others = [i for i in range(len(self.layers)) if i != cur]
        tk.Label(win, text="保留哪一层作为下层基准", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        labels = ["#%d %s" % (i + 1, self.layers[i].name) for i in others]
        other_var = tk.StringVar(value=labels[0])
        om = tk.OptionMenu(win, other_var, *labels)
        om.configure(bg="#1a2338", fg=INK, highlightthickness=0, relief="flat")
        om.pack(fill="x", padx=14)

        tk.Label(win, text="重叠像素处理方式", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        mode = tk.StringVar(value="upper")
        opts = [
            ("blend", "正常叠加（上层覆盖下层）"),
            ("upper", "只保留上层颜色"),
            ("lower", "只保留下层颜色"),
            ("darker", "保留较深的一方"),
            ("lighter", "保留较浅的一方"),
            ("near", "保留更接近指定颜色的一方"),
            ("only", "只保留指定颜色，其余透明"),
        ]
        for val, text in opts:
            tk.Radiobutton(win, text=text, variable=mode, value=val, bg=PANEL, fg=INK,
                           selectcolor="#1a2338", activebackground=PANEL, anchor="w").pack(fill="x", padx=18)

        row = tk.Frame(win, bg=PANEL); row.pack(fill="x", padx=14, pady=(8, 2))
        tk.Label(row, text="指定颜色", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        target = {"c": (255, 255, 255)}
        sw = tk.Label(row, bg="#ffffff", width=6, relief="solid", bd=1)
        sw.pack(side="left", padx=6)
        def choose():
            from tkinter import colorchooser, ttk, filedialog
            c = colorchooser.askcolor(color="#%02x%02x%02x" % target["c"])[1]
            if c:
                target["c"] = tuple(int(c[i:i+2], 16) for i in (1, 3, 5))
                sw.configure(bg=c)
        tk.Button(row, text="选择…", command=choose, bg="#1a2338", fg=INK, relief="flat").pack(side="left")

        row2 = tk.Frame(win, bg=PANEL); row2.pack(fill="x", padx=14, pady=4)
        tk.Label(row2, text="容差", bg=PANEL, fg=INK, width=8, anchor="w").pack(side="left")
        tol = tk.IntVar(value=30)
        tk.Scale(row2, from_=0, to=150, orient="horizontal", variable=tol, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

        keep = tk.BooleanVar(value=False)
        tk.Checkbutton(win, text="合并后保留原图层", variable=keep, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14, pady=(6, 0))

        def apply():
            try:
                key = other_var.get()
                idx = None
                if key.startswith("#"):
                    idx = int(key[1:].split(" ", 1)[0]) - 1
                if idx is None or not (0 <= idx < len(self.layers)):
                    idx = others[0]
                lower = idx
                upper = cur if lower != cur else others[0]
                ok = self.do_merge(upper=upper, lower=lower, mode=mode.get(),
                                   color=target["c"], tol=tol.get(), keep_original=keep.get())
                if ok is False:
                    return
                win.destroy()
            except Exception as ex:
                import traceback, tkinter.messagebox as mb
                mb.showerror("合并失败", "%s\n\n%s" % (ex, traceback.format_exc()))

        tk.Button(btnbar, text="合并", command=apply, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(btnbar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def do_merge(self, upper, lower, mode="blend", color=(255, 255, 255), tol=30, keep_original=False):
        if upper == lower or not (0 <= upper < len(self.layers)) or not (0 <= lower < len(self.layers)):
            self.toast("合并失败：图层选择无效")
            return False
        if self.layers[upper].img.size != self.layers[lower].img.size:
            self.toast("两张图层尺寸不一致，无法合并")
            return False
        self.push_undo()
        U = np.asarray(self.layers[upper].img).astype(np.float32) / 255.0
        Lw = np.asarray(self.layers[lower].img).astype(np.float32) / 255.0
        ua, la = U[:, :, 3], Lw[:, :, 3]
        out = Lw.copy()

        # 下层透明处直接取上层
        empty_l = la < 0.004
        out[empty_l] = U[empty_l]

        # 重叠区域
        ov = (ua > 0.004) & (la > 0.004)
        if ov.any():
            if mode == "upper":
                out[ov] = U[ov]
            elif mode == "lower":
                pass
            elif mode == "blend":
                al = U[..., 3][ov][:, None]           # (N,1)
                rgb_mix = U[ov][:, :3] * al + Lw[ov][:, :3] * (1.0 - al)
                out[ov] = np.concatenate([rgb_mix, np.ones((rgb_mix.shape[0], 1))], axis=1)
            elif mode in ("darker", "lighter"):
                lu = U[..., :3].mean(axis=2)
                ll = Lw[..., :3].mean(axis=2)
                pick_u = (lu < ll) if mode == "darker" else (lu > ll)
                m = ov & pick_u
                out[m] = U[m]
            elif mode in ("near", "only"):
                tgt = np.array(color, dtype=np.float32) / 255.0
                du = np.sqrt(((U[..., :3] - tgt) ** 2).sum(axis=2))
                dl = np.sqrt(((Lw[..., :3] - tgt) ** 2).sum(axis=2))
                thr = max(1, tol) / 255.0 * 1.732
                if mode == "near":
                    m = ov & (du <= dl)
                    out[m] = U[m]
                else:  # only
                    keep_u = ov & (du <= thr)
                    out[keep_u] = U[keep_u]
                    keep_l = ov & (dl <= thr) & ~keep_u
                    out[keep_l] = Lw[keep_l]
                    rest = ov & ~keep_u & ~keep_l
                    out[rest] = 0.0

        merged = Image.fromarray(np.uint8(np.clip(out * 255, 0, 255)), "RGBA")
        new_layer = Layer(self.layers[lower].name + " + " + self.layers[upper].name, merged)
        insert_at = min(lower, upper)
        if not keep_original:
            for idx in sorted([upper, lower], reverse=True):
                self.layers.pop(idx)
            self.layers.insert(insert_at, new_layer)
            self.active = insert_at
        else:
            self.layers.insert(insert_at + 1, new_layer)
            self.active = insert_at + 1
        self.refresh_layers()
        self.redraw()
        self.toast("合并完成：" + new_layer.name)
        return True

    @staticmethod
    def _components(mask):
        """8 连通的游程式连通块标记，返回 [(area, x0, y0, x1, y1, pixels_slice)]。"""
        h, w = mask.shape
        parent = []

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        runs = []            # (y, x0, x1, label)
        prev = []            # 上一行的 (x0, x1, label)
        for y in range(h):
            row = mask[y]
            if not row.any():
                prev = []
                continue
            d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
            starts = np.nonzero(d == 1)[0]
            ends = np.nonzero(d == -1)[0]
            cur = []
            for x0, x1 in zip(starts, ends):
                lab = len(parent)
                parent.append(lab)
                for (px0, px1, plab) in prev:
                    if x0 <= px1 and px0 <= x1:      # 8 连通：允许对角相接
                        union(lab, plab)
                cur.append((x0, x1, lab))
                runs.append((y, x0, x1, lab))
            prev = cur

        stats = {}
        for (y, x0, x1, lab) in runs:
            r = find(lab)
            st = stats.get(r)
            area = x1 - x0
            if st is None:
                stats[r] = [area, x0, y, x1, y]
            else:
                st[0] += area
                if x0 < st[1]: st[1] = x0
                if y < st[2]: st[2] = y
                if x1 > st[3]: st[3] = x1
                if y > st[4]: st[4] = y
        out = {}
        for (y, x0, x1, lab) in runs:
            r = find(lab)
            out.setdefault(r, []).append((y, x0, x1))
        return [(v[0], v[1], v[2], v[3], v[4], out[k]) for k, v in stats.items()]

    def filter_layer(self, layer, min_area=8, min_len=12):
        """删除面积过小的连通块，以及长度过短的断续线段。返回 (删除块数, 删除像素数)。"""
        arr = np.asarray(layer.img)
        mask = self.opaque_mask(arr)
        if not mask.any():
            return 0, 0
        comps = self._components(mask)
        drop = np.zeros_like(mask)
        n_blocks = 0
        n_pixels = 0
        for (area, x0, y0, x1, y1, pixels) in comps:
            length = max(x1 - x0, y1 - y0)
            if area < min_area or length < min_len:
                n_blocks += 1
                for (y, xs, xe) in pixels:
                    drop[y, xs:xe] = True
                    n_pixels += xe - xs
        if n_pixels:
            out = arr.copy()
            out[drop, 3] = 0
            self._ensure_writable(layer)
            layer.img = Image.fromarray(out, "RGBA")
        return n_blocks, n_pixels

    def filter_dialog(self):
        if not self.layers:
            self.toast("请先打开图片并提取出线条图层")
            return
        win = tk.Toplevel(self)
        win.title("高级筛选")
        win.configure(bg=PANEL)
        win.geometry("480x560")
        win.minsize(480, 520)
        win.transient(self)

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=14, pady=12)

        tk.Label(win, text="删除孤立微小像素点", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14, pady=(12, 0))
        tk.Label(win, text="面积小于下列像素数的连通块会被清除", bg=PANEL, fg=DIM, anchor="w",
                 font=("Microsoft YaHei", 9)).pack(fill="x", padx=14)
        area_v = tk.IntVar(value=12)
        tk.Scale(win, from_=0, to=400, orient="horizontal", variable=area_v, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(fill="x", padx=14)

        tk.Label(win, text="删除断续线条", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(win, text="外接框最长边小于下列像素的碎线会被清除", bg=PANEL, fg=DIM, anchor="w",
                 font=("Microsoft YaHei", 9)).pack(fill="x", padx=14)
        len_v = tk.IntVar(value=16)
        tk.Scale(win, from_=0, to=400, orient="horizontal", variable=len_v, bg=PANEL, fg=INK,
                 highlightthickness=0, troughcolor="#1a2338").pack(fill="x", padx=14)

        scope = tk.StringVar(value="layer")
        rf = tk.Frame(win, bg=PANEL); rf.pack(fill="x", padx=14, pady=(10, 0))
        tk.Radiobutton(rf, text="只处理当前图层", variable=scope, value="layer", bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left")
        tk.Radiobutton(rf, text="处理所有图层", variable=scope, value="all", bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left", padx=8)

        sel_only = tk.BooleanVar(value=False)
        tk.Checkbutton(win, text="只在选区内处理", variable=sel_only, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=14, pady=(6, 0))

        info = tk.Label(win, text="", bg=PANEL, fg=CYAN, anchor="w")
        info.pack(fill="x", padx=14, pady=(8, 0))

        def targets():
            return [self.active_layer()] if scope.get() == "layer" else list(self.layers)

        def preview():
            try:
                blocks = pixels = 0
                for L in targets():
                    if L is None:
                        continue
                    b, px = self._count_filter(L, area_v.get(), len_v.get())
                    blocks += b; pixels += px
                txt = "预计删除 %d 个连通块，共 %d 像素" % (blocks, pixels)
                info.configure(text=txt)
                if blocks == 0:
                    messagebox.showinfo("高级筛选", txt + "\n\n没有符合条件的对象：\n"
                                        "· 当前图层是整张不透明的图，没有可删的孤立像素\n"
                                        "· 或阈值设置得比所有连通块都小")
            except Exception as ex:
                import traceback
                messagebox.showerror("预览失败", "%s\n%s" % (ex, traceback.format_exc()))

        def apply():
            try:
                self.push_undo()
                blocks = pixels = 0
                for L in targets():
                    if L is None:
                        continue
                    b, px = self.filter_layer(L, area_v.get(), len_v.get())
                    blocks += b; pixels += px
                self.refresh_layers(); self.redraw()
                self.toast("筛选完成：删除 %d 个连通块，%d 像素" % (blocks, pixels))
                if blocks == 0:
                    messagebox.showinfo("高级筛选", "没有删除任何内容。\n\n"
                                        "请确认：\n"
                                        "1) 选中的是提取出来的线条图层（有透明背景）\n"
                                        "2) 阈值大于碎点/碎线的实际大小")
                win.destroy()
            except Exception as ex:
                import traceback
                messagebox.showerror("筛选失败", "%s\n%s" % (ex, traceback.format_exc()))

        L0 = self.active_layer()
        if L0 is not None:
            try:
                a0 = np.asarray(L0.img)
                opaque_ratio = float((a0[:, :, 3] > 12).mean())
                if opaque_ratio > 0.95:
                    tk.Label(win, text="提示：当前图层几乎完全不透明，筛选只会影响透明区域",
                             bg=PANEL, fg=MAG, anchor="w", wraplength=440,
                             font=("Microsoft YaHei", 9)).pack(fill="x", padx=14)
            except Exception:
                pass

        tk.Button(bar, text="预览数量", command=preview, bg="#1a2338", fg=INK, relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="应用筛选", command=apply, bg="#0d3b52", fg="#d8fbff", relief="flat",
                  pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))
        preview()

    def _count_filter(self, layer, min_area, min_len):
        arr = np.asarray(layer.img)
        mask = self.opaque_mask(arr)
        if not mask.any():
            return 0, 0
        comps = self._components(mask)
        blocks = pixels = 0
        for (area, x0, y0, x1, y1, _px) in comps:
            length = max(x1 - x0, y1 - y0)
            if area < min_area or length < min_len:
                blocks += 1
                pixels += area
        return blocks, pixels

    def apply_layer_size(self, layer, nw, nh, anchor="center", filt=Image.LANCZOS, undo=True):
        """把某个图层缩放到 nw×nh；anchor=center 保持中心不变，topleft 保持左上角不变。"""
        nw = max(1, int(nw)); nh = max(1, int(nh))
        old_w, old_h = layer.img.size
        if (nw, nh) == (old_w, old_h):
            return False
        if undo:
            self.push_undo()
        self.materialize(layer, 1.0)
        layer.img = layer.img.resize((nw, nh), filt)
        if getattr(layer, "mask", None) is not None:
            layer.mask = layer.mask.resize((nw, nh), Image.BILINEAR)
        if anchor == "center":
            ox, oy = layer.offset
            layer.offset = (int(round(ox - (nw - old_w) / 2.0)),
                            int(round(oy - (nh - old_h) / 2.0)))
        layer.version = getattr(layer, "version", 0) + 1
        self.touch()
        self.refresh_layers()
        self.redraw()
        return True

    def layer_size_dialog(self):
        L = self.active_layer()
        if L is None:
            self.toast("请先选中一个图层")
            return
        win = tk.Toplevel(self)
        win.title("图层大小 — " + L.name)
        win.configure(bg=PANEL)
        win.geometry("400x330")
        win.transient(self)

        ow, oh = L.img.size
        tk.Label(win, text="当前尺寸：%d × %d" % (ow, oh), bg=PANEL, fg=DIM,
                 anchor="w").pack(fill="x", padx=16, pady=(14, 6))

        rf = tk.Frame(win, bg=PANEL); rf.pack(fill="x", padx=16, pady=2)
        tk.Label(rf, text="宽", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        wv = tk.IntVar(value=ow)
        tk.Entry(rf, textvariable=wv, width=8, bg="#0f1626", fg=INK,
                 insertbackground=INK, relief="flat").pack(side="left", padx=(0, 12))
        tk.Label(rf, text="高", bg=PANEL, fg=INK, width=4, anchor="w").pack(side="left")
        hv = tk.IntVar(value=oh)
        tk.Entry(rf, textvariable=hv, width=8, bg="#0f1626", fg=INK,
                 insertbackground=INK, relief="flat").pack(side="left")

        keep = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="保持宽高比", variable=keep, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(anchor="w", padx=16, pady=(8, 0))

        pf = tk.Frame(win, bg=PANEL); pf.pack(fill="x", padx=16, pady=(6, 0))
        tk.Label(pf, text="比例", bg=PANEL, fg=INK, width=6, anchor="w").pack(side="left")
        for pct in (25, 50, 100, 150, 200, 400):
            tk.Button(pf, text="%d%%" % pct, bg="#1a2338", fg=INK, relief="flat", padx=6,
                      command=lambda p=pct: (wv.set(max(1, int(ow * p / 100))),
                                             hv.set(max(1, int(oh * p / 100))))).pack(side="left", padx=2)

        af = tk.Frame(win, bg=PANEL); af.pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(af, text="锚点", bg=PANEL, fg=INK, width=6, anchor="w").pack(side="left")
        anc = tk.StringVar(value="center")
        tk.Radiobutton(af, text="保持中心", value="center", variable=anc, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left", padx=4)
        tk.Radiobutton(af, text="保持左上角", value="topleft", variable=anc, bg=PANEL, fg=INK,
                       selectcolor="#1a2338", activebackground=PANEL).pack(side="left", padx=4)

        info = tk.Label(win, text="", bg=PANEL, fg=CYAN, anchor="w")
        info.pack(fill="x", padx=16, pady=(8, 0))

        def apply():
            try:
                nw = int(wv.get()); nh = int(hv.get())
            except Exception:
                messagebox.showerror("输入无效", "宽高必须是正整数")
                return
            if nw < 1 or nh < 1:
                messagebox.showerror("输入无效", "宽高必须大于 0")
                return
            self.apply_layer_size(L, nw, nh, anchor=anc.get())
            self.toast("图层「%s」已缩放为 %d × %d" % (L.name, nw, nh))
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="应用", command=apply, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _arrow_nudge(self, event):
        """方向键微调当前图层位置（Shift 加速到 10 像素）。"""
        try:
            w = self.focus_get()
            if w is not None and w.winfo_class() in ("Entry", "Text", "Spinbox", "TEntry"):
                return
        except Exception:
            pass
        if not (0 <= self.active < len(self.layers)):
            return
        step = 10 if (event.state & 0x0001) else 1
        dx = dy = 0
        if event.keysym == "Left":
            dx = -step
        elif event.keysym == "Right":
            dx = step
        elif event.keysym == "Up":
            dy = -step
        elif event.keysym == "Down":
            dy = step
        if not (dx or dy):
            return
        self.push_undo()
        L = self.layers[self.active]
        L.offset = (L.offset[0] + dx, L.offset[1] + dy)
        L.version = getattr(L, "version", 0) + 1
        self.touch()
        self.redraw()
        try:
            self.status.configure(text="图层「%s」位置：%d, %d" % (L.name, L.offset[0], L.offset[1]))
        except Exception:
            pass
