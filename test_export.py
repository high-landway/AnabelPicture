import os
import tempfile, sys, os, zipfile, json, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix='anabel_')
_BIG_PSD = os.environ.get('ANABEL_BIG_PSD', r'B:\wargame\Europe1984\cold war 1983 set.psd')
import numpy as np
from PIL import Image, ImageDraw
import map_editor as m
import psd_io

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()
W, H = 300, 200
bg = Image.new("RGBA", (W, H), (240, 235, 220, 255))
red = Image.new("RGBA", (80, 60), (200, 40, 40, 255))
app.doc_w, app.doc_h = W, H
app.layers = [m.Layer("背景", bg, (0, 0)),
              m.Layer("红块", red, (40, 30))]
app.layers[1].group = "测试组"
app.active = 1
app.refresh_layers()

# 1) 顶栏只剩一个导出按钮
def find_all(w, pred, out):
    for c in w.winfo_children():
        try:
            if pred(c): out.append(c)
        except Exception: pass
        find_all(c, pred, out)
btns = []
find_all(app, lambda c: isinstance(c, tk.Button), btns)
labels = [b.cget("text") for b in btns]
check("单一导出按钮", "导出…" in labels)
check("旧的三个按钮已移除",
      not any(t in labels for t in ("导出 PNG", "导出 ZIP", "导出 PSD…")),
      str([t for t in labels if "导出" in t]))

# 2) 三种模式导出（直接传路径）
p_png = os.path.join(_TMP, '_e.png')
p_zip = os.path.join(_TMP, '_e.zip')
p_psd = os.path.join(_TMP, '_e.psd')
app.export_png(p_png)
check("PNG 导出", os.path.exists(p_png) and Image.open(p_png).size == (W, H))

app.export_zip(p_zip)
with zipfile.ZipFile(p_zip) as z:
    names = z.namelist()
    mani = json.loads(z.read("manifest.json"))
check("ZIP 导出", os.path.exists(p_zip))
check("ZIP 含图层", any(n.endswith(".png") for n in names), str(names[:4]))
check("ZIP 含 composite", "composite.png" in names)
check("ZIP manifest 偏移", mani["layers"][1]["offset"] == [40, 30], str(mani["layers"][1]))

app.export_psd(p_psd)
check("PSD 导出", os.path.exists(p_psd) and os.path.getsize(p_psd) > 500)
dw, dh, items = psd_io.read_psd(p_psd, max_side=0)
check("PSD 回读", (dw, dh) == (W, H) and len(items) == 2, "%dx%d %d层" % (dw, dh, len(items)))
check("PSD 组保留", any(it["group"] == "测试组" for it in items))

# 3) 对话框
app.export_dialog(); app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
check("导出对话框", len(tops) >= 1)
labels2 = []
def collect(w):
    for c in w.winfo_children():
        try:
            if isinstance(c, tk.Radiobutton): labels2.append(c.cget("text"))
        except Exception: pass
        collect(c)
if tops: collect(tops[-1])
check("四种模式选项", set(labels2) == {"PNG 图片", "ZIP 图层包", "PSD / PSB 文件", "GMAP 地图包"}, str(labels2))
for t in tops: t.destroy()

for f in (p_png, p_zip, p_psd):
    try: os.remove(f)
    except Exception: pass
app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
