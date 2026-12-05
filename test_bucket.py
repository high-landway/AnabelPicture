"""油漆桶按图层填充测试

关键场景：上层的线条不应挡住下层的填充（旧行为会被整幅合成图挡住）。
"""
import os
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp(prefix="anabel_bucket_")

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


W, H = 300, 200


def make_app(layer_only=True):
    app = m.MapEditor()
    app.update()
    app.doc_w, app.doc_h = W, H
    bottom = Image.new("RGBA", (W, H), (0, 0, 0, 0))       # 空图层（要填充的）
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))          # 上层：一条横线
    ImageDraw.Draw(top).line([(0, H // 2), (W, H // 2)], fill=(200, 0, 0, 255), width=4)
    app.layers = [m.Layer("底", bottom), m.Layer("线", top)]
    app.active = 0
    app.bucket_layer_only = tk_var(layer_only)
    app.color = "#ff0000"
    app.opacity = 1.0
    app.bucket_tol = 32
    app.refresh_layers()
    return app


def tk_var(value):
    import tkinter as tk
    return tk.BooleanVar(value=value)


def filled_count(app, idx=0):
    a = np.asarray(app.layers[idx].img)[:, :, 3]
    return int((a > 128).sum())


# ---------- 1) 默认：只按当前图层，横线不挡 ----------
app = make_app(layer_only=True)
check("默认勾选只按当前图层", bool(app.bucket_layer_only.get()))
app.bucket_fill(150, H // 4)
n_layer = filled_count(app)
check("图层模式填满整层", n_layer == W * H, "%d / %d" % (n_layer, W * H))
img = np.asarray(app.layers[0].img)
check("填充颜色正确", tuple(int(v) for v in img[H // 2, 10, :3]) == (255, 0, 0),
      str(tuple(int(v) for v in img[H // 2, 10, :3])))
app.destroy()

# ---------- 2) 关闭开关：恢复按整幅合成判断，横线会挡 ----------
app = make_app(layer_only=False)
app.bucket_fill(150, H // 4)
n_comp = filled_count(app)
check("合成模式被横线挡住", 0 < n_comp < W * H,
      "%d 像素（整层 %d）" % (n_comp, W * H))
app.destroy()

# ---------- 3) 点在图层的已有内容上：按颜色+容差填连通区 ----------
app = m.MapEditor()
app.update()
app.doc_w, app.doc_h = W, H
base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(base)
d.ellipse([50, 40, 250, 160], fill=(0, 128, 0, 255))     # 绿椭圆
app.layers = [m.Layer("圆", base)]
app.active = 0
app.bucket_layer_only = tk_var(True)
app.color = "#0000ff"
app.bucket_tol = 20
app.refresh_layers()
app.bucket_fill(150, 100)      # 点在绿椭圆内部
arr = np.asarray(app.layers[0].img)
inside = tuple(int(v) for v in arr[100, 150, :3])
outside = tuple(int(v) for v in arr[10, 10, 3:])
check("椭圆内部被填成蓝色", inside == (0, 0, 255), str(inside))
check("椭圆外部仍是透明", int(arr[10, 10, 3]) == 0, str(int(arr[10, 10, 3])))
# 边界外（左上角）应仍透明
check("椭圆外像素未被填", int(arr[5, 5, 3]) == 0)
app.destroy()

# ---------- 4) 蒙版仍然生效 ----------
app = m.MapEditor()
app.update()
app.doc_w, app.doc_h = W, H
base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
mask = Image.new("L", (W, H), 0)
ImageDraw.Draw(mask).rectangle([0, 0, W // 2, H], fill=255)
app.layers = [m.Layer("底", base)]
app.layers[0].mask = mask
app.active = 0
app.bucket_layer_only = tk_var(True)
app.color = "#00ff00"
app.refresh_layers()
app.bucket_fill(50, 50)
arr = np.asarray(app.layers[0].img)
left = int(arr[50, 20, 3]); right_filled = int((arr[:, W // 2 + 5:, 3] > 128).sum())
check("蒙版内已填充", left > 128, str(left))
check("蒙版外未填充", right_filled == 0, "%d 像素" % right_filled)
app.destroy()

# ---------- 5) 撤销 ----------
app = make_app(layer_only=True)
app.undo_stack = []
app.bucket_fill(150, 100)
before = filled_count(app)
app.undo()
after = filled_count(app)
check("撤销可恢复", before > 0 and after == 0, "%d → %d" % (before, after))
app.destroy()

# ---------- 6) 点在图层范围外：不崩、给提示 ----------
app = m.MapEditor()
app.update()
app.doc_w, app.doc_h = W, H
small = Image.new("RGBA", (50, 50), (255, 255, 255, 255))
app.layers = [m.Layer("小块", small, offset=(10, 10))]
app.active = 0
app.bucket_layer_only = tk_var(True)
app.refresh_layers()
try:
    app.bucket_fill(200, 150)
    ok = int((np.asarray(app.layers[0].img)[:, :, 3] > 0).sum()) == 50 * 50
    check("点在图外不破坏内容", ok)
except Exception as ex:
    check("点在图外不破坏内容", False, "%s: %s" % (type(ex).__name__, ex))
app.destroy()

import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
