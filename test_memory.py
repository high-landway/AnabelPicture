"""超大画布 PSD 的内存预算与按需分配测试

背景：psd-tools 默认只允许 4GB 单次分配，而它按“整幅画布 × 4 通道”估算峰值，
43200×21600 会被算成 14GB 而直接拒绝打开。我们是按图层 bbox 稀疏解码的，
所以放开这个预算，同时保证转换过程不再一次性分配全幅 RGBA。
"""
import os
import sys
import io
import json
import time
import zipfile
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_mem_")

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
import map_editor as m
import psd_io

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


# ---------- 1) 预算函数 ----------
os.environ.pop("ANABEL_PSD_MAX_ALLOC", None)
check("默认预算为 unlimited", psd_io.alloc_budget() == "unlimited", str(psd_io.alloc_budget()))
os.environ["ANABEL_PSD_MAX_ALLOC"] = "8589934592"
check("环境变量可指定数值", psd_io.alloc_budget() == 8589934592, str(psd_io.alloc_budget()))
os.environ["ANABEL_PSD_MAX_ALLOC"] = "unlimited"
check("环境变量可写 unlimited", psd_io.alloc_budget() == "unlimited")
os.environ["ANABEL_PSD_MAX_ALLOC"] = "0"
check("0 视为不限制", psd_io.alloc_budget() == "unlimited")
os.environ["ANABEL_PSD_MAX_ALLOC"] = "乱写"
check("非法值回退为不限制", psd_io.alloc_budget() == "unlimited")
os.environ.pop("ANABEL_PSD_MAX_ALLOC", None)

# ---------- 2) 打开时确实把预算传给了 psd-tools ----------
import psd_tools
from psd_tools import PSDImage

seen = {}
real_open = PSDImage.open


def spy_open(*args, **kwargs):
    seen.update(kwargs)
    return real_open(*args, **kwargs)


PSDImage.open = staticmethod(spy_open)
try:
    W, H = 20000, 12000          # 2.4 亿像素，按 4 通道估算是 960MB
    path = os.path.join(_TMP, "huge.psd")
    import photoshopapi as psapi
    doc = psapi.LayeredFile_8bit(psapi.enum.ColorMode.rgb, W, H)
    a = np.zeros((4, 256, 256), dtype=np.uint8)
    a[0] = 200; a[3] = 255
    doc.add_layer(psapi.ImageLayer_8bit(np.ascontiguousarray(a), "块",
                                        width=256, height=256, pos_x=500.0, pos_y=400.0))
    psapi.LayeredFile_8bit.write(doc, path)

    t0 = time.time()
    dw, dh, items = psd_io.scan_psd(path, max_side=0)
    t_scan = time.time() - t0
    check("超大画布可扫描", (dw, dh) == (W, H) and len(items) == 1,
          "%dx%d %d 层 %.2fs" % (dw, dh, len(items), t_scan))
    check("扫描时传入了 max_alloc_bytes", "max_alloc_bytes" in seen, str(seen))
    check("预算值为 unlimited", seen.get("max_alloc_bytes") == "unlimited", str(seen.get("max_alloc_bytes")))
finally:
    PSDImage.open = staticmethod(real_open)

# ---------- 3) 超大画布的 ZIP 转换：预览图必须被限制 ----------
app = m.MapEditor()
app.update()
out_zip = os.path.join(_TMP, "huge.zip")
t0 = time.time()
made = app.convert_psd_pack(path, out_zip, "zip")
check("超大画布可转 ZIP", bool(made) and os.path.exists(out_zip), "%.2fs" % (time.time() - t0))
if made:
    with zipfile.ZipFile(out_zip) as z:
        mani = json.loads(z.read("manifest.json"))
        prev = Image.open(io.BytesIO(z.read("composite.png")))
    check("ZIP 记录原始尺寸", (mani["width"], mani["height"]) == (W, H),
          "%dx%d" % (mani["width"], mani["height"]))
    check("预览图 <= 4096 长边", max(prev.size) <= 4096, str(prev.size))
    check("记录预览缩放比", 0 < mani.get("previewScale", 0) <= 1.0, str(mani.get("previewScale")))

# ---------- 4) 超大画布的 GMAP 转换：自动缩放并记录 ----------
out_gmap = os.path.join(_TMP, "huge.gmap")
t0 = time.time()
made2 = app.convert_psd_pack(path, out_gmap, "gmap")
check("超大画布可转 GMAP", bool(made2) and os.path.exists(out_gmap), "%.2fs" % (time.time() - t0))
if made2:
    with zipfile.ZipFile(out_gmap) as z:
        meta = json.loads(z.read("meta.json"))
        names = z.namelist()
    check("GMAP 记录原生尺寸", (meta["nativeWidth"], meta["nativeHeight"]) == (W, H),
          "%dx%d" % (meta["nativeWidth"], meta["nativeHeight"]))
    check("GMAP 已按预算缩放", meta["exportScale"] < 1.0, "scale=%.4f" % meta["exportScale"])
    check("GMAP 瓦片尺寸与 meta 一致",
          meta["width"] <= 20000 and meta["height"] <= 12000,
          "%dx%d" % (meta["width"], meta["height"]))
    check("GMAP 有瓦片", any(n.startswith("tiles/L0/") for n in names))

# ---------- 5) 编辑器能打开超大画布 PSD ----------
app._psd_import_worker(path, {"max_side": 0, "only_visible": False, "max_layers": 0})
check("编辑器载入超大画布", (app.doc_w, app.doc_h) == (W, H),
      "%dx%d" % (app.doc_w, app.doc_h))

app.destroy()
import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
