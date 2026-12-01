import os, sys, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

class E: pass
def ev(y, state=0):
    e = E(); e.y = y; e.state = state; e.x = 5
    e.x_root = 0; e.y_root = 0
    return e

app = m.MapEditor(); app.update()
app.doc_w, app.doc_h = 300, 200
app.layers = []
for i in range(8):
    img = Image.new("RGBA", (60, 40), (40 + i * 20, 90, 180, 255))
    app.layers.append(m.Layer("层%d" % i, img, (i * 30, 20)))
app.active = 0
app.refresh_layers()
app.update()

check("图层面板宽度", app.right_bar.winfo_reqwidth() <= 240, "reqwidth=%d" % app.right_bar.winfo_reqwidth())

texts = []
def collect(w):
    for c in w.winfo_children():
        try:
            if isinstance(c, tk.Button):
                texts.append(c.cget("text"))
        except Exception:
            pass
        collect(c)
collect(app.right_bar)
check("复制/删除/上移/下移 已从面板移除",
      not any(t in texts for t in ("复制", "删除", "上移", "下移")), str(texts))
check("保留 新建图层/向下合并", "新建图层" in texts and "向下合并" in texts)
check("保留可见性按钮", all(t in texts for t in ("全部显示", "全部隐藏", "选中显示", "选中隐藏")))
check("无画布框选按钮", not any("框选图层" in t for t in texts))

# 右键菜单
menu_labels = []
orig_popup = tk.Menu.tk_popup
def fake_popup(self, *a, **k):
    try:
        n = self.index("end")
    except Exception:
        n = -1
    for i in range(n + 1):
        try:
            menu_labels.append(self.entrycget(i, "label"))
        except Exception:
            pass
tk.Menu.tk_popup = fake_popup
app.on_layer_right_click(ev(20))
tk.Menu.tk_popup = orig_popup
for name in ("复制图层", "删除图层", "上移", "下移"):
    check("右键菜单含 " + name, name in menu_labels, str(menu_labels))

# 列表内框选
row = max(12, app.layer_list.winfo_height() // 8)
app.layer_list.selection_clear(0, "end")
app._lb_press(ev(row * 1 + 3))
app._lb_motion(ev(row * 4 + 3))
app._lb_release(ev(row * 4 + 3))
sel = list(app.layer_list.curselection())
check("列表拖选多个", len(sel) >= 3, str(sel))

app.set_selected_visible(False)
hidden = [i for i, L in enumerate(app.layers) if not L.visible]
check("框选后批量隐藏", hidden == sel, "隐藏=%s 选中=%s" % (hidden, sel))
app.set_selected_visible(True)
check("批量显示", all(L.visible for L in app.layers))

# 单击单层
app._lb_press(ev(row * 2 + 3)); app._lb_release(ev(row * 2 + 3))
check("单击选中单层", len(app.layer_list.curselection()) == 1, str(app.layer_list.curselection()))

# Alt + 拖动 移动顺序
before = [L.name for L in app.layers]
app._lb_press(ev(row * 0 + 3, state=0x20000))   # Alt 按在第 0 层
app._lb_motion(ev(row * 5 + 3))
app._lb_release(ev(row * 5 + 3))
after = [L.name for L in app.layers]
check("Alt 拖动改变了顺序", before != after, "%s -> %s" % (before[:3], after[:3]))
check("拖动的层被移动", after.index("层0") >= 4, str(after.index("层0")))
check("其它层数量不变", len(after) == 8)

app.undo(); app.update()
check("移动可撤销", [L.name for L in app.layers] == before, str([L.name for L in app.layers][:3]))

# 直接调用 move_layers_to（多选整组移动）
app.layers = [m.Layer("L%d" % i, Image.new("RGBA", (10, 10), (i * 20, 0, 0, 255))) for i in range(6)]
app.active = 0; app.refresh_layers()
app.layer_list.selection_clear(0, "end")
for i in (0, 1):
    app.layer_list.selection_set(i)
app.move_layers_to(0, 4)
names = [L.name for L in app.layers]
check("整组移动到目标位置", names == ["L2", "L3", "L0", "L1", "L4", "L5"], str(names))

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
