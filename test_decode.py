import os
import tempfile, sys, os, time, tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = tempfile.mkdtemp(prefix='anabel_')
_BIG_PSD = os.environ.get('ANABEL_BIG_PSD', r'B:\wargame\Europe1984\cold war 1983 set.psd')
import numpy as np
from PIL import Image
import map_editor as m

PASS, FAIL = [], []
def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + detail if detail else ""))

app = m.MapEditor(); app.update()

# 1) 解码菜单存在且四项
items = [app.decode_menu_obj.entrycget(i, "label")
         for i in range(app.decode_menu_obj.index("end") + 1)]
check("解码菜单四项", items == ["当前图层 → 原分辨率", "视野内图层 → 原分辨率",
                              "全部图层 → 原分辨率（很慢）", "停止解码"], str(items))

# 2) 普通导入 PSD（小文件）后解码到 1.0
import psd_io
W, H = 400, 300
src = [{"name": "底", "img": Image.new("RGBA", (W, H), (240, 235, 220, 255)),
        "offset": (0, 0), "visible": True, "opacity": 1.0, "group": None},
       {"name": "红", "img": Image.new("RGBA", (120, 90), (200, 40, 40, 255)),
        "offset": (50, 40), "visible": True, "opacity": 1.0, "group": None}]
p1 = os.path.join(_TMP, '_d1.psd')
psd_io.write_psd(p1, W, H, src)
app._psd_import_worker(p1, {"max_side": 0, "only_visible": False, "max_layers": 0})
t1 = time.time()
while time.time() - t1 < 20 and app._loading:
    app._pump_decode(); app.update()
check("小文件解码完成", not app._loading)
check("图层为原分辨率", all(L.scale >= 0.999 for L in app.layers),
      str([round(L.scale, 3) for L in app.layers]))

# 3) 大 PSD：先预览精度，再按原分辨率解码当前层
PSD = _BIG_PSD
if os.path.exists(PSD):
    t0 = time.time()
    app._psd_import_worker(PSD, {"max_side": 0, "only_visible": True, "max_layers": 0})
    t1 = time.time()
    while time.time() - t1 < 60 and app._loading:
        app._pump_decode(); app.update()
    scales = sorted({round(L.scale, 3) for L in app.layers})
    check("大文件预览精度解码", all(s <= 0.251 for s in scales), str(scales[:4]))
    check("预览时非 1x1", all(L.img.width > 1 for L in app.layers))

    app.active = len(app.layers) - 1
    before = app.layers[app.active].scale
    t2 = time.time()
    app.decode_active_full()
    took = time.time() - t2
    check("当前层升到原分辨率", app.layers[app.active].scale >= 0.999,
          "%.1fs %.2f -> %.2f" % (took, before, app.layers[app.active].scale))

    # 视野内解码（限定一个很小的区域，避免真跑几十层）
    app.zoom = 0.02
    app.decode_view_full()
    t3 = time.time()
    while time.time() - t3 < 20 and app._loading:
        app._pump_decode(); app.update()
    check("视野内解码可执行", True)
    app.cancel_decode()
    check("停止解码", not app._loading)
    try:
        os.remove(p1)
    except Exception:
        pass
else:
    print("     (跳过：找不到大 PSD)")

app.destroy()
print()
print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
if FAIL: print("失败：", FAIL)
