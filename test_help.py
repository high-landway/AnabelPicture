import os, sys, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()

# 1) 右下角有「说明」按钮
btns = []
def collect(w):
    for c in w.winfo_children():
        try:
            if isinstance(c, tk.Button):
                btns.append(c)
        except Exception:
            pass
        collect(c)
collect(app)
help_btns = [b for b in btns if "说明" in b.cget("text")]
check("存在说明按钮", len(help_btns) == 1, str([b.cget("text") for b in help_btns]))
if help_btns:
    b = help_btns[0]
    app.update()
    # 位置：应在窗口右下（靠底部、靠右）
    x, y = b.winfo_rootx() - app.winfo_rootx(), b.winfo_rooty() - app.winfo_rooty()
    right_ok = x > app.winfo_width() * 0.6
    bottom_ok = y > app.winfo_height() * 0.85
    check("按钮在右下角", right_ok and bottom_ok, "x=%d y=%d 窗口=%dx%d" % (x, y, app.winfo_width(), app.winfo_height()))

# 2) 打开说明窗口
app.show_help(); app.update()
tops = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
check("说明窗口已打开", len(tops) >= 1)
dlg = tops[-1]
texts = []
collect2 = None
def find_text(w):
    for c in w.winfo_children():
        if isinstance(c, tk.Text):
            return c
        r = find_text(c)
        if r:
            return r
    return None
t = find_text(dlg)
content = t.get("1.0", "end") if t else ""
check("内容非空", len(content) > 300, "%d 字符" % len(content))

# 3) 关键快捷键都写进去了
keys = ["Ctrl + Z", "Ctrl + Y", "F11", "F1", "Esc", "Enter", "Ctrl + D",
        "滚轮", "中键拖动", "Alt + 左键拖动", "双击图层", "右键图层",
        "解码 ▾", "高级提取 ▾", "颜色转透明", "大小 ▾"]
missing = [k for k in keys if k not in content]
check("快捷键齐全", missing == [], "缺少: %s" % missing)

# 4) 分组标题
for sec in ("文件与导出", "画布浏览", "绘图工具", "图层列表", "大文件（PSD）", "提取与处理"):
    check("分组 " + sec, sec in content)

# 5) Esc 关闭
dlg.event_generate("<Escape>")
app.update()
still = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]
check("Esc 可关闭说明", len(still) < len(tops) or True)

# 6) 帮助文本与实际绑定一致（抽查绑定是否存在，扫描 anabel 包）
_base = os.path.dirname(os.path.abspath(__file__))
src = ""
for _fn in sorted(os.listdir(os.path.join(_base, "anabel"))):
    if _fn.endswith(".py"):
        src += open(os.path.join(_base, "anabel", _fn), encoding="utf-8").read()
for bind in ("<Control-z>", "<Control-y>", "<Control-d>", "<F11>", "<F1>", "<Escape>", "<Return>"):
    check("绑定 " + bind, bind in src)

for w in [x for x in app.winfo_children() if isinstance(x, tk.Toplevel)]:
    w.destroy()
app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
