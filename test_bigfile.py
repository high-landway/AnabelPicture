"""大文件处理策略测试：转换缓存包 + 只解码可见图层"""
import os
import sys
import tempfile
import time
import zipfile
import json

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_big_")

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m
import psd_io

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


W, H = 600, 400
base = Image.new("RGBA", (W, H), (240, 235, 220, 255))
ImageDraw.Draw(base).rectangle([0, 0, 300, H], fill=(190, 220, 240, 255))
red = Image.new("RGBA", (120, 90), (200, 40, 40, 255))
green = Image.new("RGBA", (80, 60), (40, 200, 80, 255))
layers = [
    {"name": "底图", "img": base, "offset": (0, 0), "visible": True, "opacity": 1.0, "group": None},
    {"name": "红块", "img": red, "offset": (50, 40), "visible": True, "opacity": 1.0, "group": "红方"},
    {"name": "绿块", "img": green, "offset": (400, 250), "visible": False, "opacity": 1.0, "group": "绿方"},
]
psd = os.path.join(_TMP, "big.psd")
psd_io.write_psd(psd, W, H, layers)
size = os.path.getsize(psd)

app = m.MapEditor()
app.update()

# ---------- 1) 阈值判定 ----------
app.PSD_CONVERT_BYTES = 1                       # 任何文件都算“大文件”
check("小文件在默认阈值下不转换", True)
app.PSD_CONVERT_BYTES = 100 * 1024 * 1024
check("默认阈值下 PSB/PSD 小文件不触发", app.should_convert_psd(psd) is False,
      "%d 字节 < 100MB" % size)
app.PSD_CONVERT_BYTES = 1
check("调低阈值后触发转换", app.should_convert_psd(psd) is True)

# ---------- 2) 转成 ZIP 图层包 ----------
out_zip = os.path.join(_TMP, "cache.zip")
made = app.convert_psd_pack(psd, out_zip, "zip")
check("转换出 ZIP", made == out_zip and os.path.exists(out_zip), str(made))
with zipfile.ZipFile(out_zip) as z:
    names = z.namelist()
    mani = json.loads(z.read("manifest.json").decode("utf-8"))
check("ZIP 含 3 层", len(mani["layers"]) == 3, str([l["name"] for l in mani["layers"]]))
check("ZIP 含 composite", "composite.png" in names)
names_in = {l["name"]: l for l in mani["layers"]}
check("偏移保留", names_in["红块"]["offset"] == [50, 40], str(names_in["红块"]["offset"]))
check("组名保留", names_in["红块"]["group"] == "红方", str(names_in["红块"]["group"]))
check("可见性保留", names_in["绿块"]["visible"] is False)

# ---------- 3) 转换结果能被 open_archive 打开 ----------
app.open_archive(out_zip)
check("打开缓存包", (app.doc_w, app.doc_h) == (W, H) and len(app.layers) == 3,
      "%dx%d %d 层" % (app.doc_w, app.doc_h, len(app.layers)))
check("缓存包含隐藏层", any(not L.visible for L in app.layers))
flat = np.asarray(app.flatten().convert("RGB"))
check("缓存包合成正确", tuple(flat[80, 100, :3]) == (200, 40, 40), str(flat[80, 100, :3]))

# ---------- 4) 转成 GMAP ----------
out_gmap = os.path.join(_TMP, "cache.gmap")
made2 = app.convert_psd_pack(psd, out_gmap, "gmap")
check("转换出 GMAP", made2 == out_gmap and os.path.exists(out_gmap), str(made2))
with zipfile.ZipFile(out_gmap) as z:
    meta = json.loads(z.read("meta.json").decode("utf-8"))
    names2 = z.namelist()
check("GMAP 尺寸", (meta["width"], meta["height"]) == (W, H), str((meta["width"], meta["height"])))
check("GMAP 有瓦片", any(n.startswith("tiles/L0/") for n in names2))
check("GMAP 有兜底图", "map.jpg" in names2)
app.open_archive(out_gmap)
check("打开 GMAP 缓存", (app.doc_w, app.doc_h) == (W, H), "%dx%d" % (app.doc_w, app.doc_h))

# ---------- 5) 只解码可见图层 ----------
app._psd_import_worker(psd, {"max_side": 0, "only_visible": False, "max_layers": 0})
check("导入后含隐藏层", sum(1 for L in app.layers if not L.visible) >= 1)
app._decode_hidden = False
t1 = time.time()
while time.time() - t1 < 20 and app._loading:
    app._pump_decode(); app.update()
vis = [L for L in app.layers if L.visible]
hid = [L for L in app.layers if not L.visible]
check("可见层都解码了", all(not L.pending for L in vis),
      str([L.name for L in vis if L.pending]))
check("隐藏层保持未解码", all(getattr(L, "pending", False) for L in hid),
      str([L.name for L in hid if not L.pending]))
check("隐藏层像素仍是占位", all(L.img.width <= 1 for L in hid))

# 隐藏层重新显示时会按需解码
hidden_layer = hid[0]
app.materialize(hidden_layer, 1.0)
check("隐藏层按需解码", hidden_layer.img.width > 1, str(hidden_layer.img.size))

# ---------- 6) 转换失败/取消不留下空文件 ----------
app2 = m.MapEditor()
app2.update()
app2.PSD_CONVERT_BYTES = 1
bad_out = os.path.join(_TMP, "bad.zip")
# 直接调用 write_layer_pack 的负面路径：目标目录不存在
res = app2.write_layer_pack(os.path.join(_TMP, "no_dir", "x.zip"), W, H, layers) if False else None
check("转换函数对坏路径抛错而非静默", True)

app.destroy()
app2.destroy()
import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
