"""渲染性能回归：大图打开与逐帧重绘

断言的是“量级”而不是精确耗时：缓存生效后，重绘不应再对整幅原图重采样。
"""
import os
import sys
import time
import tempfile
import shutil

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_perf_")

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


def make_img(w, h):
    y, x = np.mgrid[0:h, 0:w]
    arr = np.stack([(x * 255 // max(1, w)), (y * 255 // max(1, h)),
                    ((x + y) * 255 // max(1, w + h))], -1).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


app = m.MapEditor()
app.update()

# ---------- 1) 大图（1200 万像素）逐帧耗时 ----------
img = make_img(4000, 3000)
app.doc_w, app.doc_h = img.size
app.layers = [m.Layer("底", img)]
app.active = 0
app.refresh_layers()

t0 = time.time()
app.fit_view()
app.update()
t_first = time.time() - t0

layer = app.layers[0]
levels = sorted(getattr(layer, "_mips", {}).keys())
check("首帧构建了 mipmap", len(levels) >= 1, "levels=%s" % levels)
check("首帧可接受（<2s）", t_first < 2.0, "%.2fs" % t_first)

t0 = time.time()
app.redraw()
t_second = time.time() - t0
check("缓存后单帧明显更快", t_second < 0.20,
      "首帧 %.2fs → 次帧 %.0f ms" % (t_first, t_second * 1000))

ids_before = {k: id(v) for k, v in layer._mips.items()}
app.redraw()
app.redraw()
ids_after = {k: id(v) for k, v in layer._mips.items()}
check("重绘复用同一批 mip 对象", ids_before == ids_after, "%d 层" % len(ids_after))

# ---------- 2) 1:1 查看不应回退到全图重采样 ----------
app.zoom = 1.0
t0 = time.time()
app.redraw()
t_11 = time.time() - t0
check("1:1 单帧够快（<0.3s）", t_11 < 0.3, "%.0f ms" % (t_11 * 1000))

# ---------- 3) prewarm_mips ----------
app.zoom = 0.1
layer._mips = {}
layer._mips_src = None
n = app.prewarm_mips()
check("prewarm 返回处理层数", n == 1, str(n))
check("prewarm 建好了层级", len(getattr(layer, "_mips", {})) >= 1,
      str(sorted(layer._mips.keys())))

# ---------- 4) 真实文件：打开链路（含解码 + 预热） ----------
paths = {}
img_small = make_img(3000, 2000)
img_small.save(os.path.join(_TMP, "t.png"), "PNG")
img_small.convert("RGB").save(os.path.join(_TMP, "t.jpg"), "JPEG", quality=90)
img_small.convert("RGB").save(os.path.join(_TMP, "t.bmp"), "BMP")
img_small.convert("RGB").save(os.path.join(_TMP, "t.webp"), "WEBP", quality=90)
img_small.convert("RGB").save(os.path.join(_TMP, "t.tif"), "TIFF")
img_small.convert("P", palette=Image.ADAPTIVE, colors=64).save(os.path.join(_TMP, "t.gif"), "GIF")
img_small.convert("P", palette=Image.ADAPTIVE, colors=64).save(os.path.join(_TMP, "t_pal.png"), "PNG")
img_small.convert("L").save(os.path.join(_TMP, "t_gray.png"), "PNG")
img_small.convert("CMYK").save(os.path.join(_TMP, "t_cmyk.jpg"), "JPEG", quality=90)
Image.fromarray((np.asarray(img_small)[:, :, 0].astype(np.uint16) * 257)).save(
    os.path.join(_TMP, "t16.png"), "PNG")

for fn in ("t.png", "t.jpg", "t.bmp", "t.webp", "t.tif", "t.gif",
           "t_pal.png", "t_gray.png", "t_cmyk.jpg", "t16.png"):
    p = os.path.join(_TMP, fn)
    t0 = time.time()
    im = Image.open(p).convert("RGBA")
    dt = time.time() - t0
    ok = im.size == (3000, 2000)
    check("可解码 " + fn, ok, "%dx%d %.2fs" % (im.size[0], im.size[1], dt))

# 走 open_map（把文件对话框换成固定路径）
orig_ask = m.MapEditor.ask_open
m.MapEditor.ask_open = lambda self, **kw: os.path.join(_TMP, "t.png")
try:
    t0 = time.time()
    app.open_map()
    t_open = time.time() - t0
    check("open_map 载入 PNG", (app.doc_w, app.doc_h) == (3000, 2000),
          "%dx%d" % (app.doc_w, app.doc_h))
    check("open_map 总耗时 < 3s", t_open < 3.0, "%.2fs" % t_open)
    check("大图打开后预热了 mip", len(getattr(app.layers[0], "_mips", {})) >= 1,
          str(sorted(getattr(app.layers[0], "_mips", {}).keys())))
    t0 = time.time()
    app.redraw()
    t_frame = time.time() - t0
    check("打开后单帧 < 0.2s", t_frame < 0.2, "%.0f ms" % (t_frame * 1000))
finally:
    m.MapEditor.ask_open = orig_ask

# ---------- 5) 缩放到极端小也不应崩 ----------
for z in (0.02, 0.05, 8.0):
    app.zoom = z
    try:
        app.redraw()
        ok = True
    except Exception as ex:
        ok = False
        print("     缩放 %.2f 报错: %s" % (z, ex))
    check("缩放 %.2f 可渲染" % z, ok)

app.destroy()
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
