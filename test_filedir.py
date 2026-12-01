import os, sys, os, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

# 清理上次记录，模拟首次运行
app = m.MapEditor(); app.update()
try:
    os.remove(app.last_dir_path())
except Exception:
    pass
app.last_dir = None

init = app.fd_initdir()
print("首次默认目录:", init)
check("默认不是用户主目录", os.path.normcase(init) != os.path.normcase(os.path.expanduser("~")), init)
check("默认是程序目录", os.path.normcase(os.path.abspath(init)) == os.path.normcase(os.path.abspath(m.MapEditor.app_dir())))

# 模拟用户选了一个文件
target = os.path.join(m.MapEditor.app_dir(), "map_editor.py")
app.remember_dir(target)
check("记住目录", os.path.normcase(app.fd_initdir()) == os.path.normcase(os.path.dirname(target)))
check("目录已落盘", os.path.exists(app.last_dir_path()))
print("落盘内容:", open(app.last_dir_path(), encoding="utf-8").read())

# 新实例应读回
app.load_last_dir()
check("重新载入", os.path.normcase(app.last_dir) == os.path.normcase(os.path.dirname(target)))

# 确认所有对话框调用都走了包装（源码级检查：扫描整个 anabel 包）
pkg_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anabel")
src = ""
for fn in sorted(os.listdir(pkg_dir)):
    if fn.endswith(".py"):
        src += open(os.path.join(pkg_dir, fn), encoding="utf-8").read()
check("无遗漏的直接调用", src.count("filedialog.askopenfilename(") == 1 and src.count("filedialog.asksaveasfilename(") == 1,
      "ask_open=%d ask_save=%d" % (src.count("self.ask_open("), src.count("self.ask_save(")))

# 目录不存在时回退
app.last_dir = r"Z:\不存在的目录"
check("无效目录回退", os.path.isdir(app.fd_initdir()))

try:
    os.remove(app.last_dir_path())
except Exception:
    pass
app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
