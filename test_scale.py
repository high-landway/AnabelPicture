"""低分辨率图层（PSD 渐进解码产物）的显示与导出比例测试

Layer.scale = 图层图像像素 / 文档像素。PSD 大图会先解到 1/8、1/4…
这些图层在渲染、flatten、分块导出时都必须按 scale 折算，否则会缩在左上角、其余透明（看起来全黑）。
"""
import os
import sys
import io
import json
import zipfile
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_scale_")

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m
import psd_io

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


app = m.MapEditor()
app.update()

W, H = 800, 600
full = Image.new("RGBA", (W, H), (220, 40, 40, 255))
d = ImageDraw.Draw(full)
d.rectangle([W // 2, 0, W, H // 2], fill=(40, 200, 40, 255))
d.rectangle([0, H // 2, W // 2, H], fill=(40, 40, 200, 255))

# 模拟 PSD 渐进解码：图像只有 1/4 大小，scale=0.25
low = full.resize((W // 4, H // 4), Image.BILINEAR)
app.doc_w, app.doc_h = W, H
L = m.Layer("底", low)
L.scale = 0.25
app.layers = [L]
app.active = 0
app.refresh_layers()

# ---------- 1) 显示：1:1 时四象限颜色要正确 ----------
app.zoom = 1.0
app.ox, app.oy = 0.0, 0.0
app.redraw()
app.update()
out = app.compose(*app.canvas_size())
a = np.asarray(out.convert("RGB"))
vw, vh = app.canvas_size()
# 取样点必须落在窗口可见范围内（CI 上窗口可能只有 600 像素宽）
samples = [(min(100, vw - 2), min(100, vh - 2)),
           (min(W - 10, vw - 2), min(100, vh - 2)),
           (min(100, vw - 2), min(H - 10, vh - 2))]
bad = []
checked = 0
for (x, y) in samples:
    if not (0 <= x < a.shape[1] and 0 <= y < a.shape[0]):
        continue
    want = tuple(int(v) for v in np.asarray(full)[y, x, :3])
    got = tuple(int(v) for v in a[y, x])
    checked += 1
    if any(abs(g - w) > 12 for g, w in zip(got, want)):
        bad.append("(%d,%d) 期望%s 实际%s" % (x, y, want, got))
check("低分辨率图层 1:1 显示位置正确", checked >= 3 and not bad,
      ("; ".join(bad) if bad else "取样 %d 点，颜色与源图一致" % checked))

# ---------- 2) 缩小显示（走 mip）也要正确 ----------
app.zoom = 0.3
app.ox, app.oy = 0.0, 0.0
app.redraw()
app.update()
out2 = app.compose(*app.canvas_size())
a2 = np.asarray(out2.convert("RGB"))
h2, w2, _ = a2.shape
sx, sy = int(700 * 0.3), int(100 * 0.3)
got2 = tuple(int(v) for v in a2[sy, sx]) if (0 <= sx < w2 and 0 <= sy < h2) else None
check("低分辨率图层缩小显示正确", got2 is not None and abs(got2[1] - 200) <= 20,
      "zoom 0.3 取样 %s" % (got2,))

# ---------- 3) flatten 正确 ----------
flat = app.flatten()
fa = np.asarray(flat.convert("RGB"))
bad3 = []
for (x, y) in samples:
    want = tuple(int(v) for v in np.asarray(full)[y, x, :3])
    got = tuple(int(v) for v in fa[y, x])
    if any(abs(g - w) > 12 for g, w in zip(got, want)):
        bad3.append("(%d,%d) 期望%s 实际%s" % (x, y, want, got))
check("flatten 按 scale 还原", not bad3, "; ".join(bad3) if bad3 else "取样点颜色与源图一致")

# ---------- 4) 分块导出：每块都不能是黑的 ----------
L2 = m.Layer("底", low)          # 重新造一份，flatten 可能已把它升级
L2.scale = 0.25
app.layers = [L2]
app.active = 0
app.refresh_layers()

out_zip = os.path.join(_TMP, "tiles.zip")
app.export_tiles_psd(out_zip, 2, 2)
blacks = []
with zipfile.ZipFile(out_zip) as z:
    mani = json.loads(z.read("manifest.json"))
    for t in mani["tiles"]:
        p = os.path.join(_TMP, os.path.basename(t["file"]))
        with open(p, "wb") as f:
            f.write(z.read(t["file"]))
        dw, dh, items = psd_io.scan_psd(p, max_side=0)
        img = items[0]["loader"](1.0) if items else None
        mean = np.asarray(img.convert("RGB")).reshape(-1, 3).mean(axis=0) if img else None
        if mean is None or mean.max() < 30:
            blacks.append("%s 平均色=%s" % (t["file"], None if mean is None else mean.round(1)))
        os.remove(p)
check("分块导出的块不是黑的", not blacks, "; ".join(blacks) if blacks else "4 块都有内容")

app.destroy()
import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
