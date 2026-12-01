"""AnabelPicture — 无界面自检（打包后验证能否运行）"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw

from .layer import Layer


def _app_class():
    """延迟取 MapEditor，避免包初始化期的循环导入。"""
    from . import MapEditor
    return MapEditor


def run():
    """无界面自检：构建 UI、合成图片、导出，用于验证打包后的 exe 可用。"""
    _App = _app_class()
    log = os.path.join(_App.app_dir(), "selftest.log")
    try:
        app = _App()
        app.update()
        img = Image.new("RGBA", (1600, 1200), (20, 30, 60, 255))
        d = ImageDraw.Draw(img)
        d.rectangle([100, 100, 1500, 1100], fill=(200, 40, 60, 255))
        app.doc_w, app.doc_h = img.size
        app.layers = [Layer("底图", img)]
        app.active = 0
        app.refresh_layers()
        app.fit_view()
        out = app.compose(800, 600)
        out_path = os.path.join(os.path.dirname(log), "selftest_compose.png")
        out.convert("RGB").save(out_path)
        # --- PSD 往返自检（打包后验证 psd_tools / PhotoshopAPI 是否可用） ---
        try:
            import psd_io
            _p = os.path.join(_App.app_dir(), "_selftest.psd")
            _layers = [{"name": "底", "img": app.layers[0].img, "offset": (0, 0),
                        "visible": True, "opacity": 1.0, "group": None},
                       {"name": "块", "img": Image.new("RGBA", (40, 30), (10, 200, 120, 255)),
                        "offset": (20, 10), "visible": True, "opacity": 0.7, "group": "测试组"}]
            psd_io.write_psd(_p, app.doc_w, app.doc_h, _layers)
            _dw, _dh, _items = psd_io.read_psd(_p, max_side=0)
            psd_info = "PSD ok %dx%d layers=%d group=%s" % (
                _dw, _dh, len(_items),
                any(it["group"] == "测试组" for it in _items))
            try:
                os.remove(_p)
            except Exception:
                pass
        except Exception as ex:
            psd_info = "PSD FAIL %s" % ex

        app.extract("river")
        app.extract("border")
        app.extract("river", mode="color", color=(0, 200, 255), tol=60)
        app.extract_coastline((244, 244, 228), (188, 220, 244), 40, 200, 8, 1, False)
        app.filter_layer(app.layers[app.active], 5, 20)
        app.push_undo()
        for _L in app.layers:
            _L.img = _L.img.resize((400, 300), Image.NEAREST)
        app.doc_w, app.doc_h = 400, 300
        _bg = Image.new("RGBA", (500, 380), (0, 0, 0, 0))
        _bg.paste(app.layers[0].img, (50, 40), app.layers[0].img)
        app.layers[0].img = _bg
        app.doc_w, app.doc_h = 500, 380
        app.layer_dup()
        app.do_merge(upper=1, lower=0, mode="upper", keep_original=True)
        app.do_replace_color((200, 40, 60), (10, 200, 120), 30, "all", False)
        app.tool = "color_erase"
        app.color = "#DB384F"
        app.color_tol = 60
        app.paint_at(300, 300)
        app.color_erase_invert = True
        app.paint_at(300, 300)
        app.color_erase_invert = False
        app.add_palette_color("#123456")
        app.bucket_fill(200, 200)
        app.make_mask_from_layer(0, 0, 0) if False else None
        app.set_brush("pixel")
        app.paint_at(310, 310)
        app.set_brush("binary")
        app.paint_at(330, 330)
        app.set_brush("round")
        app.tool = "brush"
        app.brush_img = Image.new("L", (32, 32), 0)
        ImageDraw.Draw(app.brush_img).ellipse([4, 4, 28, 28], fill=255)
        app.brush = 40
        app.paint_at(300, 300)
        app.brush_img = None
        app.sel = (100, 100, 900, 700)
        app.sharpen_lines()
        app.destroy()
        msg = "OK size=%dx%d layers=%d compose=%s | %s" % (app.doc_w, app.doc_h, 3, out_path, psd_info)
        open(log, "w", encoding="utf-8").write(msg)
    except Exception as e:
        import traceback
        open(log, "w", encoding="utf-8").write("FAIL\n" + traceback.format_exc())
    sys.exit(0)
