# 书问 Readview

来自书中的问题，书写新的问题。 · [Releases 下载](https://github.com/nevergonna-github/-Readview/releases) · [更新日志](docs/CHANGELOG.md) · [架构说明](docs/ARCHITECTURE_GUIDE.md)

本地优先（Local-First + BYOK）的微信读书笔记 AI 温习桌面客户端，支持 macOS 与 Windows。

## 核心功能

- **多维温习**：按日期（阅读日历）、按书目（章节筛选）、按主题（FTS5 全文检索）。
- **AI 命题与题库**：单选 / 多选 / 不定项 / 判断 / 填空 / 问答；题池抽题、去重评分、方案库。
- **色弱友好答题**：图标 + 边框线型 + 文字多通道反馈；引用原文默认折叠；AI 答疑与申诉。
- **数据统计双 Tab**：阅读统计（时长/日历/偏好）+ 答题统计（使用足迹/趋势/题型难度/历史记录）。
- **新手引导**：首次启动自动导览 + 内置交互样例试玩 + 免 Key 演示模式。
- **本地安全与导出**：`127.0.0.1` + 进程令牌；macOS 钥匙串 / Windows DPAPI；SQLite 备份恢复、Anki/CSV/MD/JSON 导出。

## 快速开始

### 安装包（推荐）

前往 [GitHub Releases](https://github.com/nevergonna-github/-Readview/releases) 下载对应安装包：

- **macOS**：`WeReview.dmg`（未公证首次打开：右键 → 打开，或 `xattr -cr /Applications/WeReview.app`）
- **Windows**：`WeReview.exe`（基于 Edge WebView2；首次遇 SmartScreen：更多信息 → 仍要运行）

### 源码运行

```bash
pip install -r requirements.txt
python3 bootstrap.py
```

默认监听 `http://127.0.0.1:8765`。

### 本地打包与测试

```bash
bash desktop/build_app.sh --dmg   # macOS
pwsh -File desktop/build_windows.ps1  # Windows
python3 -B -m unittest discover -s tests -v  # 56 项测试
```

## 目录结构

```text
├── bootstrap.py    # 入口与依赖组装
├── src/            # 洋葱分层后端（domain / application / services / infrastructure / interface）
├── static/         # 前端资源与品牌图标
├── desktop/        # macOS / Windows 宿主与打包脚本
├── tests/          # 单元、集成、架构与前端冒烟测试
├── docs/           # 架构、发版、审计与更新日志
└── .github/        # CI/Release 工作流与社区模板
```

## 声明与协议

- **合规**：纯本地自带密钥工具，不托管账号或提供公共 API 代理；请遵守微信读书及 AI 服务商条款。
- **致谢**：Python · SQLite (WAL / FTS5) · Requests · Swift / WebKit · pywebview · `weread-skills`
- **文档**：[参与贡献](.github/CONTRIBUTING.md) · [安全政策](.github/SECURITY.md) · [发版指南](docs/RELEASE_GUIDE.md)
- **协议**：[MIT License](LICENSE) © 2026 Xiang Hanwen
