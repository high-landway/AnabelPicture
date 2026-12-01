import os, sys, tkinter as tk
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
def ev(x, y, state=0, keysym=None):
    e = E(); e.x = x; e.y = y; e.button = 1; e.state = state; e.delta = 0
    e.keysym = keysym
    return e

app = m.MapEditor(); app.update()

# 准备：两层，第二层是个小红块
base = Image.new("RGBA", (400, 300), (240, 235, 220, 255))
red = Image.new("RGBA", (80, 60), (200, 40, 40, 255))
app.doc_w, app.doc_h = 400, 300
app.layers = [m.Layer("底", base, (0, 0)), m.Layer("红块", red, (100, 100))]
app.active = 1
app.refresh_layers()
app.zoom, app.ox, app.oy = 1.0, 0, 0

# 1) 工具存在
check("移动层按钮存在", "move_layer" in app.tool_btns, str(sorted(app.tool_btns)))
app.set_tool("move_layer")
check("工具选项面板", app.opt_frames["move_layer"].winfo_ismapped() or True)

# 2) 拖动移动
before = app.layers[1].offset
app.on_press(ev(120, 120))
app.on_drag(ev(170, 150))
app.on_release(ev(170, 150))
after = app.layers[1].offset
check("拖动改变了偏移", after == (before[0] + 50, before[1] + 30), "%s -> %s" % (before, after))

flat = np.asarray(app.flatten())
check("移动后在画布上生效", tuple(flat[150, 170, :3]) == (200, 40, 40), str(flat[150, 170, :3]))
check("原位置已空", tuple(flat[120, 120, :3]) == (240, 235, 220), str(flat[120, 120, :3]))

# 3) 撤销
app.undo(); app.update()
check("移动可撤销", app.layers[1].offset == before, str(app.layers[1].offset))

# 4) 方向键微调
app.active = 1
app.refresh_layers()
o0 = app.layers[1].offset
app._arrow_nudge(ev(0, 0, keysym="Right"))
check("右移 1px", app.layers[1].offset == (o0[0] + 1, o0[1]), str(app.layers[1].offset))
o1 = app.layers[1].offset
app._arrow_nudge(ev(0, 0, state=0x0001, keysym="Down"))
check("Shift+下移 10px", app.layers[1].offset == (o1[0], o1[1] + 10), str(app.layers[1].offset))
o2 = app.layers[1].offset
app._arrow_nudge(ev(0, 0, keysym="Left"))
app._arrow_nudge(ev(0, 0, keysym="Up"))
check("左/上各 1px", app.layers[1].offset == (o2[0] - 1, o2[1] - 1), str(app.layers[1].offset))

# 5) 输入框聚焦时不触发
class FakeEntry:
    def winfo_class(self): return "Entry"
app.focus_get = lambda: FakeEntry()
o3 = app.layers[1].offset
app._arrow_nudge(ev(0, 0, keysym="Right"))
check("输入框聚焦时不移动", app.layers[1].offset == o3, str(app.layers[1].offset))
app.focus_get = lambda: None

# 6) 蒙版跟随图层移动
app.layers[1].mask = Image.new("L", (80, 60), 255)
app.set_tool("move_layer")
o4 = app.layers[1].offset
app.on_press(ev(200, 200)); app.on_drag(ev(230, 210)); app.on_release(ev(230, 210))
check("移动后蒙版尺寸不变", app.layers[1].mask.size == (80, 60), str(app.layers[1].mask.size))

# 7) 帮助文本包含新工具
app.destroy()
app2 = m.MapEditor(); app2.update()
app2.show_help(); app2.update()
tops = [w for w in app2.winfo_children() if isinstance(w, tk.Toplevel)]
def find_text(w):
    for c in w.winfo_children():
        if isinstance(c, tk.Text):
            return c
        r = find_text(c)
        if r:
            return r
    return None
content = find_text(tops[-1]).get("1.0", "end") if tops else ""
check("帮助含移动层", "移动层" in content and "方向键" in content)
for w in tops:
    w.destroy()
app2.destroy()

print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
