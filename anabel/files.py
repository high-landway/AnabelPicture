"""AnabelPicture — files 相关功能"""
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

class FilesMixin:
    HELP_SECTIONS = (
        ("文件与导出", (
            ("打开地图", "可打开图片，也支持 .gmap / .zip（瓦片地图、图层包、带算子）"),
            ("打开 PSD…", "支持 PSD 与 PSB（大文档格式）；打开后为预览精度，用「解码 ▾」看原像素"),
            ("打开大图", "PNG/JPG/BMP/TIF/WEBP/GIF 等任意尺寸：自动建缩放金字塔，几十 MB 也在 1 秒内"),
            ("导出…", "一个入口，可选 PNG / ZIP / PSD / GMAP 四种格式"),
            ("PSD / PSB", "导出时选 .psb 即写成大文档格式（尺寸上限 30 万像素）"),
            ("高级导出", "把画面切成 4/9/16/32 块，每块存成 PSD，整体打成一个 ZIP"),
            ("文字工具", "选「文字」后点画布插入；字体/字号/颜色在左侧，支持多行与粗斜体"),
            ("GMAP 地图包", "GameMap 直接打开：512 瓦片 + 可选算子（小图层→算子）；"
                            "图层名写「红一 5-3-4」会自动变成攻-防-动"),
            ("Ctrl + Z", "撤销"),
            ("Ctrl + Y", "重做"),
            ("F11", "全屏 / 退出全屏"),
            ("F1", "打开本说明"),
            ("Esc", "取消选区 / 取消待确认的操作 / 退出全屏"),
            ("Enter", "确认待执行的操作；无待确认时 = 裁剪到选区"),
        )),
        ("画布浏览", (
            ("滚轮", "以光标为中心缩放画布"),
            ("中键拖动", "平移画布"),
            ("平移工具 + 左键拖动", "平移画布"),
            ("双击画布", "裁剪到当前选区"),
            ("右键画布", "裁剪 / 取消选区 / 复制 / 粘贴 菜单"),
            ("窗口 ▾", "适应窗口 / 全屏"),
        )),
        ("绘图工具（左侧）", (
            ("画笔 / 橡皮", "左键拖动绘制；Ctrl+Z 撤销；粗细与不透明度在左侧滑块"),
            ("右键「画笔」按钮", "选择笔刷（圆形 / 像素 / 二值 / 自定义）"),
            ("色擦", "只擦与当前颜色接近的像素；大小与容差可在左侧单独调，可反选、可吸色"),
            ("吸色", "点击画布取色，自动加入自定义调色板"),
            ("油漆桶", "默认只按当前图层判断边界（其他图层挡不住）；容差与模式在左侧"),
            ("框选", "拖出矩形选区，之后按 Enter 确认执行"),
            ("拖参考", "拖动参考图定位，滚轮缩放参考图"),
            ("蒙版", "创建 / 移除当前图层的绘制遮罩"),
            ("移动层", "在画布上拖动当前图层；方向键微调 1px，Shift+方向键 10px"),
            ("缩放层", "左右拖动缩放当前图层（以中心为准）；精确尺寸用右键「图层大小…」"),
        )),
        ("图层列表（右侧）", (
            ("左键拖动", "框选多个图层（Ctrl+拖动 = 追加选择）"),
            ("Alt + 左键拖动", "调整图层顺序（可整组移动，支持 Ctrl+Z 撤销）"),
            ("双击图层", "显示 / 隐藏该图层"),
            ("右键图层", "隐藏 / 只显示 / 重命名 / 复制 / 删除 / 上移 / 下移 / 合并"),
            ("Ctrl + D", "复制当前图层"),
            ("右键 → 图层大小…", "按数值缩放单个图层（保持比例 / 保持中心或左上角）"),
            ("全部显示 / 全部隐藏", "一键切换所有图层可见性"),
            ("选中显示 / 选中隐藏", "对框选中的图层批量处理"),
        )),
        ("大文件（PSD）", (
            ("打开 PSD", "0.4 秒读出结构；像素按当前缩放自动解码（预览精度）"),
            ("解码 ▾ → 当前图层", "把正在编辑的图层解到原分辨率（快）"),
            ("解码 ▾ → 视野内图层", "把可见图层解到原分辨率（可中途停止）"),
            ("解码 ▾ → 全部图层", "整份 PSD 全精度解码（很慢，内存大）"),
            ("在图层上落笔", "若该层还没解码，会先自动解码再画"),
        )),
        ("提取与处理（工具栏）", (
            ("高级提取 ▾", "提取河流 / 国界 / 海岸线，可指定输出颜色"),
            ("高级筛选…", "删除小碎块或过细的线条"),
            ("颜色转透明…", "把指定颜色变透明，支持容差与羽化"),
            ("一键换色…", "按颜色替换，可按线条粗细限定范围"),
            ("线条清晰化", "对选区内的线条做锐化/二值化"),
            ("大小 ▾", "图像大小（缩放内容）/ 画布大小（不缩放内容）"),
        )),
    )

    def open_map(self):
        path = self.ask_open(
            title="打开地图 / 图片 / 地图包",
            filetypes=[("地图包与图片", "*.gmap *.zip *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"),
                       ("GameMap 地图包", "*.gmap"),
                       ("ZIP 素材包", "*.zip"),
                       ("图片", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"),
                       ("全部", "*.*")])
        if not path:
            return
        if os.path.splitext(path)[1].lower() in (".gmap", ".zip"):
            self.open_archive(path)
            return
        # 大图用忙碌光标，避免“点了没反应”
        big_hint = ""
        try:
            self.configure(cursor="watch"); self.update_idletasks()
        except Exception:
            pass
        try:
            im = Image.open(path)
            w, h = im.size
            t0 = time.time()
            try:
                img = im.convert("RGBA")
            except MemoryError:
                # 内存不够时退一步：JPEG 可降采样解码，其它格式先缩到 6000 长边
                im = Image.open(path)
                if (im.format or "").upper() == "JPEG":
                    im.draft("RGB", (max(1, w // 2), max(1, h // 2)))
                img = im.convert("RGBA")
                if max(img.size) > 6000:
                    k = 6000.0 / max(img.size)
                    img = img.resize((max(1, int(img.width * k)),
                                      max(1, int(img.height * k))), Image.LANCZOS)
                big_hint = "（内存不足，已按 %d×%d 载入）" % img.size
            finally:
                try:
                    im.close()
                except Exception:
                    pass
        except Exception as ex:
            try:
                self.configure(cursor="")
            except Exception:
                pass
            messagebox.showerror("打开失败", str(ex)); return
        if self.layers:
            self.push_undo()
        self.doc_w, self.doc_h = img.size
        self.layers = [Layer("底图", img)]
        self.active = 0
        self.sel = None
        self.crop_mode = False
        try:
            self.crop_btn.configure(text="裁剪选区")
        except Exception:
            pass
        # 大图先建好 mipmap，首帧之后按帧就快了
        if self.doc_w * self.doc_h > 4_000_000:
            self.prewarm_mips()
        self.refresh_layers()
        self.fit_view()
        dt = time.time() - t0
        try:
            self.configure(cursor="")
        except Exception:
            pass
        self.toast("已打开 %s（%d×%d，%.0f 万像素，%.2fs）%s"
                   % (os.path.basename(path), self.doc_w, self.doc_h,
                      self.doc_w * self.doc_h / 10000.0, dt, big_hint))

    def open_archive(self, path):
        """打开 .gmap / .zip：瓦片地图 / 图片 / AnabelPicture 图层包 / 带算子。"""
        import json
        try:
            z = zipfile.ZipFile(path)
        except Exception as ex:
            messagebox.showerror("打开失败", "不是有效的 ZIP 包：\n%s" % ex)
            return
        with z:
            names = z.namelist()
            meta = None
            if "meta.json" in names:
                try:
                    meta = json.loads(z.read("meta.json").decode("utf-8"))
                except Exception:
                    meta = None
            pack = None
            if "manifest.json" in names:
                try:
                    pack = json.loads(z.read("manifest.json").decode("utf-8"))
                except Exception:
                    pack = None

            # 1) 瓦片地图（档次三）
            if meta and meta.get("levels"):
                big = self._assemble_tiles(z, meta)
                if big is None:
                    messagebox.showerror("打开失败", "瓦片缺失，无法拼出地图")
                    return
                new_layers = [Layer(meta.get("name") or "地图", big, (0, 0))]
                doc_w, doc_h = big.size
                # 带算子：每个算子作为一个图层
                for i, c in enumerate(meta.get("counters") or []):
                    entry = c.get("image") or c.get("img") or c.get("png")
                    if not entry or entry not in names:
                        continue
                    try:
                        ci = Image.open(io.BytesIO(z.read(entry))).convert("RGBA")
                    except Exception:
                        continue
                    L = Layer(c.get("name") or ("算子%d" % (i + 1)), ci,
                              (int(c.get("x", 0)), int(c.get("y", 0))))
                    L.group = c.get("faction")
                    new_layers.append(L)
                self._install_archive_layers(path, doc_w, doc_h, new_layers,
                                             note=("瓦片地图 + %d 个算子" % (len(new_layers) - 1)
                                                   if len(new_layers) > 1 else "瓦片地图"))
                return

            # 2) AnabelPicture 图层包
            if pack and isinstance(pack.get("layers"), list):
                new_layers = []
                for item in pack["layers"]:
                    fn = item.get("file")
                    if not fn or fn not in names:
                        continue
                    try:
                        li = Image.open(io.BytesIO(z.read(fn))).convert("RGBA")
                    except Exception:
                        continue
                    L = Layer(item.get("name") or fn, li,
                              tuple(item.get("offset") or (0, 0)))
                    L.visible = bool(item.get("visible", True))
                    try:
                        L.opacity = float(item.get("opacity", 1.0))
                    except Exception:
                        L.opacity = 1.0
                    L.group = item.get("group")
                    new_layers.append(L)
                if new_layers:
                    dw = int(pack.get("width") or max(
                        L.offset[0] + L.img.width for L in new_layers))
                    dh = int(pack.get("height") or max(
                        L.offset[1] + L.img.height for L in new_layers))
                    self._install_archive_layers(path, dw, dh, new_layers,
                                                 note="图层包 %d 层" % len(new_layers))
                    return

            # 3) meta 指定图片（可能在包外）
            entry = None
            if meta:
                for k in ("image", "picture", "map", "file", "bg", "图片"):
                    if meta.get(k):
                        entry = meta[k]
                        break
            if entry and entry not in names:
                alt = os.path.join(os.path.dirname(path), entry)
                if os.path.exists(alt):
                    img = Image.open(alt).convert("RGBA")
                    self._install_archive_layers(path, img.width, img.height,
                                                 [Layer(meta.get("name") or "地图", img, (0, 0))],
                                                 note="外部图片")
                    return
                entry = None
            if not entry:
                entry = self._zip_first_image(z, names)
            if not entry:
                messagebox.showerror("打开失败", "这个压缩包里既没有瓦片，也没有可用的图片")
                return
            img = Image.open(io.BytesIO(z.read(entry))).convert("RGBA")
            name = (meta or {}).get("name") or os.path.splitext(os.path.basename(entry))[0]
            self._install_archive_layers(path, img.width, img.height,
                                         [Layer(name, img, (0, 0))], note="图片包")

    def _install_archive_layers(self, path, doc_w, doc_h, layers, note=""):
        if self.layers:
            self.push_undo()
        self.doc_w, self.doc_h = int(doc_w), int(doc_h)
        self.layers = layers
        self.active = len(layers) - 1 if layers else 0
        self.sel = None
        self.crop_mode = False
        try:
            self.crop_btn.configure(text="裁剪选区")
        except Exception:
            pass
        self.source_path = path
        self.refresh_layers()
        self.fit_view()
        self.toast("已打开 %s（%s）" % (os.path.basename(path), note))

    def _zip_first_image(self, z, names):
        exts = (".png", ".jpg", ".jpeg", ".bmp", ".gif")
        for n in names:
            if n.lower().endswith(exts) and not n.startswith("__MACOSX"):
                return n
        return None

    def _assemble_tiles(self, z, meta):
        """按 meta 的 levels 拼出整幅图（优先 div=1 的那层）。"""
        W = int(meta.get("width") or 0)
        H = int(meta.get("height") or 0)
        ts = int(meta.get("tileSize") or 512)
        levels = meta.get("levels") or []
        if not levels:
            return None
        levels = sorted(levels, key=lambda l: int(l.get("div", 1)))
        lv = levels[0]
        div = max(1, int(lv.get("div", 1)))
        lw = max(1, int(math.ceil((W or ts) / float(div))))
        lh = max(1, int(math.ceil((H or ts) / float(div))))
        cols = int(lv.get("cols") or int(math.ceil(lw / float(ts))))
        rows = int(lv.get("rows") or int(math.ceil(lh / float(ts))))
        ext = str(lv.get("ext") or "png")
        canvas = Image.new("RGBA", (cols * ts, rows * ts), (255, 255, 255, 0))
        li = levels.index(lv)
        got = 0
        for r in range(rows):
            for c in range(cols):
                name = "tiles/L%d/%d_%d.%s" % (li, c, r, ext)
                if name not in z.namelist():
                    name = name.replace("/L%d/" % li, "/L%d/" % li)
                if name in z.namelist():
                    try:
                        t = Image.open(io.BytesIO(z.read(name))).convert("RGBA")
                        canvas.paste(t, (c * ts, r * ts))
                        got += 1
                    except Exception:
                        pass
        if not got:
            return None
        if W and H:
            canvas = canvas.crop((0, 0, W, H))
        return canvas

    def import_layer(self):
        if not self.doc_w:
            self.open_map(); return
        path = self.ask_open(filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"), ("全部", "*.*")])
        if not path:
            return
        try:
            img = Image.open(path).convert("RGBA")
        except Exception as ex:
            messagebox.showerror("导入失败", str(ex)); return
        k = min(self.doc_w / img.width, self.doc_h / img.height)
        w = max(1, int(img.width * k)); h = max(1, int(img.height * k))
        img = img.resize((w, h), Image.LANCZOS)
        canvas = Image.new("RGBA", (self.doc_w, self.doc_h), (0, 0, 0, 0))
        canvas.alpha_composite(img, ((self.doc_w - w) // 2, (self.doc_h - h) // 2))
        self.push_undo()
        self.layers.insert(self.active + 1, Layer("导入 %d" % (len(self.layers) + 1), canvas))
        self.active += 1
        self.refresh_layers(); self.redraw()

    def _layer_full_image(self, L):
        """取图层图像，并保证它是文档像素尺度（低分辨率层会解码或放大）。"""
        sc = getattr(L, "scale", 1.0) or 1.0
        if sc >= 0.999:
            return L.img
        if getattr(L, "loader", None) is not None and not getattr(L, "pending", False):
            try:
                if self.materialize(L, 1.0):
                    sc = getattr(L, "scale", 1.0) or 1.0
                    if sc >= 0.999:
                        return L.img
            except Exception:
                pass
        img = L.img
        try:
            return img.resize((max(1, int(round(img.width / sc))),
                               max(1, int(round(img.height / sc)))), Image.BILINEAR)
        except Exception:
            return img

    def flatten(self):
        key = (self._content_version, self.doc_w, self.doc_h,
               tuple((id(L.img), L.offset, L.visible, round(L.opacity, 3)) for L in self.layers))
        if self._flat_cache is not None and self._flat_key == key:
            return self._flat_cache
        img = Image.new("RGBA", (max(1, self.doc_w), max(1, self.doc_h)), (0, 0, 0, 0))
        for L in self.layers:
            if not L.visible or getattr(L, "pending", False):
                continue
            # 低分辨率图层先还原到文档尺度，否则会按 1/8 之类的尺寸贴在左上角
            layer = self._layer_full_image(L)
            if L.opacity < 0.999:
                layer = layer.copy()
                layer.putalpha(layer.split()[3].point(lambda v: int(v * L.opacity)))
            img.alpha_composite(layer, (L.offset[0], L.offset[1])) if (
                L.offset[0] >= 0 and L.offset[1] >= 0 and
                L.offset[0] + layer.width <= img.width and
                L.offset[1] + layer.height <= img.height) else img.paste(layer, L.offset, layer)
        self._flat_cache = img
        self._flat_key = key
        return img

    def export_png(self, path=None):
        if not self.doc_w:
            return
        self.materialize_all()
        if path is None:
            path = self.ask_save(defaultextension=".png",
                                                filetypes=[("PNG", "*.png")])
            if not path:
                return
        try:
            self.flatten().convert("RGB").save(path)
        except Exception as ex:
            self.export_error(path, ex)
            return None
        self.remember_dir(path)
        self.toast("已导出 PNG：" + os.path.basename(path))
        return path

    def write_layer_pack(self, path, doc_w, doc_h, layers):
        """把 [{name,img,offset,visible,opacity,group}] 写成 ZIP 图层包（不依赖编辑器状态）。"""
        import json
        manifest = {"width": int(doc_w), "height": int(doc_h), "layers": [],
                    "note": "每层 PNG 只包含自身内容，位置见 offset"}
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for i, L in enumerate(layers):
                safe = "".join(ch for ch in (L.get("name") or "layer")
                               if ch not in '\\/:*?"<>|') or "layer"
                fn = "%02d_%s.png" % (i, safe)
                buf = io.BytesIO()
                L["img"].save(buf, format="PNG")
                z.writestr(fn, buf.getvalue())
                manifest["layers"].append({
                    "index": i, "name": L.get("name"), "file": fn,
                    "offset": list(L.get("offset") or (0, 0)),
                    "visible": bool(L.get("visible", True)),
                    "opacity": float(L.get("opacity", 1.0)),
                    "group": L.get("group")})
            # 缩略合成图：按 4096 长边封顶，避免 43200×21600 这种画布直接分配 3.7GB
            k = min(1.0, 4096.0 / float(max(1, max(doc_w, doc_h))))
            pw = max(1, int(round(doc_w * k)))
            ph = max(1, int(round(doc_h * k)))
            comp = Image.new("RGBA", (pw, ph), (255, 255, 255, 0))
            for L in layers:
                if not L.get("visible", True):
                    continue
                img = L["img"]
                if abs(float(L.get("opacity", 1.0)) - 1.0) > 0.001:
                    img = img.copy()
                    img.putalpha(img.split()[3].point(lambda v: int(v * float(L.get("opacity", 1.0)))))
                if k != 1.0:
                    img = img.resize((max(1, int(round(img.width * k))),
                                      max(1, int(round(img.height * k)))), Image.BILINEAR)
                ox, oy = (L.get("offset") or (0, 0))[0], (L.get("offset") or (0, 0))[1]
                comp.alpha_composite(img, (int(round(ox * k)), int(round(oy * k))))
            buf = io.BytesIO()
            comp.convert("RGB").save(buf, format="PNG")
            z.writestr("composite.png", buf.getvalue())
            manifest["previewScale"] = k
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        return path

    def build_gmap_from(self, layers, doc_w, doc_h, out_path, tile_size=512):
        """用给定的图层列表生成 .gmap（不依赖当前文档状态）。"""
        import json
        # 超大画布按 4000 万像素封顶缩放，否则全幅 RGBA 会吃掉几个 GB
        MAX_PX = 40_000_000
        total_px = float(doc_w) * float(doc_h)
        k = 1.0 if total_px <= MAX_PX else (MAX_PX / total_px) ** 0.5
        gw = max(1, int(round(doc_w * k)))
        gh = max(1, int(round(doc_h * k)))
        comp = Image.new("RGBA", (gw, gh), (255, 255, 255, 0))
        for L in layers:
            if not L.get("visible", True):
                continue
            img = L["img"]
            if abs(float(L.get("opacity", 1.0)) - 1.0) > 0.001:
                img = img.copy()
                img.putalpha(img.split()[3].point(lambda v: int(v * float(L.get("opacity", 1.0)))))
            if k != 1.0:
                img = img.resize((max(1, int(round(img.width * k))),
                                  max(1, int(round(img.height * k)))), Image.BILINEAR)
            ox, oy = (L.get("offset") or (0, 0))[0], (L.get("offset") or (0, 0))[1]
            comp.alpha_composite(img, (int(round(ox * k)), int(round(oy * k))))
        levels = self.gmap_levels(gw, gh, tile_size)
        meta = {"name": os.path.splitext(os.path.basename(out_path))[0],
                "width": int(gw), "height": int(gh), "tileSize": tile_size,
                "nativeWidth": int(doc_w), "nativeHeight": int(doc_h),
                "exportScale": k,
                "levels": [{"div": l["div"], "cols": l["cols"], "rows": l["rows"],
                            "ext": l["ext"]} for l in levels],
                "movement": {"pixelsPerMovementPoint": 1, "showMovementRange": False,
                             "limitMovementDrag": False, "simulationMode": False},
                "display": {"showMap": True, "showLabels": True, "mapOpacity": 1.0}}
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
            flat = Image.new("RGB", comp.size, (255, 255, 255))
            flat.paste(comp, (0, 0), comp)
            b = io.BytesIO(); flat.save(b, format="JPEG", quality=90)
            z.writestr("map.jpg", b.getvalue())
            for li, lv in enumerate(levels):
                lw, lh = lv["w"], lv["h"]
                scaled = comp if lv["div"] == 1 else comp.resize((lw, lh), Image.LANCZOS)
                ext = lv["ext"]
                for r in range(lv["rows"]):
                    for c in range(lv["cols"]):
                        box = (c * tile_size, r * tile_size,
                               min((c + 1) * tile_size, lw), min((r + 1) * tile_size, lh))
                        tile = scaled.crop(box)
                        b = io.BytesIO()
                        if ext == "png":
                            tile.save(b, format="PNG")
                        else:
                            f2 = Image.new("RGB", tile.size, (255, 255, 255))
                            f2.paste(tile, (0, 0), tile)
                            f2.save(b, format="JPEG", quality=90)
                        z.writestr("tiles/L%d/%d_%d.%s" % (li, c, r, ext), b.getvalue())
                scaled = None
            z.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
        return out_path

    def export_zip(self, path=None):
        if not self.doc_w:
            return
        self.materialize_all()
        if path is None:
            path = self.ask_save(defaultextension=".zip",
                                 filetypes=[("ZIP", "*.zip")])
            if not path:
                return
        self._last_target = path
        manifest = {"width": self.doc_w, "height": self.doc_h, "layers": [],
                    "note": "每层 PNG 只包含自身内容，位置见 offset"}
        payload = []
        for i, L in enumerate(self.layers):
            safe = "".join(ch for ch in L.name if ch not in '\\/:*?"<>|') or "layer"
            fn = "%02d_%s.png" % (i, safe)
            buf = io.BytesIO()
            L.img.save(buf, format="PNG")
            payload.append((fn, buf.getvalue()))
            manifest["layers"].append({"index": i, "name": L.name, "file": fn,
                                       "offset": list(L.offset),
                                       "visible": L.visible, "opacity": L.opacity,
                                       "group": getattr(L, "group", None)})
        buf = io.BytesIO()
        self.flatten().convert("RGB").save(buf, format="PNG")
        comp = buf.getvalue()
        import json
        mani = json.dumps(manifest, ensure_ascii=False, indent=2)

        def _do_zip(target):
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
                for fn, data in payload:
                    z.writestr(fn, data)
                z.writestr("composite.png", comp)
                z.writestr("manifest.json", mani)

        try:
            _do_zip(path)
        except Exception as ex:
            self.export_error(path, ex)
            return None
        self.remember_dir(path)
        self.toast("已导出 ZIP：" + os.path.basename(path))
        return path

    def export_psd(self, path=None):
        if not self.layers:
            self.toast("没有可导出的图层")
            return
        import psd_io
        if path is None:
            path = self.ask_save(
                title="导出 PSD / PSB", defaultextension=".psd",
                filetypes=[("Photoshop 文件 (PSD/PSB)", "*.psd *.psb"),
                           ("PSD 文件", "*.psd"),
                           ("PSB 大文档", "*.psb")])
            if not path:
                return
        self.materialize_all()
        items = []
        for L in self.layers:
            items.append({"name": L.name, "img": L.img, "offset": L.offset,
                          "visible": L.visible, "opacity": L.opacity,
                          "group": getattr(L, "group", None)})
        try:
            psd_io.write_psd(path, self.doc_w, self.doc_h, items)
        except Exception as ex:
            self.export_error(path, ex)
            return None
        self.remember_dir(path)
        self._last_psd_ext = os.path.splitext(path)[1].lower()
        kind = "PSB" if self._last_psd_ext == ".psb" else "PSD"
        self.toast("已导出 %s：%s（%d 层）" % (kind, os.path.basename(path), len(items)))
        return path

    def export_error(self, path, ex):
        messagebox.showerror(
            "导出失败",
            "无法写入：\n%s\n\n原因：%s\n\n"
            "若提示权限不足，请用管理员身份运行本程序。" % (path, ex))

    def gmap_levels(self, w, h, tile_size=512):
        levels = []
        div = 1
        while True:
            lw = max(1, int(math.ceil(w / float(div))))
            lh = max(1, int(math.ceil(h / float(div))))
            cols = max(1, int(math.ceil(lw / float(tile_size))))
            rows = max(1, int(math.ceil(lh / float(tile_size))))
            levels.append({"div": div, "cols": cols, "rows": rows,
                           "ext": "png" if div == 1 else "jpg",
                           "w": lw, "h": lh})
            if lw <= tile_size and lh <= tile_size:
                break
            div *= 2
            if div > 4096:
                break
        return levels

    def build_gmap(self, path, name=None, tile_size=512,
                   progress=None, should_stop=None,
                   counters=False, max_counter_px=96, group_as_faction=True,
                   fallback_image=True):
        """导出 GameMap 的 .gmap（档次三：瓦片 + 可选算子）。"""
        self.materialize_all()
        W, H = self.doc_w, self.doc_h

        # 先挑出“要做算子”的图层，底图里必须排除它们，否则会重复出现
        counter_layers = []
        if counters:
            for L in self.layers:
                if not L.visible or getattr(L, "pending", False):
                    continue
                w, h = L.img.size
                if w <= 1 or h <= 1 or max(w, h) > max_counter_px:
                    continue
                counter_layers.append(L)
        exclude = set(id(L) for L in counter_layers)

        img = Image.new("RGBA", (W, H), (255, 255, 255, 0))
        for L in self.layers:
            if id(L) in exclude or not L.visible or getattr(L, "pending", False):
                continue
            layer = self._layer_full_image(L)
            if L.opacity < 0.999:
                layer = layer.copy()
                layer.putalpha(layer.split()[3].point(lambda v: int(v * L.opacity)))
            pos = (int(L.offset[0]), int(L.offset[1]))
            if (pos[0] >= 0 and pos[1] >= 0 and pos[0] + layer.width <= W
                    and pos[1] + layer.height <= H):
                img.alpha_composite(layer, pos)
            else:
                img.paste(layer, pos, layer)
        if img.size != (W, H):
            fixed = Image.new("RGBA", (W, H), (255, 255, 255, 0))
            fixed.alpha_composite(img, (0, 0))
            img = fixed
        levels = self.gmap_levels(W, H, tile_size)
        total_tiles = sum(l["cols"] * l["rows"] for l in levels)

        # 兜底底图：整幅 JPEG（不能再用缩略图，否则瓦片缺失时会回退成小图）
        def make_fallback():
            flat = Image.new("RGB", img.size, (255, 255, 255))
            flat.paste(img, (0, 0), img)
            b = io.BytesIO()
            flat.save(b, format="JPEG", quality=90)
            return b.getvalue()

        # 图层 → 算子
        counters_out = []
        factions = []
        faction_color = {}
        palette = ["#c0392b", "#2e86de", "#27ae60", "#f39c12",
                   "#8e44ad", "#16a085", "#7f8c8d", "#d35400"]
        if counter_layers:
            n = 0
            for L in counter_layers:
                n += 1
                nm = L.name or ("算子%d" % n)
                av = dv = mv = None
                mm = re.search(r"\s+(\d{1,2})\s*[-/．]\s*(\d{1,2})\s*[-/．]\s*(\d{1,2})\s*$", nm)
                if mm:
                    av, dv, mv = (int(g) for g in mm.groups())
                    nm = nm[:mm.start()].strip() or ("算子%d" % n)
                c = {
                    "name": nm,
                    "faction": (getattr(L, "group", None) if group_as_faction else None),
                    "x": int(L.offset[0]),
                    "y": int(L.offset[1]),
                    "image": "counters/c%d.png" % n,
                    "_img": L.img,
                    "tray": "map",
                    "status": 0,
                }
                if av is not None:
                    c.update({"attack": av, "defense": dv, "movement": mv})
                counters_out.append(c)
                g = getattr(L, "group", None) if group_as_faction else None
                if g and g not in faction_color:
                    faction_color[g] = palette[len(faction_color) % len(palette)]

        for g, col in faction_color.items():
            factions.append({"id": g, "name": g, "color": col})

        meta = {
            "name": name or os.path.splitext(os.path.basename(path))[0],
            "width": W,
            "height": H,
            "tileSize": tile_size,
            "levels": [{"div": l["div"], "cols": l["cols"], "rows": l["rows"],
                        "ext": l["ext"]} for l in levels],
            "movement": {"pixelsPerMovementPoint": 1,
                         "showMovementRange": False,
                         "limitMovementDrag": False,
                         "simulationMode": False},
            "display": {"showMap": True, "showLabels": True, "mapOpacity": 1.0},
        }
        src = getattr(self, "source_path", None) or getattr(self, "psd_path", None)
        if src:
            meta["sourceImage"] = src
        if factions:
            meta["factions"] = factions
        if counters_out:
            meta["counters"] = [{k: v for k, v in c.items() if not k.startswith("_")}
                                for c in counters_out]

        done = [0]
        import json
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            if fallback_image:
                z.writestr("map.jpg", make_fallback())
            for c in counters_out:
                b = io.BytesIO()
                c["_img"].save(b, format="PNG")
                z.writestr(c["image"], b.getvalue())
            for li, lv in enumerate(levels):
                lw, lh = lv["w"], lv["h"]
                scaled = img if lv["div"] == 1 else img.resize((lw, lh), Image.LANCZOS)
                ext = lv["ext"]
                for r in range(lv["rows"]):
                    for c in range(lv["cols"]):
                        if should_stop is not None and should_stop():
                            raise RuntimeError("cancelled")
                        box = (c * tile_size, r * tile_size,
                               min((c + 1) * tile_size, lw),
                               min((r + 1) * tile_size, lh))
                        tile = scaled.crop(box)
                        b = io.BytesIO()
                        if ext == "png":
                            tile.save(b, format="PNG")
                        else:
                            flat = Image.new("RGB", tile.size, (255, 255, 255))
                            if tile.mode == "RGBA":
                                flat.paste(tile, (0, 0), tile)
                            else:
                                flat.paste(tile.convert("RGB"), (0, 0))
                            flat.save(b, format="JPEG", quality=90)
                        z.writestr("tiles/L%d/%d_%d.%s" % (li, c, r, ext), b.getvalue())
                        done[0] += 1
                        if progress is not None and done[0] % 8 == 0:
                            progress(done[0], total_tiles)
                scaled = None
            z.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
        return total_tiles, len(counters_out)

    def gmap_options_dialog(self):
        """导出 .gmap 前的选项对话框；返回 dict 或 None。"""
        win = tk.Toplevel(self)
        win.title("导出 .gmap 选项")
        win.configure(bg=PANEL)
        win.geometry("420x360")
        win.transient(self)
        opts = {"ok": False, "name": "", "counters": True,
                "max_px": 96, "group": True, "fallback": True}

        tk.Label(win, text="地图名", bg=PANEL, fg=INK, anchor="w").pack(fill="x", padx=16, pady=(14, 2))
        nv = tk.StringVar(value=os.path.splitext(os.path.basename(getattr(self, "source_path", "") or "地图"))[0] or "地图")
        tk.Entry(win, textvariable=nv, bg="#0f1626", fg=INK, insertbackground=INK,
                 relief="flat").pack(fill="x", padx=16)

        cv = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="把图层导出为算子（小于阈值的图层 → 可拖动算子）", variable=cv,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL,
                       anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        mf = tk.Frame(win, bg=PANEL); mf.pack(fill="x", padx=16, pady=2)
        tk.Label(mf, text="算子最大边长", bg=PANEL, fg=INK, width=12, anchor="w").pack(side="left")
        mv = tk.IntVar(value=96)
        tk.Scale(mf, from_=16, to=256, resolution=16, orient="horizontal", variable=mv,
                 bg=PANEL, fg=INK, highlightthickness=0, troughcolor="#1a2338").pack(side="left", fill="x", expand=True)

        gv = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="用图层组名作为阵营（并写入 factions 颜色）", variable=gv,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL,
                       anchor="w").pack(fill="x", padx=14)

        fv = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="同时写入整幅 map.jpg（瓦片损坏时的兜底底图）", variable=fv,
                       bg=PANEL, fg=INK, selectcolor="#1a2338", activebackground=PANEL,
                       anchor="w").pack(fill="x", padx=14, pady=(4, 0))
        tk.Label(win, text="提示：兜底图用整幅 JPEG，不用缩略图；瓦片仍是 L0 PNG 无损。",
                 bg=PANEL, fg=DIM, anchor="w", wraplength=380,
                 font=("Microsoft YaHei", 8)).pack(fill="x", padx=16, pady=(2, 0))

        def ok():
            opts.update({"ok": True, "name": nv.get().strip() or "地图",
                         "counters": bool(cv.get()), "max_px": int(mv.get()),
                         "group": bool(gv.get()), "fallback": bool(fv.get())})
            win.destroy()

        bar = tk.Frame(win, bg=PANEL); bar.pack(side="bottom", fill="x", padx=16, pady=12)
        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="开始导出", command=ok, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(4, 0))
        win.wait_window()
        return opts if opts["ok"] else None

    def export_gmap(self, path=None):
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return None
        if path is None:
            path = self.ask_save(title="导出 .gmap 地图包", defaultextension=".gmap",
                                 filetypes=[("GameMap 地图包", "*.gmap")])
            if not path:
                return None
        opts = self.gmap_options_dialog()
        if opts is None:
            return None

        # 大文档保护：L0 瓦片需要原分辨率合成，可能解码全部图层
        area = self.doc_w * self.doc_h
        lazy = sum(1 for L in self.layers if L.loader is not None and L.scale < 0.999)
        if (area > 40_000_000 and lazy > 20) or len(self.layers) > 200:
            if not messagebox.askyesno(
                    "导出大文档",
                    "当前文档 %d×%d、%d 个图层（其中 %d 层仍是预览精度）。\n\n"
                    "导出 L0 瓦片需要把这些图层全部解到原分辨率，\n"
                    "可能占用数 GB 内存并耗时数分钟。\n\n继续？"
                    % (self.doc_w, self.doc_h, len(self.layers), lazy)):
                return None

        win = tk.Toplevel(self)
        win.title("正在生成 .gmap…")
        win.configure(bg=PANEL)
        win.geometry("360x130")
        win.transient(self)
        lbl = tk.Label(win, text="准备中…", bg=PANEL, fg=INK, anchor="w")
        lbl.pack(fill="x", padx=14, pady=(14, 4))
        bar = ttk.Progressbar(win, maximum=100)
        bar.pack(fill="x", padx=14, pady=6)
        state = {"stop": False}
        tk.Button(win, text="取消", command=lambda: state.__setitem__("stop", True),
                  bg="#1a2338", fg=INK, relief="flat", pady=4).pack(fill="x", padx=14)
        win.update()

        def progress(i, total):
            bar["value"] = int(i * 100 / max(1, total))
            lbl.configure(text="生成瓦片 %d / %d" % (i, total))
            win.update()

        ok = False
        n = 0
        nc = 0
        try:
            n, nc = self.build_gmap(path, name=opts["name"], progress=progress,
                                    should_stop=lambda: state["stop"],
                                    counters=opts["counters"], max_counter_px=opts["max_px"],
                                    group_as_faction=opts["group"],
                                    fallback_image=opts["fallback"])
            ok = True
        except RuntimeError:
            try:
                os.remove(path)
            except Exception:
                pass
            self.toast("已取消导出")
        except Exception as ex:
            import traceback
            traceback.print_exc()
            messagebox.showerror("导出 .gmap 失败", str(ex))
        finally:
            try:
                win.destroy()
            except Exception:
                pass
        if ok:
            self.remember_dir(path)
            self.last_dir = os.path.dirname(os.path.abspath(path))
            self.toast("已导出 .gmap：%s（%d 块瓦片，%d 个算子）"
                       % (os.path.basename(path), n, nc))
            return path
        return None

    def export_dialog(self):
        """统一的导出入口：PNG / ZIP / PSD。"""
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        win = tk.Toplevel(self)
        win.title("导出")
        win.configure(bg=PANEL)
        win.geometry("460x420")
        win.minsize(420, 360)
        win.resizable(True, True)
        win.transient(self)

        # 先放底部按钮栏：即使内容再多、或者高 DPI 把字体放大，按钮也不会被挤出窗口
        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=18, pady=12)

        mode = tk.StringVar(value="png")
        top = tk.Frame(win, bg=PANEL)
        top.pack(side="top", fill="both", expand=True)
        tk.Label(top, text="选择导出格式", bg=PANEL, fg=INK, anchor="w",
                 font=("Microsoft YaHei", 11)).pack(fill="x", padx=18, pady=(16, 8))

        options = (
            ("png", "PNG 图片", "所有图层合成一张图片，铺平输出", ".png"),
            ("zip", "ZIP 图层包", "每层一个 PNG + composite.png + manifest.json", ".zip"),
            ("psd", "PSD / PSB 文件", "保留图层、图层组、可见性与位置；存 .psb 即大文档格式", ".psd"),
            ("gmap", "GMAP 地图包", "GameMap 可直接打开：512 瓦片金字塔 + meta.json", ".gmap"),
        )
        for val, title, desc, _ext in options:
            row = tk.Frame(top, bg=PANEL)
            row.pack(fill="x", padx=14, pady=3)
            tk.Radiobutton(row, text=title, value=val, variable=mode, bg=PANEL, fg=INK,
                           selectcolor="#1a2338", activebackground=PANEL,
                           font=("Microsoft YaHei", 10, "bold"), anchor="w").pack(anchor="w")
            tk.Label(row, text="    " + desc, bg=PANEL, fg=DIM, anchor="w",
                     font=("Microsoft YaHei", 9)).pack(anchor="w")

        info = tk.Label(top, text="", bg=PANEL, fg=DIM, anchor="w",
                        font=("Microsoft YaHei", 9))
        info.pack(fill="x", padx=18, pady=(6, 0))

        def upd(*_):
            n = len(self.layers)
            pending = sum(1 for L in self.layers if getattr(L, "pending", False))
            txt = "文档 %d×%d，%d 个图层" % (self.doc_w, self.doc_h, n)
            if pending:
                txt += "（%d 层待解码，将自动解码）" % pending
            info.configure(text=txt)

        mode.trace_add("write", lambda *a: upd())
        upd()

        def do_export():
            m = mode.get()
            ext = {"png": ".png", "zip": ".zip", "psd": ".psd", "gmap": ".gmap"}[m]
            if m == "psd" and getattr(self, "_last_psd_ext", None) in (".psd", ".psb"):
                ext = self._last_psd_ext
            types = {"png": [("PNG 图片", "*.png")],
                     "zip": [("ZIP 压缩包", "*.zip")],
                     "psd": [("Photoshop 文件 (PSD/PSB)", "*.psd *.psb"),
                             ("PSD 文件", "*.psd"),
                             ("PSB 大文档", "*.psb")],
                     "gmap": [("GameMap 地图包", "*.gmap")]}[m]
            path = self.ask_save(defaultextension=ext, filetypes=types)
            if not path:
                return
            win.destroy()
            try:
                if m == "png":
                    self.export_png(path)
                elif m == "zip":
                    self.export_zip(path)
                elif m == "gmap":
                    self.export_gmap(path)
                else:
                    self.export_psd(path)
            except Exception as ex:
                import traceback
                traceback.print_exc()
                messagebox.showerror("导出失败", str(ex))

        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="导出", command=do_export, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8,
                  font=("Microsoft YaHei", 10, "bold")).pack(side="left", fill="x",
                                                             expand=True, padx=(4, 4))
        tk.Button(bar, text="高级导出…", command=lambda: (win.destroy(), self.advanced_export_dialog()),
                  bg="#2a1f3d", fg=INK, relief="flat", pady=8).pack(side="left", fill="x",
                                                                    expand=True, padx=(4, 0))

    # 分块布局：块数 → (列, 行)
    TILE_LAYOUTS = ((4, (2, 2)), (9, (3, 3)), (16, (4, 4)), (32, (4, 8)))

    def advanced_export_dialog(self):
        """高级导出：把画面切成 4/9/16/32 块，每块写成 PSD，打包成一个 ZIP。"""
        if not self.doc_w:
            self.toast("请先打开一张图片")
            return
        win = tk.Toplevel(self)
        win.title("高级导出 — 分块 PSD 包")
        win.configure(bg=PANEL)
        win.geometry("470x430")
        win.minsize(430, 380)
        win.transient(self)

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=18, pady=12)

        tk.Label(win, text="分块导出（每块一个 PSD，整体打成一个 ZIP）",
                 bg=PANEL, fg=INK, anchor="w",
                 font=("Microsoft YaHei", 11)).pack(fill="x", padx=18, pady=(16, 4))
        tk.Label(win, text="适合超大画幅：分给多人绘制，或分块导入其他软件；"
                           "块与块之间有 1px 重叠以避免接缝。",
                 bg=PANEL, fg=DIM, anchor="w", justify="left",
                 font=("Microsoft YaHei", 9)).pack(fill="x", padx=18, pady=(0, 8))

        choice = tk.IntVar(value=4)
        for count, (cols, rows) in self.TILE_LAYOUTS:
            tw = (self.doc_w + cols - 1) // cols
            th = (self.doc_h + rows - 1) // rows
            row = tk.Frame(win, bg=PANEL)
            row.pack(fill="x", padx=16, pady=2)
            tk.Radiobutton(row, text="%d 块（%d × %d）" % (count, cols, rows), value=count,
                           variable=choice, bg=PANEL, fg=INK, selectcolor="#1a2338",
                           activebackground=PANEL, anchor="w",
                           font=("Microsoft YaHei", 10, "bold")).pack(side="left")
            tk.Label(row, text="每块约 %d × %d" % (tw, th), bg=PANEL, fg=DIM,
                     font=("Microsoft YaHei", 9)).pack(side="left", padx=(10, 0))

        info = tk.Label(win, text="", bg=PANEL, fg=DIM, anchor="w",
                        font=("Microsoft YaHei", 9))
        info.pack(fill="x", padx=18, pady=(10, 0))

        def upd(*_):
            n = choice.get()
            cols, rows = dict(self.TILE_LAYOUTS)[n]
            info.configure(text="文档 %d×%d → %d 块（%d 列 × %d 行），全部 PSD 无损保存在一个 ZIP 里"
                                % (self.doc_w, self.doc_h, n, cols, rows))
        choice.trace_add("write", lambda *a: upd())
        upd()

        def do_it():
            cols, rows = dict(self.TILE_LAYOUTS)[choice.get()]
            path = self.ask_save(title="保存分块 PSD 包", defaultextension=".zip",
                                 filetypes=[("ZIP 压缩包", "*.zip")])
            if not path:
                return
            win.destroy()
            try:
                self.export_tiles_psd(path, cols, rows)
            except Exception as ex:
                import traceback
                traceback.print_exc()
                messagebox.showerror("分块导出失败", str(ex))

        tk.Button(bar, text="取消", command=win.destroy, bg="#1a2338", fg=INK,
                  relief="flat", pady=8).pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(bar, text="导出", command=do_it, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8,
                  font=("Microsoft YaHei", 10, "bold")).pack(side="left", fill="x",
                                                             expand=True, padx=(4, 0))

    def render_region(self, box, background=None):
        """把文档的某个矩形区域（文档坐标）单独合成出来。

        只申请这块区域的画布，内存占用与整幅文档大小无关——
        分块导出大画布时就靠它，避免一次性分配几个 GB 的全幅 RGBA。
        """
        x0, y0, x1, y1 = [int(round(v)) for v in box]
        tw = max(1, x1 - x0)
        th = max(1, y1 - y0)
        out = Image.new("RGBA", (tw, th), background or (0, 0, 0, 0))
        for L in self.layers:
            if not L.visible:
                continue
            # 待解码或分辨率不足的图层：这块用得到，就只解这一层
            if getattr(L, "pending", False) and L.loader is not None:
                try:
                    self.materialize(L, 1.0)
                except Exception:
                    pass
            if getattr(L, "pending", False):
                continue
            full = self._layer_full_image(L)
            lx, ly = int(L.offset[0]), int(L.offset[1])
            lw, lh = full.size
            ix0 = max(x0, lx); iy0 = max(y0, ly)
            ix1 = min(x1, lx + lw); iy1 = min(y1, ly + lh)
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            piece = full.crop((ix0 - lx, iy0 - ly, ix1 - lx, iy1 - ly))
            if L.opacity < 0.999:
                piece = piece.copy()
                piece.putalpha(piece.split()[3].point(lambda v: int(v * L.opacity)))
            try:
                out.alpha_composite(piece, (ix0 - x0, iy0 - y0))
            except Exception:
                out.paste(piece, (ix0 - x0, iy0 - y0), piece)
        return out

    def export_tiles_psd(self, path, cols, rows):
        """把画面切成 cols×rows 块，每块单独渲染并写成 PSD，一起放进一个 ZIP。"""
        import psd_io
        W, H = int(self.doc_w), int(self.doc_h)
        tw = (W + cols - 1) // cols
        th = (H + rows - 1) // rows
        total = cols * rows

        # 进度窗口（带取消）
        prog = tk.Toplevel(self)
        prog.title("正在分块导出…")
        prog.configure(bg=PANEL)
        prog.geometry("380x140")
        prog.transient(self)
        lbl = tk.Label(prog, text="准备…", bg=PANEL, fg=INK, anchor="w")
        lbl.pack(fill="x", padx=14, pady=(14, 4))
        bar = ttk.Progressbar(prog, maximum=100)
        bar.pack(fill="x", padx=14, pady=6)
        state = {"stop": False}
        tk.Button(prog, text="取消", command=lambda: state.__setitem__("stop", True),
                  bg="#1a2338", fg=INK, relief="flat", pady=4).pack(fill="x", padx=14)
        prog.update()

        manifest = {"source": os.path.basename(getattr(self, "_last_target", "") or ""),
                    "width": W, "height": H, "cols": cols, "rows": rows,
                    "tileWidth": tw, "tileHeight": th,
                    "overlap": 1, "format": "PSD", "tiles": []}

        import tempfile, shutil, json
        tmpdir = tempfile.mkdtemp(prefix="anabel_tiles_")
        done = 0
        failed = []
        try:
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                for r in range(rows):
                    for c in range(cols):
                        if state["stop"]:
                            raise RuntimeError("cancelled")
                        x0 = c * tw
                        y0 = r * th
                        # 相邻块各多取 1px，拼回去没有接缝
                        x1 = min(W, x0 + tw + (0 if c == cols - 1 else 1))
                        y1 = min(H, y0 + th + (0 if r == rows - 1 else 1))
                        name = "tile_r%02d_c%02d_x%d_y%d.psd" % (r, c, x0, y0)
                        lbl.configure(text="渲染第 %d / %d 块  %d×%d"
                                           % (done + 1, total, x1 - x0, y1 - y0))
                        prog.update()
                        try:
                            tile = self.render_region((x0, y0, x1, y1))
                            tmp_psd = os.path.join(tmpdir, "t_%d_%d.psd" % (r, c))
                            psd_io.write_psd(tmp_psd, tile.width, tile.height,
                                             [{"name": "块", "img": tile, "offset": (0, 0),
                                               "visible": True, "opacity": 1.0,
                                               "group": None}])
                            with open(tmp_psd, "rb") as f:
                                z.writestr(name, f.read())
                            os.remove(tmp_psd)
                            manifest["tiles"].append({
                                "file": name, "row": r, "col": c,
                                "x": x0, "y": y0,
                                "width": tile.width, "height": tile.height})
                        except Exception as ex:
                            failed.append("第 %d 块（%s）：%s: %s"
                                          % (done + 1, name, type(ex).__name__, ex))
                        done += 1
                        bar["value"] = int(done * 100 / total)
                manifest["count"] = done
                manifest["failed"] = len(failed)
                z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        except RuntimeError:
            prog.destroy()
            shutil.rmtree(tmpdir, ignore_errors=True)
            try:
                os.remove(path)
            except Exception:
                pass
            self.toast("已取消分块导出")
            return None
        except Exception as ex:
            prog.destroy()
            shutil.rmtree(tmpdir, ignore_errors=True)
            try:
                os.remove(path)
            except Exception:
                pass
            messagebox.showerror("分块导出失败", "%s: %s" % (type(ex).__name__, ex))
            return None
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
            try:
                prog.destroy()
            except Exception:
                pass

        if failed:
            messagebox.showwarning(
                "部分块失败",
                "%d / %d 块导出成功，%d 块失败：\n\n%s"
                % (len(manifest["tiles"]), total, len(failed),
                   "\n".join(failed[:6]) + ("\n…" if len(failed) > 6 else "")))
        size_mb = os.path.getsize(path) / 1e6 if os.path.exists(path) else 0
        self.toast("已导出 %d 块 PSD：%s（%.1f MB）"
                   % (len(manifest["tiles"]), os.path.basename(path), size_mb))
        return path

    def show_help(self):
        win = tk.Toplevel(self)
        win.title("AnabelPicture — 说明与快捷键")
        win.configure(bg=PANEL)
        win.geometry("640x640")
        win.transient(self)
        win.minsize(520, 420)

        tk.Label(win, text="说明与快捷键", bg=PANEL, fg=INK, anchor="w",
                 font=("Microsoft YaHei", 13, "bold")).pack(fill="x", padx=16, pady=(14, 2))
        tk.Label(win, text="按 F1 随时打开 / 关闭本窗口，Esc 关闭",
                 bg=PANEL, fg=DIM, anchor="w",
                 font=("Microsoft YaHei", 9)).pack(fill="x", padx=16, pady=(0, 8))

        frame = tk.Frame(win, bg=PANEL)
        frame.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        txt = tk.Text(frame, bg="#0f1626", fg=INK, relief="flat", wrap="word",
                      padx=12, pady=10, font=("Microsoft YaHei", 10),
                      insertbackground=INK)
        sb = tk.Scrollbar(frame, command=txt.yview, bg=PANEL)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)

        txt.tag_configure("h", foreground="#39e7ff", font=("Microsoft YaHei", 11, "bold"),
                          spacing1=10, spacing3=4)
        txt.tag_configure("k", foreground="#ffd166", font=("Consolas", 10, "bold"))
        txt.tag_configure("d", foreground="#c8d0dd")

        for title, rows in self.HELP_SECTIONS:
            txt.insert("end", title + "\n", "h")
            for k, d in rows:
                txt.insert("end", "  " + k, "k")
                txt.insert("end", "\n      " + d + "\n", "d")
            txt.insert("end", "\n")
        txt.configure(state="disabled")

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(side="bottom", fill="x", padx=16, pady=10)
        tk.Button(bar, text="关闭 (Esc)", command=win.destroy, bg="#0d3b52", fg="#d8fbff",
                  relief="flat", pady=8).pack(side="right", fill="x", expand=True)
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<F1>", lambda e: win.destroy())
        win.focus_set()
