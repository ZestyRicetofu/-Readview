<p align="center">
  <img src="docs/brand/assets/readview-lockup-horizontal.svg" alt="书问 Readview" width="320" />
</p>

<h1 align="center">书问 Readview</h1>

<p align="center">
  <strong>来自书中的问题，书写新的问题。</strong><br />
  本地优先（Local-First + BYOK）的微信读书笔记 AI 温习桌面客户端，让每一次划线都沉淀为真正掌握的长期记忆。
</p>

<p align="center">
  <a href="https://github.com/nevergonna-github/-Readview/releases"><img src="https://img.shields.io/github/v/release/nevergonna-github/-Readview?label=Release&color=1F5246" alt="Release" /></a>
  <a href="https://github.com/nevergonna-github/-Readview/actions/workflows/ci.yml"><img src="https://github.com/nevergonna-github/-Readview/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-5A635E" alt="Platform" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-D4862F" alt="License: MIT" /></a>
</p>

<p align="center">
  <a href="https://github.com/nevergonna-github/-Readview/releases">Releases 下载</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#api-配置byok-模式">API 配置</a> ·
  <a href="docs/CHANGELOG.md">更新日志</a> ·
  <a href="docs/ARCHITECTURE_GUIDE.md">架构说明</a>
</p>

---

## 为什么是「书问 Readview」

很多人读完一本书、划满几百条笔记，合上书后却只剩下“好像看过”的熟悉感。**书问 Readview** 旨在把被动的阅读摘录转化为**主动回忆（Active Recall）**。

---

## 核心功能一览

### 1. 多维温习入口与阅读日历联动

支持将微信读书书架、章节、划线/想法与阅读时长增量同步至本地数据库，并提供三种温习切入方式：

- **按日期复习**：内置月度阅读日历与阅读时长热力点，支持按最近 1 / 3 / 7 / 14 / 30 天、全部笔记或自定义日期区间筛选，并联动高亮日历与对应读书记录。
- **按书目复习**：按书架与章节快速聚焦单本好书的笔记脉络。
- **按主题复习**：支持按书籍一级分类筛选，结合本地 FTS5 全文检索精准定位知识点。
- **新手引导与零门槛试玩**：首次启动提供 5 步交互导览与内置样例答题；未配置大模型 API Key 时可开启「免 Key 演示模式」先体验完整出题与答题流程。

![按日期复习与阅读日历](docs/screenshots/review-by-date.png)

---

### 2. 智能组卷、多题型 AI 命题与质量评分

告别千篇一律的背诵卡片，按你的笔记内容与难度偏好实时生成高质量测验：

- **6 种题型覆盖**：支持单选题、多选题、不定项选择题、判断题、填空题与简答/问答题，可自由搭配题量配额与难度档位（基础回顾 / 理解应用 / 深度思辨）。
- **4 类题池与出题方案库**：支持从**新题**、**错题**、**收藏**、**原题**四个题池灵活抽取，并可保存多套自定义出题方案一键开测。
- **防重复与间隔重复（SM-2）**：命题时自动注入历史题干防重复，为每道题标注来源章节与 `0–100` 质量评分；内建 SM-2 间隔重复算法，错题与到期题自动优先召回。
- **引文按需回看**：答题时默认折叠「引用的笔记原文」，先独立思考再展开核对，避免“看一眼就以为会了”。

![AI 实时命题与答题反馈](docs/screenshots/quiz-correct.png)

---

### 3. 清晰反馈、AI 错题答疑与申诉机制

做错题才是温习最有价值的时刻，软件围绕“纠偏与理解”打造了完整闭环：

- **红绿色弱友好设计**：通过图标（`✓` / `✕`）、实线与虚线边框、文字标签及结果横幅多通道区分对错，清晰直观。
- **结构化 AI 答疑**：答错后点击「答疑」，AI 会结合原笔记逐条拆解“你的作答为什么不对”以及“为什么标准答案更准确”，帮你真正理顺逻辑。
- **题库质量共治**：支持一键**收藏**好题，对存疑题目可发起**申诉**复核或作废，持续净化个人题库。

![错题反馈与结构化 AI 答疑](docs/screenshots/quiz-ai-clarify.png)

---

### 4. 数据统计中心（阅读统计 & 答题统计双视角）

用清晰直观的数据面板量化你的阅读投入与知识留存：

- **阅读统计**：汇总本周 / 本月 / 今年 / 总计阅读时长、有效阅读天数、书架藏书与笔记库规模，呈现月度阅读日历、每日时长趋势柱状图、单书阅读时长排行以及分类 / 时段 / 作者偏好。

![阅读统计面板](docs/screenshots/stats-reading.png)

- **答题统计与使用足迹**：记录软件陪伴天数、累计活跃天数、连续使用与启动同步次数，并通过近 14 天答题趋势、按题型（选择 / 判断 / 填空 / 问答）与按难度档位的正确率 / 均分分布，帮助你一眼看清知识盲区。

![答题统计与使用足迹](docs/screenshots/stats-quiz.png)

---

### 5. 本地优先、隐私安全与多格式导出

- **100% 本地数据存储**：所有书目、笔记、题库与统计数据均保存在本机 SQLite 数据库中，仅监听 `127.0.0.1` 并附带进程令牌校验，支持健康检查、热备份与安全恢复，不经过任何第三方中转服务器。
- **系统级密钥保护（BYOK）**：微信读书与大模型 API Key 通过系统安全存储（macOS 系统钥匙串 / Windows DPAPI）加密保存，不留存浏览器明文缓存；同时内置每日 AI 用量与费用预算上限保护。
- **多格式导出与跨平台体验**：支持将个人题库导出为 **Anki (`.tsv`)**、**CSV**、**Markdown** 与 **JSON** 快照；提供浅色 / 深色主题切换与完整键盘快捷键操作，支持 macOS 与 Windows 桌面端。

---

## 快速开始

### 方式一：直接下载安装包（推荐）

前往 [GitHub Releases](https://github.com/nevergonna-github/-Readview/releases) 下载对应平台安装包：

- **macOS**：`WeReview.dmg`
  - 首次打开若遇未公证提示，可右键应用 →「打开」，或在终端执行 `xattr -cr /Applications/WeReview.app`。
- **Windows**：`WeReview.exe`
  - 基于 Edge WebView2 运行；首次打开若遇 SmartScreen 提示，点击「更多信息」→「仍要运行」。

### 方式二：从源码运行

```bash
git clone https://github.com/nevergonna-github/-Readview.git
cd -Readview
pip install -r requirements.txt
python3 bootstrap.py
```

默认监听 `http://127.0.0.1:8765`。

---

## API 配置（BYOK 模式）

首次使用可在「设置 → API 与连接」中配置以下两项密钥（应用内也提供分步图文教程）：

- **微信读书 API Key（`WEREAD_API_KEY`）**：用于读取书架、阅读时长、划线与想法并增量同步至本地 SQLite。支持保存在系统钥匙串 / DPAPI，也支持通过本机环境变量自动识别。
- **AI 模型 API Key**：兼容 OpenAI `/chat/completions` 协议，内置 **DeepSeek**、**OpenAI**、**通义千问 Qwen**、**Moonshot Kimi**、**Google Gemini**、**OpenRouter** 预设，也支持本地模型（如 Ollama）与自定义 Base URL。暂不想填 Key 时可先开启「免 Key 演示模式」体验流程。

---

## 本地打包与测试

```bash
# 打包 macOS 客户端与 DMG
bash desktop/build_app.sh --dmg

# 打包 Windows 可执行文件
pwsh -File desktop/build_windows.ps1

# 运行单元、集成、架构与前端冒烟测试（56 项）
python3 -B -m unittest discover -s tests -v
```

---

## 目录结构

```text
├── bootstrap.py    # 入口与依赖组装
├── src/            # 洋葱分层后端（domain / application / services / infrastructure / interface）
├── static/         # 前端资源（ES Modules、M3 响应式布局与品牌图标）
├── desktop/        # macOS / Windows 宿主与打包脚本
├── tests/          # 单元、集成、架构与前端冒烟测试
├── docs/           # 架构说明、更新日志、发版指南、品牌资源与截图
└── .github/        # CI / Release 工作流与社区模板
```

---

## 支持作者（可选）

书问 Readview 是一款完全免费、本地优先的开源软件。如果你是在校大学生且尚未认证微信读书学生身份，可以通过下方专属邀请链接零成本支持项目维护——**你将获得 30 天微信读书付费会员权益，作者也会获得 10 天权益**。

> 注意：微信读书活动链接**仅支持在微信内打开**。请复制下方链接，粘贴发送至微信「文件传输助手」或任意聊天窗口后点击打开：

```text
https://weread.qq.com/misc-next/student-auth?fromVid=522405021&fromExtInfo=Ekd1GAEtN0xf4Da660CTn5AQ3UbBzXGE0CncDtt3Uj6k54Un3117I38Kn99n9IM1OO6dU7Iw
```

完全自愿；若你非在校学生或已完成认证，直接忽略并正常使用即可。

---

## 声明、致谢与协议

- **合规与免责声明**：书问 Readview 为纯本地自带密钥（BYOK）工具，不托管用户账号，也不提供公共 API 代理或代管服务；请遵守微信读书及相关 AI 服务商的使用条款。
- **技术栈与致谢**：Python · SQLite（WAL / FTS5）· Requests · Swift / WebKit · pywebview · 微信读书 `weread-skills`
- **相关文档**：[参与贡献](.github/CONTRIBUTING.md) · [安全政策](.github/SECURITY.md) · [发版指南](docs/RELEASE_GUIDE.md) · [更新日志](docs/CHANGELOG.md)
- **开源协议**：[MIT License](LICENSE) © 2026 Xiang Hanwen
