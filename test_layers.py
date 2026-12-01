import os, sys, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()
app.doc_w, app.doc_h = 200, 150
app.layers = []
for i in range(5):
    img = Image.new("RGBA", (200, 150), (240, 235, 220, 255))
    ImageDraw.Draw(img).rectangle([10 + i * 20, 10, 60 + i * 20, 90], fill=(40 + i * 40, 90, 180, 255))
    app.layers.append(m.Layer("层%d" % i, img))
app.active = 0
app.refresh_layers()
app.update()

# 1) 列表框支持多选
check("列表框多选模式", app.layer_list.cget("selectmode") == "extended",
      app.layer_list.cget("selectmode"))

# 2) 按钮存在
def btn_texts(w, out):
    for c in w.winfo_children():
        try:
            if isinstance(c, tk.Button):
                out.append(c.cget("text"))
        except Exception:
            pass
        btn_texts(c, out)

texts = []
btn_texts(app.right_bar, texts)
for name in ("全部显示", "全部隐藏", "选中显示", "选中隐藏"):
    check("按钮 " + name, name in texts)

# 3) 全部隐藏 / 全部显示
app.hide_all_layers()
check("全部隐藏", all(not L.visible for L in app.layers))
check("列表标记更新", all(app.layer_list.get(i).startswith("○") for i in range(len(app.layers))),
      app.layer_list.get(0))
app.undo(); app.update()
check("隐藏可撤销", any(L.visible for L in app.layers))

app.show_all_layers()
check("全部显示", all(L.visible for L in app.layers))

# 4) 批量选中 显示/隐藏
app.layer_list.selection_clear(0, "end")
for i in (1, 3):
    app.layer_list.selection_set(i)
app.on_layer_select(None)
sel = app.selected_layers()
check("多选读取", sel == [1, 3], str(sel))
app.set_selected_visible(False)
check("选中隐藏生效", (not app.layers[1].visible) and (not app.layers[3].visible))
check("未选中的不受影响", app.layers[0].visible and app.layers[2].visible and app.layers[4].visible)

app.set_selected_visible(True)
check("选中显示生效", app.layers[1].visible and app.layers[3].visible)

# 刷新后多选保留
app.layer_list.selection_clear(0, "end")
for i in (0, 2, 4):
    app.layer_list.selection_set(i)
app.on_layer_select(None)
app.refresh_layers()
check("刷新后保留多选", app.selected_layers() == [0, 2, 4], str(app.selected_layers()))

# 5) 无选中时提示
app.layer_list.selection_clear(0, "end")
app.on_layer_select(None)
msgs = []
app.toast = lambda msg, *a, **k: msgs.append(msg)
app.set_selected_visible(False)
check("无选中时提示", any("选中" in x for x in msgs), str(msgs))

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
