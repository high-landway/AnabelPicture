import os, sys, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

class E: pass
def ev(x, y, state=0):
    e = E(); e.x = x; e.y = y; e.button = 1; e.state = state; e.delta = 0
    e.x_root = 0; e.y_root = 0
    return e

app = m.MapEditor(); app.update()
base = Image.new("RGBA", (400, 300), (240, 235, 220, 255))
red = Image.new("RGBA", (80, 60), (200, 40, 40, 255))
app.doc_w, app.doc_h = 400, 300
app.layers = [m.Layer("底", base, (0, 0)), m.Layer("红块", red, (100, 100))]
app.active = 1
app.refresh_layers()
app.zoom, app.ox, app.oy = 1.0, 0, 0

# 1) 工具存在
check("缩放层按钮", "scale_layer" in app.tool_btns, str(sorted(app.tool_btns)))
app.set_tool("scale_layer")

# 2) 拖动缩放（以中心为准）
cx, cy = 100 + 40, 100 + 30      # 中心
app.on_press(ev(120, 120))
app.on_drag(ev(160, 100))        # dx=40 dy=-20 -> f = 1 + 60/200 = 1.3
app.on_release(ev(160, 100))
w, h = app.layers[1].img.size
check("拖动放大了图层", w > 80 and h > 60, "%dx%d" % (w, h))
nx, ny = app.layers[1].offset
ncx, ncy = nx + w / 2.0, ny + h / 2.0
check("中心保持不动", abs(ncx - cx) <= 1.5 and abs(ncy - cy) <= 1.5,
      "中心 %.1f,%.1f 原 %d,%d" % (ncx, ncy, cx, cy))

# 3) 撤销
app.undo(); app.update()
check("缩放可撤销", app.layers[1].img.size == (80, 60) and app.layers[1].offset == (100, 100),
      "%s %s" % (app.layers[1].img.size, app.layers[1].offset))

# 4) 数值缩放：保持中心
app.apply_layer_size(app.layers[1], 160, 120, anchor="center")
check("数值缩放尺寸", app.layers[1].img.size == (160, 120), str(app.layers[1].img.size))
check("中心锚点偏移", app.layers[1].offset == (100 - 40, 100 - 30), str(app.layers[1].offset))
app.undo(); app.update()

# 5) 数值缩放：保持左上角
app.apply_layer_size(app.layers[1], 40, 30, anchor="topleft")
check("左上角锚点偏移", app.layers[1].offset == (100, 100), str(app.layers[1].offset))
check("缩小后尺寸", app.layers[1].img.size == (40, 30))
app.undo(); app.update()

# 6) 蒙版跟随缩放
app.layers[1].mask = Image.new("L", (80, 60), 255)
app.apply_layer_size(app.layers[1], 80, 60, anchor="center")   # 同尺寸 -> 不变
app.apply_layer_size(app.layers[1], 160, 120, anchor="center")
check("蒙版随缩放", app.layers[1].mask.size == (160, 120), str(app.layers[1].mask.size))
app.undo(); app.update()
app.layers[1].mask = None

# 7) 画布合成反映新尺寸
app.apply_layer_size(app.layers[1], 200, 150, anchor="topleft")
flat = np.asarray(app.flatten())
check("合成覆盖变大", tuple(flat[110, 290, :3]) == (200, 40, 40), str(flat[110, 290, :3]))
check("原尺寸外仍为底图", tuple(flat[110, 310, :3]) == (240, 235, 220), str(flat[110, 310, :3]))
app.undo(); app.update()

# 8) 对话框
app.layer_size_dialog(); app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
check("图层大小对话框", len(tops) >= 1)
if tops:
    dlg = tops[-1]
    labels = []
    def collect(w):
        for c in w.winfo_children():
            try:
                if isinstance(c, tk.Button):
                    labels.append(c.cget("text"))
            except Exception:
                pass
            collect(c)
    collect(dlg)
    check("含比例快捷按钮", "200%" in labels, str(labels[:8]))
    for t in tops:
        t.destroy()

# 9) 右键菜单含「图层大小…」
menu_labels = []
orig = tk.Menu.tk_popup
def fake(self, *a, **k):
    try:
        n = self.index("end")
    except Exception:
        n = -1
    for i in range(n + 1):
        try:
            menu_labels.append(self.entrycget(i, "label"))
        except Exception:
            pass
tk.Menu.tk_popup = fake
app.on_layer_right_click(ev(5, 20))
tk.Menu.tk_popup = orig
check("右键含图层大小", "图层大小…" in menu_labels, str(menu_labels[:6]))
for w in [x for x in app.winfo_children() if isinstance(x, tk.Toplevel)]:
    w.destroy()

# 10) 帮助包含两项
app.show_help(); app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
def find_text(w):
    for c in w.winfo_children():
        if isinstance(c, tk.Text):
            return c
        r = find_text(c)
        if r:
            return r
    return None
content = find_text(tops[-1]).get("1.0", "end") if tops else ""
check("帮助含缩放层", "缩放层" in content)
check("帮助含图层大小", "图层大小" in content)
for t in tops:
    t.destroy()
app.destroy()

print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
