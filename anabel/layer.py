"""AnabelPicture — Layer 数据类"""
from __future__ import annotations


class Layer:
    """图层：img 只保存自身内容（可能是画布的一小块），offset 是它在文档中的左上角。"""

    def __init__(self, name, img, offset=(0, 0)):
        self.name = name
        self.img = img            # RGBA，尺寸 = 内容大小，不一定是整幅画布
        self.offset = (int(offset[0]), int(offset[1]))
        self.visible = True
        self.opacity = 1.0
        self.mask = None          # L 模式蒙版（与 img 同尺寸）：255=可画，0=禁止
        self.group = None         # 所属组名（PSD 导出用）
        self.version = 0          # 内容版本（缓存失效用）
        self.loader = None        # 延迟解码函数（PSD 图层）
        self.pending = False      # 尚未解码
        self.scale = 1.0          # 已解码比例（1.0 = 全分辨率）

    def box(self):
        w, h = self.img.size
        if getattr(self, "pending", False) and getattr(self, "_want_size", None):
            w, h = self._want_size
        return (self.offset[0], self.offset[1],
                self.offset[0] + w, self.offset[1] + h)
