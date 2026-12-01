"""PSD / PSB 读写模块

读取：psd-tools（纯 Python，快；同一套 API 同时支持 PSD 与 PSB）
写入：PhotoshopAPI（C++，按扩展名自动写 PSD 或 PSB，支持真实图层与图层组）

PSB 是 Photoshop 的“大文档格式”（Large Document Format）：
    · 尺寸上限 30 万像素（PSD 是 3 万）
    · 文件头 version=2（PSD 为 1），其余图层结构与 PSD 基本一致
psd-tools 会依据文件头自动识别，调用方无需区分 —— 见 probe_psd() 可查询实际类型。
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None


def alloc_budget():
    """psd-tools 的单次分配预算。

    默认 "unlimited"：psd-tools 会按“整幅画布 × 4 通道”估算峰值，
    43200×21600 就被算成 14GB，直接把合法的超大 PSD 拒之门外。
    我们只按图层 bbox 解码（稀疏），所以放开这个上限；
    想回到保守行为可设环境变量 ANABEL_PSD_MAX_ALLOC=4294967296。
    """
    raw = os.environ.get("ANABEL_PSD_MAX_ALLOC", "unlimited").strip()
    if not raw or raw.lower() in ("unlimited", "none", "0"):
        return "unlimited"
    try:
        return int(float(raw))
    except Exception:
        return "unlimited"


def _open_psd(path):
    """统一入口：带上分配预算，兼容老版本 psd-tools 没有该参数的情况。"""
    from psd_tools import PSDImage

    budget = alloc_budget()
    try:
        return PSDImage.open(path, max_alloc_bytes=budget)
    except TypeError:
        return PSDImage.open(path)
    except Exception:
        # 预算仍不足（例如真的太大）时，退一步用 unlimited 再试一次
        if budget != "unlimited":
            return PSDImage.open(path, max_alloc_bytes="unlimited")
        raise


def psd_available():
    try:
        import psd_tools  # noqa: F401
        return True, True
    except Exception:
        pass
    try:
        import photoshopapi  # noqa: F401
    except Exception:
        return False, False
    return False, True


def _clean_name(v):
    if not v:
        return ""
    return str(v).replace("\x00", "").strip()


def probe_psd(path):
    """读取文件头，返回文档类型与基本信息（不解析图层像素）。

    returns: {"kind": "PSB"/"PSD", "version": 1|2, "width", "height",
              "channels", "depth", "layer_count"}
    """
    from psd_tools import PSDImage

    info = {"kind": "PSD", "version": 1, "width": 0, "height": 0,
            "channels": 0, "depth": 8, "layer_count": 0}
    psd = _open_psd(path)
    try:
        version = int(getattr(psd, "version", 1) or 1)
    except Exception:
        version = 1
    info["version"] = version
    info["kind"] = "PSB" if version >= 2 else "PSD"
    try:
        info["width"], info["height"] = psd.size
    except Exception:
        pass
    for attr, key in (("channels", "channels"), ("depth", "depth")):
        try:
            info[key] = int(getattr(psd, attr))
        except Exception:
            pass
    try:
        n = 0
        for layer in psd.descendants():
            if getattr(layer, "kind", "") == "group":
                continue
            n += 1
        info["layer_count"] = n
    except Exception:
        pass
    return info


def read_psd(path, max_side=6000, only_visible=False, max_layers=0,
             progress=None, should_stop=None):
    """读取 PSD，返回 (doc_w, doc_h, layers)。

    layers: [{'name','img'(RGBA),'offset','visible','opacity','group'}]
    """
    from psd_tools import PSDImage

    psd = _open_psd(path)
    W, H = psd.size
    scale = 1.0
    if max_side and max(W, H) > max_side:
        scale = max_side / float(max(W, H))

    items = []

    def walk(container, group):
        for layer in container:
            if layer.kind == "group":
                walk(layer, _clean_name(layer.name) or group or "组")
            else:
                items.append((layer, group))

    walk(psd, None)

    if only_visible:
        items = [(l, g) for (l, g) in items if l.visible]
    if max_layers and len(items) > max_layers:
        items = items[:max_layers]

    total = len(items)
    out = []
    for i, (layer, group) in enumerate(items):
        if should_stop is not None and should_stop():
            return None
        if progress is not None:
            progress(i, total, layer.name or "")
        bbox = layer.bbox
        try:
            img = layer.topil()
        except Exception:
            img = None
        if img is None:
            continue
        img = img.convert("RGBA")
        w = max(0, bbox[2] - bbox[0])
        h = max(0, bbox[3] - bbox[1])
        if w <= 0 or h <= 0:
            continue
        if img.size != (w, h):
            img = img.resize((max(1, w), max(1, h)), Image.NEAREST)
        if scale != 1.0:
            img = img.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                             Image.LANCZOS)
        out.append({
            "name": _clean_name(layer.name) or ("图层 %d" % (i + 1)),
            "img": img,
            "offset": (int(round(bbox[0] * scale)), int(round(bbox[1] * scale))),
            "visible": bool(layer.visible),
            "opacity": float(getattr(layer, "opacity", 255)) / 255.0,
            "group": (_clean_name(group) or None),
        })
    if progress is not None:
        progress(total, total, "完成")
    return (max(1, int(round(W * scale))), max(1, int(round(H * scale))), out)


def write_psd(path, doc_w, doc_h, layers):
    """把图层写成 PSD（保留名称/可见性/不透明度/偏移/图层组）。

    layers: 与 read_psd 输出同结构（img 为 RGBA PIL 图）
    """
    import photoshopapi as psapi

    doc = psapi.LayeredFile_8bit(psapi.enum.ColorMode.rgb, int(doc_w), int(doc_h))
    groups = {}
    for item in reversed(list(layers)):
        img = item["img"]
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        w, h = img.size
        if w <= 0 or h <= 0:
            continue
        data = np.asarray(img, dtype=np.uint8).transpose(2, 0, 1)   # (4, h, w)
        ox, oy = item.get("offset", (0, 0))
        pos_x = ox + w / 2.0
        pos_y = oy + h / 2.0
        name = (item.get("name") or "图层")[:200]
        layer = psapi.ImageLayer_8bit(
            np.ascontiguousarray(data), name,
            width=w, height=h, pos_x=float(pos_x), pos_y=float(pos_y),
            opacity=float(item.get("opacity", 1.0)),
            is_visible=bool(item.get("visible", True)),
        )
        grp = item.get("group")
        if grp:
            g = groups.get(grp)
            if g is None:
                g = psapi.GroupLayer_8bit(str(grp)[:200])
                groups[grp] = g
                doc.add_layer(g)
            g.add_layer(doc, layer)
        else:
            doc.add_layer(layer)
    psapi.LayeredFile_8bit.write(doc, path)
    return True

def scan_psd(path, max_side=6000, only_visible=False, max_layers=0):
    """只扫描结构、不解码像素（秒开）。

    返回 (doc_w, doc_h, items)，item 里带 loader 闭包，调用时才解码该层像素。
    """
    from psd_tools import PSDImage

    psd = _open_psd(path)
    W, H = psd.size
    scale = 1.0
    if max_side and max(W, H) > max_side:
        scale = max_side / float(max(W, H))

    items = []

    def walk(container, group):
        for layer in container:
            if layer.kind == "group":
                walk(layer, _clean_name(layer.name) or group or "组")
            else:
                items.append((layer, group))

    walk(psd, None)

    if only_visible:
        items = [(l, g) for (l, g) in items if l.visible]
    if max_layers and len(items) > max_layers:
        items = items[:max_layers]

    out = []
    for i, (layer, group) in enumerate(items):
        bbox = layer.bbox
        w = max(0, bbox[2] - bbox[0])
        h = max(0, bbox[3] - bbox[1])
        if w <= 0 or h <= 0:
            continue
        tw = max(1, int(round(w * scale)))
        th = max(1, int(round(h * scale)))

        def make_loader(layer=layer, tw=tw, th=th, w=w, h=h, scale=scale):
            def load(extra=1.0):
                img = layer.topil()
                if img is None:
                    return None
                img = img.convert("RGBA")
                if img.size != (w, h):
                    img = img.resize((w, h), Image.NEAREST)
                tw2 = max(1, int(round(tw * extra)))
                th2 = max(1, int(round(th * extra)))
                if img.size != (tw2, th2):
                    img = img.resize((tw2, th2), Image.LANCZOS)
                return img
            return load

        out.append({
            "name": _clean_name(layer.name) or ("图层 %d" % (i + 1)),
            "size": (tw, th),
            "offset": (int(round(bbox[0] * scale)), int(round(bbox[1] * scale))),
            "visible": bool(layer.visible),
            "opacity": float(getattr(layer, "opacity", 255)) / 255.0,
            "group": (_clean_name(group) or None),
            "loader": make_loader(),
        })
    return (max(1, int(round(W * scale))), max(1, int(round(H * scale))), out)

