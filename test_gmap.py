import os
import tempfile, sys, io, json, zipfile, math
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix='anabel_')
_BIG_PSD = os.environ.get('ANABEL_BIG_PSD', r'B:\wargame\Europe1984\cold war 1983 set.psd')
from PIL import Image, ImageDraw
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()

# 底图 900x600（两层瓦片），加 3 个"算子"小图层 + 一个超大图层（应被排除）
base = Image.new("RGBA", (900, 600), (240, 235, 220, 255))
ImageDraw.Draw(base).rectangle([0, 0, 450, 600], fill=(190, 220, 240, 255))
layers = [m.Layer("底图", base, (0, 0))]
for i, (nm, grp, size, off) in enumerate([
        ("红一", "红方", (48, 48), (100, 120)),
        ("红二", "红方", (48, 48), (200, 160)),
        ("蓝一", "蓝方", (40, 40), (600, 300))]):
    img = Image.new("RGBA", size, (200 - i * 60, 40 + i * 60, 60, 255))
    L = m.Layer(nm, img, off); L.group = grp
    layers.append(L)
big = m.Layer("大块", Image.new("RGBA", (400, 300), (0, 0, 0, 0)), (10, 10))
layers.append(big)

app.doc_w, app.doc_h = 900, 600
app.layers = layers
app.active = 0
app.refresh_layers()

out = os.path.join(_TMP, '_gmap_v2.gmap')
if os.path.exists(out): os.remove(out)
n, nc = app.build_gmap(out, name="测试图", counters=True, max_counter_px=64)
check("瓦片数", n > 0, str(n))
check("算子数=3（大块被排除）", nc == 3, str(nc))

with zipfile.ZipFile(out) as z:
    names = z.namelist()
    meta = json.loads(z.read("meta.json").decode("utf-8"))
    counters_pngs = [x for x in names if x.startswith("counters/")]

print("条目示例:", names[:6], "...", len(names), "总计")
print("meta 键:", sorted(meta.keys()))
print("counters:", json.dumps(meta.get("counters"), ensure_ascii=False)[:300])

# 1) image 不再指向缩略图
check("无 preview.png", "preview.png" not in names)
check("有整幅兜底 map.jpg", "map.jpg" in names)
mj = Image.open(io.BytesIO(zipfile.ZipFile(out).read("map.jpg")))
check("兜底图是整幅尺寸", mj.size == (900, 600), str(mj.size))
check("meta 不含错误 image", "image" not in meta or meta["image"] != "preview.png", str(meta.get("image")))

# 2) 算子完整
check("counters/ 图片数=3", len(counters_pngs) == 3, str(counters_pngs))
c0 = meta["counters"][0]
for k in ("name", "faction", "x", "y", "image", "tray", "status"):
    check("算子字段 " + k, k in c0, str(c0))
check("算子坐标=图层偏移", (c0["x"], c0["y"]) == (100, 120), str((c0["x"], c0["y"])))
check("算子阵营来自组名", c0["faction"] == "红方", str(c0["faction"]))
check("算子图片存在", c0["image"] in names, c0["image"])

# 3) factions / movement / display
check("factions 数量", len(meta.get("factions", [])) == 2, str(meta.get("factions")))
check("factions 有颜色", all("color" in f for f in meta["factions"]))
check("movement 字段", all(k in meta["movement"] for k in
      ("pixelsPerMovementPoint", "showMovementRange", "limitMovementDrag", "simulationMode")))
check("display 字段", all(k in meta["display"] for k in ("showMap", "showLabels", "mapOpacity")))

# 4) 关掉算子
out2 = os.path.join(_TMP, '_gmap_v2b.gmap')
app.build_gmap(out2, name="纯地图", counters=False)
with zipfile.ZipFile(out2) as z:
    meta2 = json.loads(z.read("meta.json").decode("utf-8"))
    names2 = z.namelist()
check("关闭算子后无 counters", "counters" not in meta2)
check("关闭算子后无 counters/", not any(x.startswith("counters/") for x in names2))

# 5) 瓦片仍可拼回原图
with zipfile.ZipFile(out) as z:
    L0 = meta["levels"][0]
    canvas = Image.new("RGBA", (L0["cols"] * 512, L0["rows"] * 512), (0, 0, 0, 0))
    for r in range(L0["rows"]):
        for c in range(L0["cols"]):
            t = Image.open(io.BytesIO(z.read("tiles/L0/%d_%d.png" % (c, r)))).convert("RGBA")
            canvas.alpha_composite(t, (c * 512, r * 512))
crop = canvas.crop((0, 0, 900, 600))

# 底图 = 只含非算子图层（左半蓝、右半米色）
diff = sum(1 for (x, y) in ((5, 5), (300, 300), (700, 500), (890, 590))
           if max(abs(a - b) for a, b in zip(crop.getpixel((x, y))[:3],
                                             app.layers[0].img.getpixel((x, y))[:3])) > 6)
check("瓦片拼回=底图", diff == 0, "差异 %d" % diff)

# 6) 算子位置在地图上是纯背景（没被印进地图）
c0pix = crop.getpixel((100 + 10, 120 + 10))[:3]
check("算子处未被印进地图", c0pix == (190, 220, 240), str(c0pix))
c2pix = crop.getpixel((600 + 5, 300 + 5))[:3]
check("右下算子处仍是背景", c2pix == (240, 235, 220), str(c2pix))
# 而兜底图 map.jpg 同样不含算子
mj_c = Image.open(io.BytesIO(zipfile.ZipFile(out).read("map.jpg"))).convert("RGB")
check("兜底图不含算子", max(abs(a - b) for a, b in
      zip(mj_c.getpixel((110, 130)), (190, 220, 240))) <= 4, str(mj_c.getpixel((110, 130))))

app.destroy()
for f in (out, out2):
    if os.path.exists(f): os.remove(f)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
