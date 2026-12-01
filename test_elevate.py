import os
import tempfile, sys, os
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix='anabel_')
_BIG_PSD = os.environ.get('ANABEL_BIG_PSD', r'B:\wargame\Europe1984\cold war 1983 set.psd')
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

print("当前进程是否管理员:", m.is_admin())

# 1) --selftest 不触发提权
sys.argv = ["map_editor.py", "--selftest"]
try:
    m.ensure_admin()
    check("--selftest 不提权", True)
except SystemExit:
    check("--selftest 不提权", False, "被提权逻辑退出")

# 2) --no-elevate 不触发提权
sys.argv = ["map_editor.py", "--no-elevate"]
try:
    m.ensure_admin()
    check("--no-elevate 不提权", True)
except SystemExit:
    check("--no-elevate 不提权", False, "被提权逻辑退出")

# 3) 管理员环境下 ensure_admin 直接返回
sys.argv = ["map_editor.py"]
if m.is_admin():
    try:
        m.ensure_admin()
        check("已是管理员时直接继续", True)
    except SystemExit:
        check("已是管理员时直接继续", False)

# 4) 兜底代码确实删除（扫描 anabel 包）
_pkg = os.path.join(_HERE, "anabel")
src = ""
for _fn in sorted(os.listdir(_pkg)):
    if _fn.endswith(".py"):
        src += open(os.path.join(_pkg, _fn), encoding="utf-8").read()
check("写盘兜底已删除", "write_guard" not in src and "report_write_result" not in src)
check("导出目录兜底已删除", 'os.path.join(self.app_dir(), "导出")' not in src)

# 5) 导出仍然正常（正常路径）
from PIL import Image, ImageDraw
app = m.MapEditor(); app.update()
img = Image.new("RGBA", (160, 120), (240, 235, 220, 255))
app.doc_w, app.doc_h = 160, 120
app.layers = [m.Layer("底", img)]
app.active = 0
app.refresh_layers()
p = os.path.join(_TMP, '_elev_test.png')
app.export_png(p)
check("导出正常", os.path.exists(p))
os.remove(p)

# 6) 失败时弹窗而不是静默
popups = []
m.messagebox.showerror = lambda *a, **k: popups.append(a)
out = app.export_png(r"Z:\nope\x.png")
check("失败返回 None", out is None)
check("失败有错误弹窗", len(popups) == 1, str(popups))

try:
    os.remove(app.last_dir_path())
except Exception:
    pass
app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
