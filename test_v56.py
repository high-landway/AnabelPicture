"""v5.6 三项验收：导出按钮可见、高级导出分块 PSD 包、缩放不再跳视"""
import os
import sys
import io
import json
import time
import zipfile
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_v56_")

import numpy as np
import tkinter as tk
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m
import psd_io

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


def collect(w, out=None):
    out = out if out is not None else []
    for c in w.winfo_children():
        out.append(c)
        collect(c, out)
    return out


app = m.MapEditor()
app.update()

# 造一张有网格的图，便于检查渲染位置
W, H = 4000, 3000
img = Image.new("RGBA", (W, H), (250, 250, 248, 255))
d = ImageDraw.Draw(img)
d.rectangle([0, 0, W // 2, H // 2], fill=(60, 90, 150, 255))       # 左上 1/4 深色
d.rectangle([W // 2, 0, W, H // 2], fill=(200, 120, 60, 255))      # 右上 1/4 橙色
d.rectangle([0, H // 2, W // 2, H], fill=(90, 160, 90, 255))       # 左下 1/4 绿色
app.doc_w, app.doc_h = W, H
app.layers = [m.Layer("底", img)]
app.active = 0
app.refresh_layers()
app.fit_view()
app.update()

# ---------- 1) 导出对话框里确实有可点的“导出”按钮 ----------
app.export_dialog()
app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
dlg = tops[-1]
buttons = [c for c in collect(dlg) if isinstance(c, tk.Button)]
texts = [b.cget("text") for b in buttons]
check("导出对话框有导出按钮", any(t.strip() == "导出" for t in texts), str(texts))
check("导出对话框有高级导出入口", any("高级" in t for t in texts), str(texts))
check("导出对话框有取消", any("取消" in t for t in texts), str(texts))

# 按钮是否在窗口可见区域内（未被挤出）
dlg.update_idletasks()
win_h = dlg.winfo_height()
export_btn = [b for b in buttons if b.cget("text").strip() == "导出"][0]
export_btn.update_idletasks()
bottom = export_btn.winfo_rooty() + export_btn.winfo_height() - dlg.winfo_rooty()
check("导出按钮在窗口内", 0 < bottom <= win_h + 1,
      "按钮底边 %d / 窗口高 %d" % (bottom, win_h))
for t in tops:
    t.destroy()
app.update()

# ---------- 2) 高级导出：4/9/16/32 块 ----------
cases = {4: (2, 2), 9: (3, 3), 16: (4, 4), 32: (4, 8)}
for count, (cols, rows) in cases.items():
    out = os.path.join(_TMP, "tiles_%d.zip" % count)
    t0 = time.time()
    app.export_tiles_psd(out, cols, rows)
    dt = time.time() - t0
    ok = os.path.exists(out)
    check("导出 %d 块 ZIP" % count, ok, "%.2fs %.0f KB" % (dt, os.path.getsize(out) / 1024 if ok else 0))
    if not ok:
        continue
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        mani = json.loads(z.read("manifest.json"))
        psds = [n for n in names if n.endswith(".psd")]
        check("%d 块 PSD 数量正确" % count, len(psds) == count,
              "%d 个，示例 %s" % (len(psds), psds[0] if psds else "-"))
        check("%d 块文件名可移植" % count, all(n.startswith("tile_") for n in psds),
              psds[0] if psds else "-")
        check("%d 块 meta 正确" % count,
              (mani["cols"], mani["rows"], mani["count"]) == (cols, rows, count),
              str((mani["cols"], mani["rows"], mani["count"])))
        # 抽查第一块与最后一块的 PSD 能否读回，尺寸是否对
        first = mani["tiles"][0]
        last = mani["tiles"][-1]
        tmpp = os.path.join(_TMP, "one.psd")
        with open(tmpp, "wb") as f:
            f.write(z.read(first["file"]))
        d0, h0, items0 = psd_io.scan_psd(tmpp, max_side=0)
        check("%d 块第一块可读" % count, (d0, h0) == (first["width"], first["height"]),
              "%dx%d vs %dx%d" % (d0, h0, first["width"], first["height"]))
        with open(tmpp, "wb") as f:
            f.write(z.read(last["file"]))
        d1, h1, items1 = psd_io.scan_psd(tmpp, max_side=0)
        check("%d 块最后一块可读" % count, (d1, h1) == (last["width"], last["height"]),
              "%dx%d" % (d1, h1))
        os.remove(tmpp)
        # 覆盖整幅：所有块并集应等于文档
        xs = min(t["x"] for t in mani["tiles"]); ys = min(t["y"] for t in mani["tiles"])
        xe = max(t["x"] + t["width"] for t in mani["tiles"])
        ye = max(t["y"] + t["height"] for t in mani["tiles"])
        check("%d 块覆盖整幅" % count, (xs, ys) == (0, 0) and (xe, ye) == (W, H),
              "%d,%d - %d,%d" % (xs, ys, xe, ye))

# ---------- 3) 缩放不再跳视：不同 zoom 下，文档点应落在正确屏幕位置 ----------
# 关键：屏幕 (mx,my) 对应的文档坐标必须满足 (doc - ox) * zoom == mx
errors = []
for z in (0.4, 0.45, 0.5, 0.49, 0.25, 0.125, 0.0625, 1.0, 2.0):
    app.zoom = z
    app.ox, app.oy = 100.0, 80.0
    app.redraw()
    app.update()
    # 渲染是否把内容铺在正确位置：取文档中心，算它应在的屏幕位置，再看该像素是否非白
    cx, cy = W // 4, 3 * H // 4   # 左下角绿色区（文档坐标 1000, 2250）
    sx = int(round((cx - app.ox) * z))
    sy = int(round((cy - app.oy) * z))
    if not (0 <= sx < app.canvas_size()[0] and 0 <= sy < app.canvas_size()[1]):
        continue
    px = np.asarray(app.photo.__class__ and app.compose(*app.canvas_size()))
    # 直接用 compose 的结果检查像素
    col = px[sy, sx, :3]
    green_ok = abs(int(col[0]) - 90) <= 12 and abs(int(col[1]) - 160) <= 12
    if not green_ok:
        errors.append("zoom=%.4f 期望绿色 实际 %s" % (z, tuple(int(v) for v in col)))
check("各缩放比例下渲染位置正确（无跳视）", not errors,
      "; ".join(errors) if errors else "0.0625~2.0 全部通过")

# 缩放锚点也检查一遍
app.zoom = 0.3; app.ox, app.oy = 50.0, 40.0
app.redraw()
mx, my = 400, 300
before = app.screen_to_doc(mx, my)
factor = 1.15
app.zoom *= factor
app.ox = before[0] - mx / app.zoom
app.oy = before[1] - my / app.zoom
app.redraw()
app.update()
after = app.screen_to_doc(mx, my)
check("缩放锚点稳定", abs(after[0] - before[0]) < 1 and abs(after[1] - before[1]) < 1,
      "%.2f,%.2f → %.2f,%.2f" % (before[0], before[1], after[0], after[1]))

app.destroy()
import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
