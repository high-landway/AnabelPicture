import os, sys, io, json, zipfile
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

base_dir = os.path.dirname(os.path.abspath(__file__))
tmp = os.path.join(base_dir, "_arch_test")
os.makedirs(tmp, exist_ok=True)

app = m.MapEditor(); app.update()

# ---------- 造三种包 ----------
# A) 完整 .gmap（瓦片 + 2 个算子）
base = Image.new("RGBA", (900, 600), (240, 235, 220, 255))
ImageDraw.Draw(base).rectangle([0, 0, 450, 600], fill=(190, 220, 240, 255))
red = Image.new("RGBA", (48, 48), (200, 40, 40, 255))
blue = Image.new("RGBA", (48, 48), (40, 90, 200, 255))
app.doc_w, app.doc_h = 900, 600
L1 = m.Layer("红一 5-3-4", red, (100, 120)); L1.group = "红方"
L2 = m.Layer("蓝一 4-4-4", blue, (600, 300)); L2.group = "蓝方"
app.layers = [m.Layer("底图", base, (0, 0)), L1, L2]
app.active = 0
app.refresh_layers()
p_gmap = os.path.join(tmp, "包A.gmap")
app.build_gmap(p_gmap, name="包A", counters=True, max_counter_px=96)

# B) AnabelPicture 图层包 zip
app.doc_w, app.doc_h = 500, 400
a = Image.new("RGBA", (200, 150), (200, 40, 40, 255))
b = Image.new("RGBA", (100, 80), (40, 200, 80, 255))
app.layers = [m.Layer("底", Image.new("RGBA", (500, 400), (255, 255, 255, 255)), (0, 0)),
              m.Layer("红块", a, (30, 40)),
              m.Layer("绿块", b, (300, 200))]
app.layers[2].group = "组甲"
app.active = 0
app.refresh_layers()
p_zip = os.path.join(tmp, "包B.zip")
app.export_zip(p_zip)

# C) 普通图片 zip
p_img = os.path.join(tmp, "包C.zip")
imgc = Image.new("RGBA", (320, 240), (10, 120, 200, 255))
with zipfile.ZipFile(p_img, "w") as z:
    buf = io.BytesIO(); imgc.save(buf, format="PNG")
    z.writestr("pics/随便的名字.png", buf.getvalue())

# ---------- 逐个打开 ----------
def reset():
    app.doc_w = app.doc_h = 0
    app.layers = []
    app.active = 0

# A
reset(); app.open_archive(p_gmap)
check("gmap 文档尺寸", (app.doc_w, app.doc_h) == (900, 600), "%dx%d" % (app.doc_w, app.doc_h))
check("gmap 图层数=底图+2算子", len(app.layers) == 3, str([L.name for L in app.layers]))
names = [L.name for L in app.layers]
check("算子名解析(去掉数值)", "红一" in names and "蓝一" in names, str(names))
off = {L.name: L.offset for L in app.layers}
check("算子坐标正确", off.get("红一") == (100, 120) and off.get("蓝一") == (600, 300), str(off))
facs = {L.name: L.group for L in app.layers}
check("阵营读入", facs.get("红一") == "红方" and facs.get("蓝一") == "蓝方", str(facs))
# 地图层本身不含算子像素（合成图当然会画上算子）
map_px = app.layers[0].img.convert("RGB").getpixel((110, 130))
check("底图未被算子污染", map_px == (190, 220, 240), str(map_px))
flat_px = app.flatten().convert("RGB").getpixel((110, 130))
check("合成图该处是算子", flat_px == (200, 40, 40), str(flat_px))

# B
reset(); app.open_archive(p_zip)
check("zip 图层包尺寸", (app.doc_w, app.doc_h) == (500, 400), "%dx%d" % (app.doc_w, app.doc_h))
check("zip 图层数", len(app.layers) == 3, str([L.name for L in app.layers]))
d = {L.name: (L.offset, L.img.size, getattr(L, "group", None)) for L in app.layers}
check("图层偏移还原", d.get("红块", ((0, 0),))[0] == (30, 40), str(d.get("红块")))
check("图层组还原", d.get("绿块", (None, None, None))[2] == "组甲", str(d.get("绿块")))

# C
reset(); app.open_archive(p_img)
check("图片包尺寸", (app.doc_w, app.doc_h) == (320, 240), "%dx%d" % (app.doc_w, app.doc_h))
check("图片包 1 层", len(app.layers) == 1 and app.layers[0].img.size == (320, 240))

# D) 打开对话框支持 gmap/zip 过滤器（扫描 anabel 包源码）
pkg_dir = os.path.join(base_dir, "anabel")
src = ""
for fn in sorted(os.listdir(pkg_dir)):
    if fn.endswith(".py"):
        src += open(os.path.join(pkg_dir, fn), encoding="utf-8").read()
check("打开过滤器含 gmap", "*.gmap" in src and "*.zip" in src)
check("open_map 分派归档", "self.open_archive(path)" in src)

app.destroy()
for f in os.listdir(tmp):
    os.remove(os.path.join(tmp, f))
os.rmdir(tmp)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
