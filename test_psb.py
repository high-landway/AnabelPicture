"""PSD / PSB 读写测试

psd-tools 负责读（同一套 API 同时支持 PSD 与 PSB），PhotoshopAPI 负责写，
导出时按扩展名决定写 .psd 还是 .psb。
"""
import os
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_psb_")

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m
import psd_io

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


def build_layers(W, H):
    base = Image.new("RGBA", (W, H), (240, 235, 220, 255))
    ImageDraw.Draw(base).rectangle([0, 0, W // 2, H], fill=(190, 220, 240, 255))
    red = Image.new("RGBA", (120, 90), (200, 40, 40, 255))
    green = Image.new("RGBA", (80, 60), (40, 200, 80, 255))
    return [
        {"name": "底图", "img": base, "offset": (0, 0),
         "visible": True, "opacity": 1.0, "group": None},
        {"name": "红块", "img": red, "offset": (50, 40),
         "visible": True, "opacity": 0.8, "group": "测试组"},
        {"name": "绿块", "img": green, "offset": (250, 180),
         "visible": True, "opacity": 1.0, "group": "测试组"},
    ]


W, H = 400, 300
layers = build_layers(W, H)

# ---------- 1) 写 PSB ----------
psb = os.path.join(_TMP, "t.psb")
psd = os.path.join(_TMP, "t.psd")
t0 = time.time()
psd_io.write_psd(psb, W, H, layers)
t_psb = time.time() - t0
psd_io.write_psd(psd, W, H, layers)
check("写出 .psb", os.path.exists(psb) and os.path.getsize(psb) > 500, "%.2fs" % t_psb)
check("写出 .psd", os.path.exists(psd) and os.path.getsize(psd) > 500)

# ---------- 2) probe_psd 能识别类型 ----------
i_psb = psd_io.probe_psd(psb)
i_psd = psd_io.probe_psd(psd)
check("PSB 识别为 PSB", i_psb["kind"] == "PSB" and i_psb["version"] == 2, str(i_psb))
check("PSD 识别为 PSD", i_psd["kind"] == "PSD" and i_psd["version"] == 1, str(i_psd))
check("PSB 尺寸", (i_psb["width"], i_psb["height"]) == (W, H), str((i_psb["width"], i_psb["height"])))
check("PSB 层数", i_psb["layer_count"] == 3, str(i_psb["layer_count"]))

# ---------- 3) scan_psd / read_psd 都能读 PSB ----------
dw, dh, items = psd_io.scan_psd(psb, max_side=0)
check("scan_psd 读 PSB", (dw, dh) == (W, H) and len(items) == 3,
      "%dx%d %d 层" % (dw, dh, len(items)))
img0 = items[1]["loader"](1.0)
check("PSB 图层像素可解码", img0 is not None and img0.size == items[1]["size"],
      str(img0.size if img0 else None))
dw2, dh2, items2 = psd_io.read_psd(psb, max_side=0)
check("read_psd 读 PSB", (dw2, dh2) == (W, H) and len(items2) == 3)
check("PSB 组名保留", any(it["group"] == "测试组" for it in items2),
      str([it["group"] for it in items2]))

# ---------- 4) 编辑器里打开 PSB ----------
app = m.MapEditor()
app.update()
t0 = time.time()
app._psd_import_worker(psb, {"max_side": 0, "only_visible": False, "max_layers": 0})
t_open = time.time() - t0
check("编辑器载入 PSB", (app.doc_w, app.doc_h) == (W, H) and len(app.layers) == 3,
      "%dx%d %d 层 %.2fs" % (app.doc_w, app.doc_h, len(app.layers), t_open))
t1 = time.time()
while time.time() - t1 < 30 and app._loading:
    app._pump_decode(); app.update()
check("PSB 层可解码完成", not app._loading and all(not L.pending for L in app.layers))
flat = np.asarray(app.flatten().convert("RGB"))
px = tuple(int(v) for v in flat[80, 100, :3])
check("PSB 合成位置正确（红层 0.8 不透明度混合）",
      all(abs(a - b) <= 3 for a, b in zip(px, (198, 76, 80))), str(px))

# ---------- 5) 编辑器里导出 PSB ----------
out_psb = os.path.join(_TMP, "out.psb")
app.export_psd(out_psb)
check("编辑器导出 .psb", os.path.exists(out_psb) and os.path.getsize(out_psb) > 500)
info = psd_io.probe_psd(out_psb)
check("导出的确实是 PSB", info["kind"] == "PSB" and info["layer_count"] == 3, str(info))
check("记住 psb 扩展名", getattr(app, "_last_psd_ext", "") == ".psb", str(getattr(app, "_last_psd_ext", None)))

# ---------- 6) open_psd 对话框接受 psb ----------
src_path = os.path.join(_HERE, "anabel", "psd_ops.py")
src = open(src_path, encoding="utf-8").read()
check("打开对话框含 *.psb", "*.psb" in src and "PSD / PSB" in src)
files_src = open(os.path.join(_HERE, "anabel", "files.py"), encoding="utf-8").read()
check("导出对话框含 *.psb", "*.psb" in files_src)
check("帮助提到 PSB", "PSB" in files_src)

# ---------- 7) 普通 PSD 不受影响 ----------
app._psd_import_worker(psd, {"max_side": 0, "only_visible": False, "max_layers": 0})
check("PSD 仍可打开", (app.doc_w, app.doc_h) == (W, H) and len(app.layers) == 3)

app.destroy()
import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
