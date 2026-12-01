import os
import tempfile, sys, time, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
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

app = m.MapEditor(); app.update()

def collect(w, pred, out):
    for c in w.winfo_children():
        try:
            if pred(c):
                out.append(c)
        except Exception:
            pass
        collect(c, pred, out)

widgets = []
collect(app.top_bar, lambda c: True, widgets)
labels = []
for w in widgets:
    try:
        labels.append((w.winfo_class(), w.cget("text")))
    except Exception:
        pass

btn_texts = [t for c, t in labels if c == "Button"]
menu_texts = [t for c, t in labels if c == "Menubutton"]

check("高级提取按钮存在", "高级提取 ▾" in menu_texts, str(menu_texts))
check("旧提取按钮已移除",
      not any(t in btn_texts for t in ("提取河流…", "提取边界…", "提取海岸线…")),
      str([t for t in btn_texts if "提取" in t]))
check("导出按钮在功能栏", "导出…" in btn_texts)

# 导出按钮位置是否在窗口宽度内
if "导出…" in btn_texts:
    b = [w for w in widgets if getattr(w, "winfo_class", lambda: "")() == "Button" and w.cget("text") == "导出…"][0]
    app.update()
    x = b.winfo_x(); wdt = app.winfo_width()
    check("导出按钮未被挤出", x + b.winfo_width() <= wdt, "x=%d w=%d win=%d" % (x, b.winfo_width(), wdt))

# 高级提取菜单项
mb = app.extract_menu
menu = app.extract_menu_obj
items = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
check("菜单含三项", items == ["提取河流…", "提取国界…", "提取海岸线…"], str(items))

# PSD 部分需要一份真实的大 PSD；没有就跳过（CI 上不提供）
if not os.path.exists(_BIG_PSD):
    print("     (跳过 PSD 部分：未找到 %s)" % _BIG_PSD)
    check("无大 PSD 时跳过", True, "设置环境变量 ANABEL_BIG_PSD 可启用")
    app.destroy()
    print()
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败：", FAIL)
    sys.exit(0)

# 关闭“大文件先转换”的分支，直接测导入对话框
app.PSD_CONVERT_BYTES = 1 << 60
# PSD 导入对话框默认不缩放
app.open_psd(path=_BIG_PSD)
app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
dlg = tops[-1]
scales = []
collect(dlg, lambda c: isinstance(c, tk.Scale), scales)
check("PSD 对话框默认 0（不缩放）", scales and int(float(scales[0].get())) == 0,
      str([s.get() for s in scales]))
for t in tops:
    t.destroy()

# 原生尺寸导入（不缩放）
t0 = time.time()
app._psd_import_worker(_BIG_PSD,
                       {"max_side": 0, "only_visible": True, "max_layers": 0})
print("     原生尺寸打开 %.1fs %dx%d %d 层" % (time.time()-t0, app.doc_w, app.doc_h, len(app.layers)))
check("文档未被缩小", app.doc_w == 12288 and app.doc_h == 9216, "%dx%d" % (app.doc_w, app.doc_h))

t1 = time.time()
while time.time() - t1 < 90 and app._loading:
    app._pump_decode(); app.update()
print("     逐步渲染 %.1fs 内存 %.0f MB 比例 %.3f"
      % (time.time()-t1, app._decoded_bytes/1e6, app._want_scale()))
check("渲染完成", not app._loading)
check("内存受控", app._decoded_bytes < 500e6, "%.0f MB" % (app._decoded_bytes/1e6))
app.redraw(); t2 = time.time(); app.redraw()
check("单帧流畅", (time.time()-t2) < 0.15, "%.0f ms" % ((time.time()-t2)*1000))
app.destroy()

print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL:
    print("失败：", FAIL)
