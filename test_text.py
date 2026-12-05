"""文字工具测试：字体扫描、写入、颜色/字号、多行、撤销"""
import os
import sys
import time
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix="anabel_text_")

import numpy as np
import tkinter as tk
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None
import map_editor as m

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))


app = m.MapEditor()
app.update()

# ---------- 1) 字体扫描 ----------
t0 = time.time()
fonts = app.ensure_fonts()
t_scan = time.time() - t0
check("扫描到字体", len(fonts) >= 3, "%d 个字体，%.2fs" % (len(fonts), t_scan))
fams = app.font_families()
check("字体族去重", len(fams) >= 3 and len(fams) <= len(fonts), "%d 族 / %d 文件" % (len(fams), len(fonts)))
check("有字体路径存在", all(os.path.isfile(e[2]) for e in fonts[:20]),
      str(fonts[0][2] if fonts else None))
cache = os.path.join(app.data_dir(), "fonts.json")
check("字体缓存已写", os.path.exists(cache), cache)
t0 = time.time()
app._fonts = None
fonts2 = app.ensure_fonts()
check("缓存命中更快", time.time() - t0 < max(1.0, t_scan), "%.3fs vs %.2fs" % (time.time() - t0, t_scan))
check("缓存内容一致", len(fonts2) == len(fonts), "%d vs %d" % (len(fonts2), len(fonts)))
check("默认字体可显示中文",
      any(k in app.text_cfg.get("family", "") for k in ("YaHei", "SimHei", "SimSun", "宋体", "黑体")),
      str(app.text_cfg.get("family")))

# ---------- 2) 基本写入 ----------
W, H = 400, 300
app.doc_w, app.doc_h = W, H
app.layers = [m.Layer("文字层", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
fam = fams[0]
box = app.draw_text(20, 40, "Hello 文字", family=fam, size=48, color=(255, 0, 0),
                    bold=False, italic=False)
check("draw_text 返回包围盒", isinstance(box, tuple) and len(box) == 4, str(box))
img = app.layers[0].img
alpha = np.asarray(img)[:, :, 3]
check("画布上有像素写入", int((alpha > 0).sum()) > 200, "%d 个像素" % int((alpha > 0).sum()))
area = np.asarray(img)[:, :, :3][alpha > 0]
check("写入颜色正确", len(area) > 0 and bool(np.allclose(area.mean(axis=0), (255, 0, 0), atol=6)),
      str(area.mean(axis=0).round(1) if len(area) else None))

# ---------- 3) 字号影响 ----------
app.layers = [m.Layer("小字", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
app.draw_text(10, 10, "Ab", family=fam, size=24, color=(0, 0, 255))
small = int((np.asarray(app.layers[0].img)[:, :, 3] > 0).sum())
app.layers = [m.Layer("大字", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
app.draw_text(10, 10, "Ab", family=fam, size=96, color=(0, 0, 255))
big = int((np.asarray(app.layers[0].img)[:, :, 3] > 0).sum())
check("字号越大像素越多", big > small * 3, "24px=%d  96px=%d" % (small, big))

# ---------- 4) 多行 ----------
app.layers = [m.Layer("多行", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
app.draw_text(10, 10, "第一行\n第二行", family=fam, size=40, color=(0, 128, 0))
a = np.asarray(app.layers[0].img)[:, :, 3]
rows = np.where((a > 0).any(axis=1))[0]
gaps = 0
prev = None
for r in rows:
    if prev is not None and r - prev > 3:
        gaps += 1
    prev = r
check("多行渲染出两条文字带", gaps >= 1, "行间隙数=%d 覆盖行 %d~%d" % (gaps, rows.min(), rows.max()))

# ---------- 5) 居中写入 ----------
app.layers = [m.Layer("居中", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
b1 = app.draw_text(20, 20, "Test", family=fam, size=40, color=(0, 0, 0), center=False)
app.layers = [m.Layer("居中2", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.refresh_layers()
b2 = app.draw_text(20, 20, "Test", family=fam, size=40, color=(0, 0, 0), center=True)
check("center=True 时文字以点击点为中心", b2[0] < b1[0], "left=%s center=%s" % (b1, b2))

# ---------- 6) 撤销 ----------
app.layers = [m.Layer("撤销", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
app.undo_stack = []
app.draw_text(10, 10, "Undo", family=fam, size=40, color=(9, 9, 9))
before = int((np.asarray(app.layers[0].img)[:, :, 3] > 0).sum())
check("写入后有内容", before > 0, str(before))
app.undo()
after = int((np.asarray(app.layers[0].img)[:, :, 3] > 0).sum())
check("撤销后恢复", after == 0, "%d → %d" % (before, after))

# ---------- 7) 对话框与面板 ----------
app.layers = [m.Layer("底", Image.new("RGBA", (W, H), (255, 255, 255, 255)))]
app.active = 0
app.refresh_layers()
app.set_tool("text")
check("文字工具可选中", app.tool == "text", app.tool)
check("有文字选项面板", "text" in app.opt_frames)

app.text_dialog(50, 50)
app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
dlg = tops[-1]
widgets = []


def walk(w, out):
    for c in w.winfo_children():
        out.append(c)
        walk(c, out)


walk(dlg, widgets)
texts = [getattr(w, "cget", lambda k: "")("text") for w in widgets
         if w.winfo_class() in ("Button", "Checkbutton", "Label")]
check("对话框有插入按钮", any("插入文字" in str(t) for t in texts), str(texts[:8]))
check("对话框有字体下拉", any(w.winfo_class() == "TCombobox" for w in widgets))
check("对话框有文本输入框", any(w.winfo_class() == "Text" for w in widgets))
check("对话框有字号输入", any(w.winfo_class() == "Spinbox" for w in widgets))
for t in tops:
    t.destroy()

# ---------- 8) 文字落在正确位置 ----------
app.layers = [m.Layer("位置", Image.new("RGBA", (W, H), (0, 0, 0, 0)))]
app.active = 0
app.refresh_layers()
bd = app.draw_text(200, 150, "X", family=fam, size=60, color=(0, 0, 0), center=True)
cx = (bd[0] + bd[2]) / 2.0
cy = (bd[1] + bd[3]) / 2.0
check("文字包围盒围绕点击点", abs(cx - 200) < 40 and abs(cy - 150) < 40,
      "中心=(%.0f,%.0f) 目标=(200,150)" % (cx, cy))

app.destroy()
import shutil
shutil.rmtree(_TMP, ignore_errors=True)
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
