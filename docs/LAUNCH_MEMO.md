# WeReview GitHub 开源离线客户端发布备忘录 (`LAUNCH_MEMO`)

> **路线调整说明**：由于**微信读书 API 禁止提供对外服务**，本项目放弃公网多租户网站、账号登录、100 积分池、在线收款与 Cloudflare Workers 云端托管方案，全面回归 **100% 本地离线客户端（Local-First + BYOK）+ GitHub 开源分发** 路线。

---

## 一、产品定位与合规边界

- **纯本地运行**：服务端仅绑定 `127.0.0.1`（随机进程令牌 + `Host`/`Origin` 校验），所有阅读数据、题库、作答记录、日志仅保存在用户本机 SQLite 数据库中。
- **BYOK（自带密钥）**：用户自行填写本人合法获取的微信读书个人 API Key 与个人 AI API Key，密钥写入 **macOS 系统钥匙串**（不落入 `localStorage` 明文），不经任何中心服务器中转。
- **规避对外代理与资金风险**：不搭建公共转发网关、不托管第三方密钥、不涉及代收款与个人账号分润。

---

## 二、GitHub 开源发布前准备清单

- [x] **开源协议（`LICENSE`）**：已添加根目录 `LICENSE`（MIT License，`Copyright (c) 2026 Xiang Hanwen`）。
- [x] **合规与免责声明**：已在 `README.md` 与应用内「关于 WeReview」明确说明：WeReview 为纯本地学习工具，仅供个人整理与温习自有笔记，不提供账号代管或公共 API 代理服务。
- [x] **仓库敏感信息清查**：已核查 Git 历史、工作区与 `.gitignore`，确认无个人 API Key、无硬编码个人路径、无 `data/`、`.env`、`dist/`、`*.log`、`.workbuddy/` 等敏感文件被追踪。
- [x] **社区与治理文件**：已补齐 `CHANGELOG.md`、`CONTRIBUTING.md`、`SECURITY.md` 以及 `.github/ISSUE_TEMPLATE/` 与 `.github/PULL_REQUEST_TEMPLATE.md`。
- [ ] **完善 `README.md` 视觉展示**：补充 3–4 张客户端实际运行截图或演示动图（主页、答题页、数据统计页）。
- [x] **更新检查地址与远程仓库对接**：已将 `version.py` 中 `DEFAULT_UPDATE_FEED_URL` 配置为 `https://api.github.com/repos/nevergonna-github/-Readview/releases/latest` 并绑定本地 `origin` 远程（待用户执行 `git push` 与发布 `v0.2.0` Release）。

---

## 三、打包、签名与分发（GitHub Releases）

### 1. macOS 客户端（主力）
- 构建脚本 `desktop/build_app.sh` 已内嵌纯 Python 依赖至 `Contents/Resources/backend/vendor/`，用户无需手动 `pip install requests`。
- **无 Apple Developer 账号（$99/年）阶段**：在 GitHub Release 说明中写清首次打开方法（右键 → 打开，或在终端执行 `xattr -cr /Applications/WeReview.app`），同时说明源码运行方式。
- **有开发者账号后**：在 GitHub Actions 配置 `CODESIGN_IDENTITY` 与公证环境变量，自动产出已签名公证的 `.dmg` 安装包。

### 2. Windows / Linux 用户兼容
- 现阶段在 `README.md` 提供「Python 3.11+ 源码一键启动 + 浏览器访问本地地址」离线方案；后续视 Star/Issue 反馈再评估 PyInstaller 或跨平台桌面壳打包。

---

## 四、无埋点推广与用户反馈闭环

由于放弃云端中心服务与数据埋点，改用开源社区轻量反馈机制：
- **GitHub Issues 模板**：区分 Bug 反馈、体验建议与题型质量反馈，提示附带导出的脱敏日志（`导出日志 (.log)`）。
- **GitHub Discussions & Releases**：沉淀常见配置 FAQ（如 API 获取、钥匙串权限、数据备份恢复）与版本更新说明。
- **社区推广渠道**：通过少数派、V2EX、即刻、小红书等分享实际复习体验、界面截图与动图，吸引真实阅读用户试用并回流 GitHub Star。

---

## 五、成本核算（近乎零成本）

| 项目 | 成本估算 | 说明 |
|---|---|---|
| 云服务器 / Workers / 云数据库 | **¥0 / 月** | 全流程用户本机运行 |
| AI 免费积分补贴 | **¥0 / 月** | 用户自带 API Key（或免 Key 演示模式） |
| 代码托管与 CI / Releases | **¥0 / 月** | GitHub 公开仓库免费额度 |
| Apple Developer 账号（可选） | **$99 / 年（约 ¥700）** | 仅用于消除 macOS Gatekeeper 首次打开提示，初期非必需 |

---

## 六、后续本地体验打磨备忘

- [ ] 持续优化命题质量（Prompt 调优、错题与薄弱点复盘闭环）
- [ ] 评估是否补充无微信读书 API 时的离线笔记导入（Markdown / 文本粘贴导入）
- [ ] 评估标准 SM-2 记忆曲线与复习节奏提醒（详见 `docs/AUDIT_TRACKER.md`）
- [ ] 补充基础自动化质量检查与发布前手动冒烟清单
