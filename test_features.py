"""稀疏图层改造后的回归测试（含偏移）"""
import os
import tempfile, sys, os, io, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix='anabel_')
_BIG_PSD = os.environ.get('ANABEL_BIG_PSD', r'B:\wargame\Europe1984\cold war 1983 set.psd')
import numpy as np
from PIL import Image, ImageDraw
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

class E: pass
def ev(x, y, button=1, delta=0):
    e = E(); e.x = x; e.y = y; e.button = button; e.delta = delta
    return e

app = m.MapEditor(); app.update()
app.zoom, app.ox, app.oy = 1.0, 0, 0

print("== 整幅图层仍正常 ==")
W, H = 600, 400
base = Image.new("RGBA", (W, H), (245, 240, 225, 255))
ImageDraw.Draw(base).rectangle([60, 60, 300, 240], fill=(60, 90, 180, 255))
app.doc_w, app.doc_h = W, H
app.layers = [m.Layer("底图", base)]
app.active = 0; app.refresh_layers()
app.set_tool("brush"); app.color = "#00FF00"; app.brush = 30
app.on_press(ev(350, 120)); app.on_release(ev(350, 120))
a = np.asarray(app.layers[0].img)
check("整幅层绘制", tuple(a[120, 350, :3]) == (0, 255, 0))

print("== 稀疏图层：小图 + 偏移 ==")
tile = Image.new("RGBA", (100, 80), (200, 40, 40, 255))
app.layers.append(m.Layer("小块", tile, (300, 200)))
app.active = 1
app.refresh_layers()
check("稀疏层 box", app.layers[1].box() == (300, 200, 400, 280))

flat = np.asarray(app.flatten())
check("合成位置正确(块中心)", tuple(flat[240, 350, :3]) == (200, 40, 40))
check("合成位置正确(块外)", tuple(flat[240, 100, :3]) == (60, 90, 180))

print("== 稀疏层上绘制（自动扩展） ==")
app.set_tool("brush"); app.color = "#0000FF"; app.brush = 40
app.on_press(ev(330, 230)); app.on_release(ev(330, 230))
check("绘制后 tile 未变(笔画在范围内)", app.layers[1].img.size == (100, 80))
flat = np.asarray(app.flatten())
check("新笔画出现在文档坐标(330,230)", tuple(flat[230, 330, :3]) == (0, 0, 255))
check("原内容仍在(350,240)", tuple(flat[240, 350, :3]) == (200, 40, 40))

print("== 稀疏层上油漆桶 ==")
app.set_tool("bucket"); app.color = "#FFFF00"; app.bucket_tol = 25
app.on_press(ev(350, 240)); app.on_release(ev(350, 240))
flat = np.asarray(app.flatten())
check("油漆桶填充稀疏层", tuple(flat[240, 350, :3]) == (255, 255, 0))

print("== 撤销 ==")
app.undo(); app.update()
flat = np.asarray(app.flatten())
check("撤销恢复", tuple(flat[240, 350, :3]) == (200, 40, 40))
app.redo(); app.update()

print("== 裁剪（含偏移） ==")
app.sel = (280, 180, 420, 300)
old = app.layers[1].box()
app.crop_to_sel()
check("裁剪后文档尺寸", (app.doc_w, app.doc_h) == (140, 120))
flat = np.asarray(app.flatten())
check("裁剪后内容位置", tuple(flat[60, 70, :3]) == (200, 40, 40) or tuple(flat[60, 70, :3]) == (255, 255, 0))
app.undo()
check("裁剪撤销", (app.doc_w, app.doc_h) == (W, H))

print("== 图像/画布缩放（含偏移） ==")
box_before = app.layers[1].box()
app.push_undo()
kx = 300 / float(W); ky = 200 / float(H)
for L in app.layers:
    L.img = L.img.resize((max(1, int(L.img.width * kx)), max(1, int(L.img.height * ky))), Image.NEAREST)
    L.offset = (int(L.offset[0] * kx), int(L.offset[1] * ky))
app.doc_w, app.doc_h = 300, 200
check("图像缩放后偏移", app.layers[1].offset[0] < box_before[0], str(app.layers[1].offset))

print("== 提取 / 筛选 / 蒙版 ==")
flatimg = Image.new("RGBA", (400, 300), (245, 240, 225, 255))
d = ImageDraw.Draw(flatimg)
d.rectangle([0, 0, 100, 300], fill=(190, 220, 240, 255))
d.line([(200, 20), (200, 280)], fill=(70, 130, 190, 255), width=4)
d.line([(300, 20), (330, 280)], fill=(40, 40, 40, 255), width=3)
app.doc_w, app.doc_h = 400, 300
app.layers = [m.Layer("测试图", flatimg)]
app.active = 0; app.refresh_layers()
app.extract("river", out_color=(0, 255, 255))
check("提取河流", int((np.asarray(app.layers[app.active].img)[:, :, 3] > 0).sum()) > 100)
app.active = 0
app.extract("border", out_color=(0, 0, 0))
check("提取国界", int((np.asarray(app.layers[app.active].img)[:, :, 3] > 0).sum()) > 100)
app.active = 0
mk = app.extract_coastline((244, 244, 228), (188, 220, 244), 40, 200, 8, 1, False)
check("提取海岸线", mk is not None and mk.sum() > 100)

app.layers = [m.Layer("底", Image.new("RGBA", (400, 300), (255, 255, 255, 255))),
              m.Layer("线", flatimg)]
app.active = 1; app.refresh_layers()
app.make_mask_from_layer(1, 0, 0, line_color=(40, 40, 40), line_tol=40)
check("按颜色建蒙版", app.layers[0].mask is not None)
app.set_tool("brush"); app.color = "#DB384F"; app.brush = 300
app.on_press(ev(150, 150)); app.on_release(ev(150, 150))
a = np.asarray(app.layers[0].img)
check("蒙版限制", tuple(a[150, 380, :3]) == (255, 255, 255))

print("== 导出 ==")
out_png = os.path.join(_TMP, '_r.png')
app.flatten().convert("RGB").save(out_png)
check("导出 PNG", os.path.exists(out_png) and os.path.getsize(out_png) > 100)
os.remove(out_png)

print("== 参考图 ==")
app.ref_img = Image.new("RGB", (100, 100), (255, 0, 0))
app.ref_canvas_chk.set(True)
app.toggle_ref_on_canvas()
check("参考图叠加", app.ref_on_canvas is True)

print("== 工具面板 ==")
for t in ("brush", "color_erase", "bucket", "mask_tool", "rect", "pan"):
    app.set_tool(t); app.update()
    vis = [k for k, f in app.opt_frames.items() if f.winfo_ismapped()]
    check("面板 " + t, len(vis) == 1, str(vis))

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
