"""AnabelPicture — 地图 / 兵棋制图编辑器（按职责拆分实现，组装为单一 MapEditor）"""
from __future__ import annotations

import tkinter as tk

from .const import (APP_TITLE, BG, PANEL, LINE, INK, DIM, CYAN, MAG,
                    NATO, WP, NEU, SEA, is_admin, ensure_admin)
from .layer import Layer
from .core import CoreMixin
from .view import ViewMixin
from .paint import PaintMixin
from .layers import LayersMixin
from .image_ops import ImageOpsMixin
from .selection import SelectionMixin
from .psd_ops import PsdMixin
from .files import FilesMixin
from .text import TextMixin


class MapEditor(CoreMixin, ViewMixin, PaintMixin, LayersMixin,
                ImageOpsMixin, SelectionMixin, PsdMixin, FilesMixin,
                TextMixin, tk.Tk):
    """图像编辑器主窗口；各功能见对应 Mixin。"""


__all__ = ["MapEditor", "Layer", "APP_TITLE", "is_admin", "ensure_admin"]
