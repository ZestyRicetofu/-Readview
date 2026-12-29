# 书问 Readview — 专精角色分工与协作手册

> 本文档为 ReadView 5 类专精 Agent 角色的长期上下文基准。每次长对话压缩、新开任务或跨角色协作时，请先对照本手册确认职责边界、技术约束与产品品味。

---

## 1. 项目现状基线

- **产品名称**：书问 Readview（正文与标题统一写为 `书问 Readview`，不拆词为 `Read View`）
- **作者与仓库**：`Xiang Hanwen` · `https://github.com/ZestyRicetofu/-Readview`
- **产品定位**：本地优先（Local-First + BYOK）的微信读书笔记 AI 温习桌面客户端（因微信读书 API 禁止对外提供服务，坚持纯离线客户端路线，不做账号/云端积分系统）
- **当前版本与基线**：`v0.3.0`，最新视觉集成提交 `174c605`，全量测试 `64/64` 通过，已构建 `dist/ReadView.app` 与 `dist/ReadView.dmg`
- **已落地里程碑**：
  - 全仓品牌统一（`WeReview` → `ReadView`），无旧名残留
  - Phase 1/2 视觉重构（清除雪帽与旧蓝/绿硬编码色值，确立 L0–L3 表面材质、85/12/3 配色、三档画布宽度、思源宋体阅读层与书脊质感）
  - 35 枚无 Emoji SVG 图标/空态插画/徽章体系已接入（`docs/visual/icons/` 与 `static/icons/`、`static/js/icons.js`）
  - 「推荐复习」已前置至温习二级页（3 条外置 JSON 规则 + 统一优先分函数，UI 隐藏优先分）
  - 微信读书书城检索（`/store/search` V3）与书籍详情弹窗已上线

---

## 2. 全员共同铁律

1. **沟通风格**：坦诚清晰、心平气和、直击事实，杜绝夸张语气和空泛吹捧。
2. **信任用户直觉**：
   - 界面文案保持克制、自然，**禁止把开发讨论中的实现细节或操作说教写进 UI 文案**（例如不写“点击可拖动/自动吸附”“当场答疑 Agent”等过度解释性字样）。
3. **视觉与无障碍红线**：
   - 严守 [BRAND_GUIDELINES.md](visual/brand/BRAND_GUIDELINES.md) 与 [UI_UPGRADE_AND_ICON_BRIEF.md](visual/UI_UPGRADE_AND_ICON_BRIEF.md)：宣纸暖白 `#FAF8F3`（暗色 `#121715`）、松烟青 `#1F5246`（暗色 `#3D8B78`）、问光琥珀 `#D4862F`（暗色 `#E5A04C`）、徽墨黑 `#1C2220`（暗色 `#ECE9E2`）。
   - 严禁重新引入高饱和 Emoji、糖果色渐变卡片、遗留系统蓝 `#0071e3` 或冬季雪帽装饰。
   - 答对 / 答错 / 部分正确必须绑定独立几何图标，保持红绿色弱友好。
4. **架构与安全底线**：
   - 严守 [ARCHITECTURE_GUIDE.md](ARCHITECTURE_GUIDE.md) 分层依赖：`src/domain/` 保持零 IO，改动必须通过 `tests/test_architecture.py`。
   - 保护本地服务安全边界：随机启动 Token（`X-ReadView-Token`）、Host/Origin 校验、Keychain/DPAPI 密钥存储、CSV 公式注入转义、原子化数据库备份恢复。
5. **Git 与工作区纪律**：
   - 未获用户明确指令，**不得执行 `git push`**。
   - 不误提交未跟踪的 `docs/promo/` 与已忽略的 `dist/`。
   - 任何代码改动交付前，至少跑通与管辖范围相关的测试；跨模块改动跑全量 `python3 -B -m unittest discover -s tests -v`（测试包含 localhost 绑定）。

---

## 3. 五类专精角色与目录边界

| 角色 | 管辖目录（写入权） | 禁止越界 | 关键参考文档 |
|---|---|---|---|
| **前端与视觉实现（Frontend & Visual）** | `static/`、`docs/visual/` | 不直接改动 `src/` 业务逻辑与打包脚本 | `docs/visual/brand/BRAND_GUIDELINES.md`、`docs/visual/UI_UPGRADE_AND_ICON_BRIEF.md`、`docs/visual/ICON_SAMPLE_REVIEW.md`、`static/js/icons.js` |
| **命题与 AI 策略（AI & Pedagogy）** | `src/ai/`、`src/domain/review_recommendations.py`、`src/domain/review_recommendation_rules.json`、`src/domain/scoring.py`、`src/domain/scheduling.py` | 不直接修改前端 DOM/CSS 与数据库表结构 | `src/ai/llm_client.py`、`src/domain/review_recommendations.py`、`src/domain/review_recommendation_rules.json` |
| **后端数据与同步（Backend & Data）** | `src/db/`、`src/services/`、`src/clients/`、`src/server.py` | 不直接修改 `static/` 视觉样式与 `desktop/` 打包配置 | `docs/ARCHITECTURE_GUIDE.md`、`docs/AUDIT_TRACKER.md`、`src/server.py`、`src/db/core.py`、`src/clients/weread_client.py` |
| **客户端与发版（Desktop & Release）** | `desktop/`、`.github/workflows/`、`README.md`、`docs/CHANGELOG.md`、`docs/RELEASE_GUIDE.md` | 不直接改动业务接口、AI Prompt 与前端视图逻辑 | `desktop/ReadViewApp.swift`、`desktop/build_app.sh`、`desktop/build_windows.ps1`、`.github/workflows/ci.yml`、`.github/workflows/release.yml` |
| **质量与安全验收（QA & Reviewer）** | `tests/`（只读审查全部业务代码） | 不直接编写业务功能代码；发现问题输出带文件行号的结论与修复建议 | `docs/AUDIT_TRACKER.md`、`tests/test_architecture.py`、`tests/test_frontend_smoke.py`、`tests/test_server.py` |

---

## 4. 协作流程

1. **主控定契约**：需求跨多端时，由主对话先明确 API 字段、DOM ID、数据表字段或规则 JSON 结构，再按目录所有权并行派发。
2. **各司其职**：涉及契约外文件的改动，应先回报主对话协调，避免多个角色同时编辑同一文件（如 `static/styles.css` 或 `src/server.py`）。
3. **独立验收**：重大改动合入前，交由 **质量与安全验收** 角色做只读审查并核验测试覆盖与安全边界。
4. **本地提交规范**：提交信息简短克制，只描述最终结果，不堆砌过程说明。
