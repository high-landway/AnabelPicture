import os, sys
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image, ImageDraw
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

class E: pass
def ev(x, y):
    e = E(); e.x = x; e.y = y; e.button = 1; e.state = 0; e.delta = 0
    e.x_root = e.y_root = 0
    return e

app = m.MapEditor(); app.update()

def make_doc():
    img = Image.new("RGBA", (400, 300), (240, 235, 220, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 400, 300], fill=(240, 235, 220, 255))
    d.rectangle([150, 100, 250, 200], fill=(200, 40, 40, 255))   # 红色方块
    app.doc_w, app.doc_h = 400, 300
    app.layers = [m.Layer("底", img)]
    app.active = 0
    app.refresh_layers()
    app.zoom, app.ox, app.oy = 1.0, 0, 0

# 1) 有独立尺寸属性与滑块
check("存在 cerase_size", hasattr(app, "cerase_size"), str(getattr(app, "cerase_size", None)))
app.set_tool("color_erase")
app.update()
scales = []
def collect(w):
    for c in w.winfo_children():
        try:
            if c.winfo_class() == "Scale":
                scales.append(c)
        except Exception:
            pass
        collect(c)
collect(app.opt_frames["color_erase"])
check("色擦面板有 2 个滑块(大小/容差)", len(scales) >= 2, "滑块数 %d" % len(scales))

# 2) 小尺寸擦除范围小
make_doc()
app.color = "#C82828"; app.color_tol = 40
app.cerase_size = 20
app.brush = 300          # 画笔尺寸应被忽略
app.on_press(ev(200, 150)); app.on_release(ev(200, 150))
a = np.asarray(app.layers[0].img)
erased_small = int((a[:, :, 3] < 10).sum())

# 3) 大尺寸擦除范围大
make_doc()
app.cerase_size = 120
app.on_press(ev(200, 150)); app.on_release(ev(200, 150))
a2 = np.asarray(app.layers[0].img)
erased_big = int((a2[:, :, 3] < 10).sum())

check("小尺寸擦除面积", erased_small > 0, str(erased_small))
check("大尺寸擦除面积更大", erased_big > erased_small * 4,
      "小 %d / 大 %d" % (erased_small, erased_big))
check("画笔尺寸不影响色擦", erased_small < 2000, "brush=300 但只擦了 %d" % erased_small)

# 4) 不改画笔尺寸
check("color_erase 不改 self.brush", app.brush == 300, str(app.brush))

# 5) 撤销
app.undo(); app.update()
a3 = np.asarray(app.layers[0].img)
check("色擦可撤销", int((a3[:, :, 3] < 10).sum()) == 0)

# 6) 容差仍独立
app.cerase_size = 40
app.color_tol = 0
make_doc()
app.on_press(ev(200, 150)); app.on_release(ev(200, 150))
a4 = np.asarray(app.layers[0].img)
erased_tol0 = int((a4[:, :, 3] < 10).sum())
check("容差 0 时仍能擦纯色区", erased_tol0 > 0, str(erased_tol0))

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
