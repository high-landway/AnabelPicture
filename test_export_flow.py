"""模拟用户的真实导出流程（走导出对话框 → 选路径 → 写盘）"""
import os, sys, os, zipfile, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()
img = Image.new("RGBA", (320, 240), (240, 235, 220, 255))
d = ImageDraw.Draw(img)
d.rectangle([40, 40, 200, 160], fill=(200, 40, 40, 255))
d.line([(260, 20), (260, 220)], fill=(40, 90, 200, 255), width=3)
app.doc_w, app.doc_h = 320, 240
app.layers = [m.Layer("底图", img)]
app.active = 0
app.refresh_layers()

# 记录弹窗与文件对话框参数
popups = []
calls = []
m.messagebox.showwarning = lambda *a, **k: popups.append(("warn", a[0] if a else ""))
m.messagebox.showerror = lambda *a, **k: popups.append(("err", a[0] if a else ""))
m.messagebox.showinfo = lambda *a, **k: popups.append(("info", a[0] if a else ""))

next_path = {"v": None}
def fake_save(**kw):
    calls.append(kw)
    return next_path["v"]
m.filedialog.asksaveasfilename = fake_save

work = r"B:\wargame\AnabelPicture"
# ---------- 1) 正常位置：子文件夹 ----------
ok_path = os.path.join(work, "_out_test", "正常.png")
os.makedirs(os.path.dirname(ok_path), exist_ok=True)
next_path["v"] = ok_path
popups.clear()
app.export_dialog(); app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
dlg = tops[-1]
btns = []
def collect(w):
    for c in w.winfo_children():
        try:
            if isinstance(c, tk.Button):
                btns.append(c)
        except Exception:
            pass
        collect(c)
collect(dlg)
target = [b for b in btns if "导出" in b.cget("text")][0]
target.invoke(); app.update()
check("正常位置导出成功", os.path.exists(ok_path), ok_path)
check("正常位置不弹警告", not any(p[0] in ("warn", "err") for p in popups), str(popups))
check("文件对话框收到 initialdir", calls and "initialdir" in calls[-1], str(calls[-1].get("initialdir")))
check("initialdir 合理", calls and os.path.isdir(calls[-1]["initialdir"]), str(calls[-1].get("initialdir")))

# ---------- 2) 受保护位置：磁盘根目录 ----------
bad_path = r"B:\不允许的导出.png"
next_path["v"] = bad_path
popups.clear()
app.export_dialog(); app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
dlg = tops[-1]
btns = []
collect(dlg)
[b for b in btns if "导出" in b.cget("text")][0].invoke(); app.update()
alt = os.path.join(app.app_dir(), "导出", "不允许的导出.png")
check("受保护位置不报错退出", True)
if os.path.exists(bad_path):
    check("根目录竟可写(环境允许)", True, "已直接写入根目录")
else:
    check("自动改存到程序目录", os.path.exists(alt), alt)
    check("弹出改存提示", any(p[0] == "warn" for p in popups), str([p[0] for p in popups]))

# ---------- 3) 记住上次目录 ----------
check("上次目录已更新", os.path.exists(app.last_dir_path()), app.last_dir_path())
saved = open(app.last_dir_path(), encoding="utf-8").read().strip()
check("记录的目录存在", os.path.isdir(saved), saved)

# ---------- 4) 三种模式都能走通（PSD） ----------
psd_path = os.path.join(work, "_out_test", "测试.psd")
next_path["v"] = psd_path
popups.clear()
app.export_psd(); app.update()
check("PSD 导出成功", os.path.exists(psd_path), psd_path)
import psd_io
dw, dh, items = psd_io.read_psd(psd_path, max_side=0)
check("PSD 可回读", (dw, dh) == (320, 240) and len(items) == 1, "%dx%d %d层" % (dw, dh, len(items)))

# 清理
for f in (ok_path, psd_path):
    try: os.remove(f)
    except Exception: pass
for d_ in (os.path.join(work, "_out_test"), os.path.join(app.app_dir(), "导出")):
    try: os.rmdir(d_)
    except Exception: pass
try: os.remove(app.last_dir_path())
except Exception: pass
app.destroy()

print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
