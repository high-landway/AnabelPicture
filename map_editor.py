"""AnabelPicture — 地图 / 兵棋制图编辑器

入口文件：只做启动与向后兼容的再导出，实现见 anabel/ 包。
"""
from __future__ import annotations

import os
import sys

# 程序目录下自带的第三方库（libs\）优先，避免依赖 C 盘的 Python 环境
_LIBS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "libs")
if os.path.isdir(_LIBS_DIR) and _LIBS_DIR not in sys.path:
    sys.path.insert(0, _LIBS_DIR)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk                                    # noqa: E402
from tkinter import messagebox, filedialog              # noqa: E402  (测试会用到这两个名字)

from anabel import MapEditor, Layer, APP_TITLE          # noqa: E402
from anabel import is_admin, ensure_admin               # noqa: E402
from anabel.const import BG, PANEL, LINE, INK, DIM, CYAN, MAG  # noqa: E402
from anabel.const import NATO, WP, NEU, SEA             # noqa: E402
from anabel.selftest import run as _selftest            # noqa: E402
from anabel import core as _core                        # noqa: E402


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    ensure_admin()
    app = MapEditor()
    app.mainloop()
