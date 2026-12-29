# 书问 Readview — 品牌视觉系统与开发交接规范（v1.1）

本文档为原 `ReadView` 更名为 **「书问 Readview」** 后的视觉识别系统（VI）规范与工程交接指南，供后续设计与开发同学直接落地使用。

---

## 1. 品牌内核与设计优先级

### 品牌命名解读
- **书问**：一重含义是**来自书中的问题**（将阅读划线与想法转化为可检验的提问），二重含义是**书写新的问题**（主动追问、批注与思考的延展）。
- **Readview**：一重含义是化用 **Review**（温故知新与间隔重复），二重含义是 **Read + View**（借助 AI 赋能，为个人阅读打开全新的观察视角）。

### 设计目标排序（严格按优先级执行）
1. **有辨识度（核心）**：放弃常规问号、写实书本或 AI 四角星等具象元素堆叠，以**建筑感极简书框 + 右上取景框断口 + 单条琥珀高亮线**建立克制、高级且一眼可辨的几何轮廓。
2. **极简风格**：全图形仅由**等宽几何线框与横竖短线**构成（瑞士现代主义网格风格），无渐变修饰、无多余装饰，在 16px 到 1024px 任意尺寸下均保持清晰锐利。
3. **与主题相关（抽象几何转译）**：
   - 竖长圆角方框 + 左侧单竖线（书脊）→ **抽象之书（书 / Read）**
   - 右上角刻意留出的断口折角 → **取景框与视窗（AI 赋予的新 View）**
   - 书页内的三道横线与中段**琥珀高亮线** → **从书中提炼的关键问题，以及落笔书写的新问题（书问）**

---

## 2. 目录与资产清单

```text
docs/visual/brand/
├── BRAND_GUIDELINES.md               # 本规范与交接文档
├── tokens.css                        # 可直接合入 static/styles.css 的 CSS 变量
├── assets/
│   ├── readview-mark.svg             # 浅色背景标准图形标（松烟青线框 + 琥珀高亮线）
│   ├── readview-mark-inverted.svg    # 深色背景反白图形标（宣纸白线框 + 琥珀高亮线）
│   ├── readview-app-icon.svg         # 1024×1024 桌面端图标源矢量（macOS / Windows）
│   ├── readview-favicon.svg          # 64×64 小尺寸网页 Favicon 专用矢量
│   └── readview-lockup-horizontal.svg# 横排中英组合标准标志（书问 Readview）
└── previews/
    ├── app-icon-concept.jpg          # 1:1 桌面应用图标视觉效果参考图
    └── brand-identity-sheet.jpg      # 16:9 品牌标志、反白态与色板总览参考图
```

---

## 3. 标志使用规范

- **几何结构比例（基于 `512×512` 网格）**：
  - 书框外廓：`304×352`（圆角 `32`，线宽 `24`），左侧书脊分割线占整体宽度的约 `1/5`。
  - 右上角视窗断口：顶边与右边均保留 `32`–`36` 单位的等距留白，保持呼吸感与辨识度。
  - 页内横线：3 道等距横线（上长、中长琥珀高亮、下略短），视觉居中于右页区域。
- **最小安全留白（Clearspace）**：标志四周留白不小于书脊栏宽度。
- **最小显示尺寸**：
  - 图形标单独使用（如 Favicon / 菜单栏）：不小于 `16×16px`（16–32px 场景请优先使用线宽经过光学加粗的 `readview-favicon.svg`）。
  - 横排组合标（`readview-lockup-horizontal.svg`）：高度不小于 `28px`。
- **禁止事项**：
  - 禁止封闭右上角的视窗断口，或随意增减书页内的横线数量。
  - 禁止添加问号、星星、灯泡等具象元素破坏极简几何语言。
  - 正文与 UI 标题统一写作 **书问 Readview**，不拆词为 `Read View`。

---

## 4. 色彩系统

延续原项目静谧护眼的书房配色，微调对比度以适配浅色/暗色毛玻璃界面及红绿色弱友好规范（完整 CSS 变量见 [`tokens.css`](./tokens.css)）：

| 角色 | 名称 | 浅色模式 | 暗色模式 | 主要用途 |
| --- | --- | --- | --- | --- |
| 主色 | 松烟青 Pine Ink | `#1F5246` | `#3D8B78` | 图标底色、主按钮、高亮划线、活跃热力格 |
| 深衬底 | 墨松深绿 Deep Pine | `#153930` | `#122E27` | 图标渐变底色、深色卡片反白底 |
| 点睛色 | 问光琥珀 Warm Amber | `#D4862F` | `#E5A04C` | 标志高亮横线、收藏、书签、AI 新视角强调 |
| 纸面底 | 宣纸暖白 Warm Paper | `#FAF8F3` | `#121715` | 页面主画布（卡片 `#FFFFFF` / `#1A211E`） |
| 墨色字 | 徽墨黑 Dark Ink | `#1C2220` | `#ECE9E2` | 标题与题干正文（次级 `#5A635E` / `#A4ADA8`） |
| 辅助色 | 靛青蓝 Scholar Blue | `#3A6B8C` | `#649BC0` | 统计图表副系列、来源标签 |

---

## 5. 无版权风险开源字体方案

所有推荐字体均采用 **SIL Open Font License 1.1 (OFL)**，免费可商用、无字库版权风险，且字形规整现代：

- **中文主字体**：**思源黑体（Source Han Sans SC / Noto Sans SC）** — 笔画现代克制，与极简几何线框标志高度契合，用于品牌中文字「书问」及界面标题/正文。
  - 如需在原文引用或长文摘要中增加书卷气，可搭配同为 SIL OFL 1.1 的 **思源宋体（Source Han Serif SC / Noto Serif SC）**。
- **英文与数字主字体**：**Inter**（SIL OFL 1.1）— 清晰规整；统计数字、日期与 Token 计数统一启用 `font-variant-numeric: tabular-nums`。
- **代码与路径**：**JetBrains Mono**（SIL OFL 1.1）回退至系统 `SF Mono` / `monospace`。
- **Web 离线优先原则**：本项目为 100% Local-First，建议直接采用系统回退栈或仅打包本地静态 WOFF2 子集，避免依赖外部在线字体 CDN。

---

## 6. 后续开发替换清单（Developer Handoff Checklist）

后续开发者执行品牌更名与视觉落地时，建议按以下清单依次替换：

1. **桌面图标生成（`desktop/make_icon.py`）**
   - 将 `render_base_icon()` 替换为基于 `docs/visual/brand/assets/readview-app-icon.svg`（或用 Pillow 按本规范中的等宽线框坐标直接绘制 1024×1024 PNG）生成 `AppIcon.icns`（macOS）与 `AppIcon.ico`（Windows）。
2. **macOS 原生壳（`desktop/ReadViewApp.swift` & `desktop/build_app.sh`）**
   - 更新窗口标题为 `书问 Readview`；
   - 更新内置启动加载页（`showLoadingPage`）中的 `.mark` 徽标为 `readview-mark-inverted.svg`，背景色同步为 `#FAF8F3`。
   - 如需同步变更 Bundle Name / Bundle ID（如 `com.readview.desktop`），请注意兼容迁移旧钥匙串条目（`com.readview.desktop`）与旧数据目录（`~/Library/Application Support/ReadView`），避免老用户升级后丢失配置与数据库。
3. **Web 界面与样式（`static/index.html` & `static/styles.css`）**
   - 将 `<title>` 更新为 `书问 Readview`，引入 `readview-favicon.svg` 作为 `<link rel="icon" type="image/svg+xml">`。
   - 顶栏/侧栏品牌区替换为 `readview-lockup-horizontal.svg`（或内联 SVG 以支持浅/暗色模式自动切换）。
   - 将 `docs/visual/brand/tokens.css` 中的色彩与字体变量合并到 `static/styles.css`。
4. **文档与打包配置**
   - 同步更新 `README.md`、`desktop/build_windows.ps1`、`.github/workflows/release.yml` 中的应用显示名称与发布包命名。
