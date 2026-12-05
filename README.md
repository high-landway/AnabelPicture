# AnabelPicture

[![tests](https://github.com/high-landway/AnabelPicture/actions/workflows/tests.yml/badge.svg)](https://github.com/high-landway/AnabelPicture/actions/workflows/tests.yml)

一款面向**地图绘制与兵棋制图**的轻量图像编辑器，Windows 桌面程序，单文件源码 + Tkinter 界面，无需安装。

主要特点是**能吃下巨型 PSD**：1.13 亿像素、752 个图层的 197MB PSD，0.4 秒打开、内存几十 MB、按缩放级别逐层解码，同时还能把成果导出成 GameMap 可读的 `.gmap` 地图包。

---

## 功能

### 文件

| 能力 | 说明 |
|---|---|
| 打开图片 | PNG / JPG / JPEG / BMP / TIF / TIFF / WEBP / GIF（8bit、16bit、调色板、灰度、CMYK 均可） |
| **打开 PSD / PSB** | psd-tools 读结构（0.4s），像素按需解码；保留图层组、可见性、不透明度、偏移。PSB（大文档，上限 30 万像素）与 PSD 共用同一套读取路径 |
| **超大 PSD/PSB（≥100MB）** | 打开时提示「先转成缓存包」：转 ZIP 图层包（保留图层，可继续编辑）或 GMAP 瓦片；转一次之后秒开。转换是流式的，逐层解码即写盘 |
| **超大画布（如 43200×21600）** | 不受 psd-tools 默认 4GB 分配预算限制（`ANABEL_PSD_MAX_ALLOC` 可调）；ZIP 预览图封顶 4096 长边，GMAP 超过 4000 万像素自动等比缩放并在 `meta.json` 记录 `exportScale` |
| **打开 .gmap / .zip** | 瓦片地图（可带算子）、AnabelPicture 图层包、纯图片包 |
| 导出 | 一个入口，可选 **PNG / ZIP 图层包 / PSD 或 PSB / GMAP**（按扩展名决定写 PSD 还是 PSB） |
| **高级导出** | 把画面切成 **4 / 9 / 16 / 32 块**，每块写成 PSD，整体打成一个 ZIP（含 manifest.json） |
| 参考图 | 打开、叠加到画布、拖动、滚轮缩放、调透明度 |

### 大图渲染

打开 PSD/PSB 时**默认只解码可见图层**；隐藏图层保持占位，重新显示时才按需解码。

打开任何格式的大图都会自动建立缩放金字塔（mipmap），之后每次重绘只采样到屏幕需要的分辨率，**不再对原图整幅重采样**。

实测（同一台机器，Windows）：

| 文件 | 像素 | 解码 | 首帧 | 之后每帧 | 1:1 |
|---|---|---|---|---|---|
| PNG 54 MB（噪声） | 6000×4500 | 0.12s | 0.13s | **23 ms** | 17 ms |
| PNG 253 MB | 10000×8000 | 0.88s | 0.02s | **18 ms** | 16 ms |
| JPEG 17.6 MB | 6000×4500 | 0.17s | 0.12s | **20 ms** | 16 ms |
| BMP 189 MB | 9000×7000 | 0.21s | 0.28s | **17 ms** | 16 ms |
| WEBP 7.4 MB | 5000×4000 | 0.48s | 0.09s | **18 ms** | 17 ms |
| TIFF 45 MB | 5000×4000 | 0.19s | 0.12s | **20 ms** | 21 ms |

### 巨型文件

- **稀疏图层**：每层只存自身区域 + 偏移，和 PSD 原生存储一致
- **渐进渲染**：先秒开看构图，再后台逐层解码，界面全程可用
- **解码 ▾**：当前图层 / 视野内 / 全部 → 原分辨率
- **低分辨率底板缓存**：752 层时单帧从 440ms 降到 39ms

实测（12288×9216 / 752 层 / 197MB）：

```
打开到可操作   0.4 秒
内存           57 MB
单帧重绘       39 ms
全图渲染       约 17 秒（后台进行）
```

### 绘制

- 画笔 / 橡皮 / **色擦**（独立尺寸与容差，可反选）/ 吸色 / 油漆桶（默认只按当前图层判断边界）
- 笔刷：圆形、像素、二值、自定义（PNG、`.abr`）；右键画笔切换；自建笔刷列表持久化
- **蒙版**：用某图层的线条作限制，笔画严格不越线（可选按线条颜色识别）
- **移动层**（拖动 / 方向键微调 1px，Shift 10px）
- **缩放层**（拖动缩放 / 右键输入精确尺寸，锚点可选中心或左上角）

### 文字

- **文字工具**：点画布任意位置弹出输入框，支持多行、粗体、斜体、行距
- **字体**：自动扫描系统字体（`C:\Windows\Fonts`、用户字体目录、程序目录下 `fonts\`），
  实测本机 **387 个字体文件 / 215 个字体族**，可随时「重新扫描字体」
- **颜色与字号**：字号 6–400，取色器任意颜色；默认字体优先选能显示中文的（微软雅黑等）
- 写入即像素，支持 Ctrl+Z 撤销

### 图像处理

- **高级提取 ▾**：河流 / 国界 / 海岸线（可指定输出颜色）
- 高级筛选（删小碎块、过细线条）
- **颜色转透明**（容差 + 羽化 + 范围）
- 一键换色（支持按线条粗细限定）
- 线条清晰化、图像大小、画布大小、裁剪选区

### 图层

- 左键拖 = 框选多层，Alt+拖 = 调整顺序，双击 = 显隐，右键 = 更多
- 全部显示 / 全部隐藏 / 选中显示 / 选中隐藏
- 向下合并、高级合并（叠加 / 加色 / 相乘…）

---

## 运行

需要 Python 3.10+（开发环境为 3.12 x64）。

```bash
pip install -r requirements.txt
python map_editor.py
```

按 **F1** 或点右下角「说明 / 快捷键」可在程序内查看全部操作。

> 程序启动时会请求管理员权限（UAC），以便导出到任意文件夹。

---

## 打包

```bash
pip install pyinstaller
pyinstaller --noconfirm --onedir --windowed --name AnabelPicture ^
  --collect-all psd_tools --collect-all photoshopapi --collect-all attrs ^
  --collect-submodules numpy ^
  --hidden-import numpy.core --hidden-import numpy.core.multiarray ^
  --hidden-import numpy.core._multiarray_umath ^
  map_editor.py
```

> 图标未随仓库发布（版权原因）。想自定义图标就自己放一个 `appicon.ico`，再加 `--icon appicon.ico`。

产物在 `dist/AnabelPicture/`，整个文件夹可直接复制运行，数据写在同级的 `AnabelPictureData/`。

---

## 测试

25 套、395 项无界面回归测试，直接 `python test_xxx.py`：

```
test_cerase.py         色擦尺寸
test_coloralpha.py     颜色转透明
test_decode.py         原分辨率解码
test_elevate.py        提权逻辑
test_export.py         四种导出格式
test_export_flow.py    导出完整流程
test_features.py       核心功能（笔刷/图层/提取/蒙版/裁剪…）
test_filedir.py        文件对话框起始目录
test_gmap.py           .gmap 结构（瓦片/算子/兜底图）
test_help.py           说明面板
test_layerpanel.py     图层面板与拖动排序
test_layers.py         图层可见性
test_layerscale.py     图层缩放
test_movelayer.py      图层移动
test_open_archive.py   打开 .gmap / .zip
test_psd.py            PSD 读写往返
test_psb.py            PSB 读写往返（probe_psd / 编辑器打开 / 导出 .psb）
test_bigfile.py        超大文件转换缓存包 + 只解码可见图层
test_memory.py         超大画布的内存预算与按需分配
test_v56.py            导出按钮可见性 / 高级导出分块 / 缩放不跳视
test_scale.py          低分辨率图层的显示与导出比例（分块黑块回归）
test_text.py           文字工具（字体扫描/写入/颜色/字号/多行/撤销）
test_bucket.py         油漆桶按当前图层取边界
test_perf.py           大图解码与逐帧重绘性能
test_ui32.py / ui33.py 工具栏布局
```

---

## 目录结构

```
map_editor.py          入口：启动 + 向后兼容的再导出（MapEditor / Layer / is_admin…）
psd_io.py              PSD/PSB 读写（psd-tools 读 / PhotoshopAPI 写，probe_psd 可识别类型）
anabel/
  __init__.py          把下面 8 个 Mixin 组装成单一 MapEditor
  const.py             颜色常量、图标、管理员提权
  layer.py             Layer 数据类（img + offset + mask + group）
  core.py              初始化、界面构建、工具切换、撤销栈、文件对话框
  view.py              画布渲染（compose / mipmap / 底板缓存）与鼠标事件
  paint.py             笔刷、画笔、橡皮、色擦、油漆桶、蒙版
  layers.py            图层面板、多选、排序、合并、图层缩放
  image_ops.py         提取（河流/国界/海岸线）、筛选、换色、清晰化、尺寸
  selection.py         选区、裁剪、复制粘贴
  psd_ops.py           PSD 打开与按需解码
  files.py             打开图片/归档、导出 PNG/ZIP/PSD/GMAP、帮助面板
  text.py              文字工具（字体扫描、插入对话框、写入图层）
  selftest.py          无界面自检
requirements.txt       依赖
test_*.py              回归测试（25 套 / 395 项）
```

实现拆成 Mixin 是为了让每个文件的职责单一；`MapEditor` 仍是唯一的类，所有方法通过 `self` 互通，行为与拆分前一致。

---

## 已知限制

- 图层组在 PSD 导出时按组名重建，不保留嵌套结构
- 文字层、智能对象按当前渲染结果导入为像素，不能编辑文字
- 超大 PSD 在 1:1 时只把**当前图层**解到原分辨率，其余保持低分辨率以保证流畅
- 1 行动力 = N 像素等兵棋规则不在此程序内，属于 GameMap 的职责

---

## 第三方组件

| 组件 | 用途 | 许可证 |
|---|---|---|
| [psd-tools](https://github.com/psd-tools/psd-tools) | 读取 PSD | MIT |
| [PhotoshopAPI](https://github.com/emildohne/photoshopapi) | 写出 PSD | BSD-3-Clause |
| [Pillow](https://python-pillow.org/) | 图像处理 | HPND |
| [NumPy](https://numpy.org/) | 数组运算 | BSD-3-Clause |
| attrs | psd-tools 依赖 | MIT |

各库的许可证全文见 `libs/*.dist-info/licenses/`（若本地存在）或 PyPI。

---

## 许可证

见 [LICENSE](LICENSE)。
