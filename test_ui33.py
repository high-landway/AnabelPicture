import os, sys, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()

def collect(w, out):
    for c in w.winfo_children():
        out.append(c)
        collect(c, out)

widgets = []
collect(app.top_bar, widgets)
btns, menus = [], []
for w in widgets:
    try:
        if w.winfo_class() == "Button":
            btns.append(w.cget("text"))
        elif w.winfo_class() == "Menubutton":
            menus.append(w.cget("text"))
    except Exception:
        pass

print("功能栏按钮:", btns)
print("功能栏菜单:", menus)

check("高级提取菜单", "高级提取 ▾" in menus)
check("大小菜单", "大小 ▾" in menus)
check("窗口菜单", "窗口 ▾" in menus)
check("旧的四个按钮已移除", not any(t in btns for t in
      ("图像大小…", "画布大小…", "适应窗口", "全屏 F11")), str(btns))
check("导出仍在按钮上", "导出…" in btns)

def items(menu_obj):
    return [menu_obj.entrycget(i, "label") for i in range(menu_obj.index("end") + 1)]

check("大小菜单项", items(app.size_menu_obj) ==
      ["图像大小…（缩放内容）", "画布大小…（不缩放内容）"], str(items(app.size_menu_obj)))
check("窗口菜单项", items(app.window_menu_obj) ==
      ["适应窗口", "全屏 / 退出全屏 (F11)"], str(items(app.window_menu_obj)))
check("高级提取菜单项", items(app.extract_menu_obj) ==
      ["提取河流…", "提取国界…", "提取海岸线…"], str(items(app.extract_menu_obj)))

# 菜单命令可执行
app.window_menu_obj.invoke(0)   # 适应窗口
check("适应窗口可执行", True)
app.window_menu_obj.invoke(1)   # 全屏
app.update()
check("全屏切换", bool(app.attributes("-fullscreen")))
app.window_menu_obj.invoke(1)
app.update()
check("退出全屏", not bool(app.attributes("-fullscreen")))

# 布局是否溢出
app.update()
rightmost = 0
for w in widgets:
    try:
        if w.winfo_class() in ("Button", "Menubutton"):
            rightmost = max(rightmost, w.winfo_x() + w.winfo_width())
    except Exception:
        pass
check("功能栏不溢出", rightmost <= app.winfo_width(),
      "最右=%d 窗口宽=%d" % (rightmost, app.winfo_width()))

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
