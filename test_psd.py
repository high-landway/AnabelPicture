import os
import tempfile, sys, os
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

class E: pass
def ev(x, y):
    e = E(); e.x = x; e.y = y; e.button = 1; return e

app = m.MapEditor(); app.update()

W, H = 500, 400
bg = Image.new("RGBA", (W, H), (240, 235, 220, 255))
ImageDraw.Draw(bg).rectangle([40, 40, 300, 260], fill=(60, 90, 180, 255))
red = Image.new("RGBA", (120, 90), (200, 40, 40, 255))
grn = Image.new("RGBA", (80, 60), (40, 200, 80, 255))
src = [
    {"name": "背景", "img": bg, "offset": (0, 0), "visible": True, "opacity": 1.0, "group": None},
    {"name": "红块", "img": red, "offset": (50, 40), "visible": True, "opacity": 1.0, "group": "测试组"},
    {"name": "绿块", "img": grn, "offset": (250, 180), "visible": True, "opacity": 1.0, "group": "测试组"},
]
p1 = os.path.join(_TMP, '_t1.psd')
psd_io.write_psd(p1, W, H, src)

app._psd_import_worker(p1, {"max_side": 0, "only_visible": False, "max_layers": 0})
while app._loading:
    app._pump_decode(); app.update()
check("导入尺寸", (app.doc_w, app.doc_h) == (W, H), "%dx%d" % (app.doc_w, app.doc_h))
check("导入层数", len(app.layers) == 3, str(len(app.layers)))
check("稀疏存储", app.layers[1].img.size == (120, 90) and app.layers[1].offset == (50, 40),
      str(app.layers[1].img.size) + "@" + str(app.layers[1].offset))
check("组名", app.layers[1].group == "测试组", repr(app.layers[1].group))
flat = np.asarray(app.flatten())
check("合成背景", tuple(flat[10, 10, :3]) == (240, 235, 220))
check("合成红块", tuple(flat[80, 100, :3]) == (200, 40, 40))
check("合成绿块", tuple(flat[200, 280, :3]) == (40, 200, 80))

# 在稀疏层上画
app.active = 0
app.set_tool("brush"); app.color = "#FF00FF"; app.brush = 40
app.zoom, app.ox, app.oy = 1.0, 0, 0
app.on_press(ev(120, 320)); app.on_release(ev(120, 320))
check("稀疏层绘制", tuple(np.asarray(app.flatten())[320, 120, :3]) == (255, 0, 255))

p2 = os.path.join(_TMP, '_t2.psd')
app.export_psd(p2)
check("导出文件", os.path.getsize(p2) > 1000, str(os.path.getsize(p2)))
dw, dh, items = psd_io.read_psd(p2, max_side=0)
check("回读尺寸", (dw, dh) == (W, H))
check("回读层数", len(items) == 3, str(len(items)))
check("回读组", any(it["group"] == "测试组" for it in items), str([it["group"] for it in items]))
combo = Image.new("RGBA", (dw, dh), (0, 0, 0, 0))
for it in items:
    combo.alpha_composite(it["img"], it["offset"])
check("回读红块", combo.getpixel((100, 80))[:3] == (200, 40, 40), str(combo.getpixel((100, 80))))
check("回读新笔画", combo.getpixel((120, 320))[:3] == (255, 0, 255), str(combo.getpixel((120, 320))))

# 缩放导入（同一个实例内）
app._psd_import_worker(p1, {"max_side": 250, "only_visible": False, "max_layers": 0})
check("缩放导入", max(app.doc_w, app.doc_h) <= 250, "%dx%d" % (app.doc_w, app.doc_h))
check("缩放后层数", len(app.layers) == 3)

app.destroy()
for f in (p1, p2):
    try:
        os.remove(f)
    except Exception:
        pass
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
