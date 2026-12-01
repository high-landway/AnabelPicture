"""AnabelPicture — selection 相关功能"""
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

class SelectionMixin:
    def sel_rect(self):
        if not self.sel:
            return None
        x0, y0, x1, y1 = self.sel
        x0 = max(0, min(self.doc_w - 1, int(round(x0))))
        y0 = max(0, min(self.doc_h - 1, int(round(y0))))
        x1 = max(x0 + 1, min(self.doc_w, int(round(x1))))
        y1 = max(y0 + 1, min(self.doc_h, int(round(y1))))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        return (x0, y0, x1, y1)

    def clear_sel(self):
        self.sel = None
        self.redraw()

    def start_crop(self):
        """点一下进入裁剪模式；框好后再次点击（或回车/双击）才真正裁剪。"""
        if self.crop_mode and self.sel_rect():
            self.crop_to_sel()
            return
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        self.crop_mode = True
        self.pending_action = "crop"
        self.sel = None
        self.set_tool("rect")
        try:
            self.crop_btn.configure(text="确认裁剪")
        except Exception:
            pass
        self.toast("拖动鼠标框选要保留的区域，然后点“确认”或按回车")

    def crop_to_sel(self):
        self.crop_mode = False
        try:
            self.crop_btn.configure(text="裁剪选区")
        except Exception:
            pass
        r = self.sel_rect()
        if not r:
            self.toast("先框选一个区域")
            return
        x0, y0, x1, y1 = r
        self.push_undo()
        for L in self.layers:
            lx0, ly0, lx1, ly1 = L.box()
            ix0 = max(lx0, x0); iy0 = max(ly0, y0)
            ix1 = min(lx1, x1); iy1 = min(ly1, y1)
            if ix1 <= ix0 or iy1 <= iy0:
                L.img = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
                L.offset = (0, 0)
                L.mask = None
                continue
            L.img = L.img.crop((ix0 - lx0, iy0 - ly0, ix1 - lx0, iy1 - ly0))
            if getattr(L, "mask", None) is not None:
                L.mask = L.mask.crop((ix0 - lx0, iy0 - ly0, ix1 - lx0, iy1 - ly0))
            L.offset = (ix0 - x0, iy0 - y0)
        self.doc_w = x1 - x0
        self.doc_h = y1 - y0
        self.sel = None
        self.pending_action = None
        self.hide_confirm()
        self.fit_view()

    def delete_sel(self):
        r = self.sel_rect(); L = self.active_layer()
        if not r or L is None:
            return
        self.push_undo()
        self._ensure_writable(L)
        ImageDraw.Draw(L.img).rectangle([r[0], r[1], r[2], r[3]], fill=(0, 0, 0, 0))
        self.redraw()

    def fill_sel(self):
        r = self.sel_rect(); L = self.active_layer()
        if not r or L is None:
            return
        self.push_undo()
        self._ensure_writable(L)
        ImageDraw.Draw(L.img).rectangle([r[0], r[1], r[2], r[3]],
                                        fill=self.hex_rgb(self.color) + (255,))
        self.redraw()

    def copy_sel(self):
        r = self.sel_rect()
        if not r:
            return
        self.clip_img = self.flatten().crop(r)

    def paste(self):
        L = self.active_layer()
        if L is None or self.clip_img is None:
            return
        self.push_undo()
        self._ensure_writable(L)
        pos = (self.sel[0], self.sel[1]) if self.sel else (0, 0)
        L.img.alpha_composite(self.clip_img.convert("RGBA"), (int(pos[0]), int(pos[1])))
        self.redraw()

    def export_sel(self):
        r = self.sel_rect()
        if not r:
            return
        img = self.flatten().crop(r)
        path = self.ask_save(defaultextension=".png", filetypes=[("PNG", "*.png")])
        if path:
            img.save(path)
