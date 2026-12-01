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
    e = E(); e.x = x; e.y = y; e.button = 1; return e

app = m.MapEditor(); app.update()

# 白底 + 红块 + 蓝色细线
img = Image.new("RGBA", (400, 300), (255, 255, 255, 255))
d = ImageDraw.Draw(img)
d.rectangle([50, 50, 200, 200], fill=(220, 30, 30, 255))
d.line([(250, 20), (250, 280)], fill=(40, 90, 200, 255), width=3)
app.doc_w, app.doc_h = 400, 300
app.layers = [m.Layer("测试", img)]
app.active = 0
app.refresh_layers()
app.zoom, app.ox, app.oy = 1.0, 0, 0

# 1) 白色转透明（当前图层）
n = app.do_color_to_alpha((255, 255, 255), 24, "active", 0)
a = np.asarray(app.layers[0].img)
check("白色变透明", int(a[10, 10, 3]) == 0, "alpha=%d" % int(a[10, 10, 3]))
check("红块保留", tuple(a[120, 120, :3]) == (220, 30, 30) and int(a[120, 120, 3]) == 255)
check("蓝线保留", int(a[150, 250, 3]) == 255)
check("返回处理像素数", n > 90000, str(n))

# 2) 撤销
app.undo(); app.update()
a = np.asarray(app.layers[0].img)
check("撤销恢复", int(a[10, 10, 3]) == 255)

# 3) 红色转透明
n2 = app.do_color_to_alpha((220, 30, 30), 30, "active", 0)
a = np.asarray(app.layers[0].img)
check("红色变透明", int(a[120, 120, 3]) == 0, "alpha=%d" % int(a[120, 120, 3]))
check("白色未受影响", int(a[10, 10, 3]) == 255)
app.undo(); app.update()

# 4) 所有图层
img2 = Image.new("RGBA", (400, 300), (255, 255, 255, 255))
app.layers.append(m.Layer("第二层", img2))
app.active = 0
app.refresh_layers()
n3 = app.do_color_to_alpha((255, 255, 255), 20, "all", 0)
a0 = np.asarray(app.layers[0].img)
a1 = np.asarray(app.layers[1].img)
check("所有图层处理", int(a0[10, 10, 3]) == 0 and int(a1[10, 10, 3]) == 0)
app.undo(); app.update()

# 5) 仅选区
app.sel = (0, 0, 100, 100)
n4 = app.do_color_to_alpha((255, 255, 255), 20, "selection", 0)
a = np.asarray(app.layers[0].img)
check("选区外未处理", int(a[250, 300, 3]) == 255)
check("选区内处理", int(a[10, 10, 3]) == 0)
app.sel = None
app.undo(); app.update()

# 6) 羽化不报错且产生半透明
n5 = app.do_color_to_alpha((220, 30, 30), 40, "active", 4)
a = np.asarray(app.layers[0].img)
alphas = set(a[45:60, 45:60, 3].ravel().tolist())
check("羽化产生过渡", any(0 < v < 255 for v in alphas), str(sorted(alphas)[:5]))
app.undo(); app.update()

# 7) 对话框能打开
app.color_to_alpha_dialog(); app.update()
import tkinter as tk
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
check("对话框创建", len(tops) >= 1)
for t in tops:
    t.destroy()

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
