# WeReview：一个好软件应该是什么架构

> 本文分三部分：① 软件架构的通用知识 ② 按 WeReview 的定位，理想架构是什么样 ③ 我们现在做到哪、哪里该改、哪里缺失。
> 现状判断来自对代码的阅读，没读到的地方会标"未核实"。
> 本文是开发路线的参考文档，随项目推进应更新；最后更新：2026-12-16（`v0.2.0`：已完成路由表、`services/`、`ai/` 拆分、`static/js/` ES Modules、Keychain、后台任务、AI 用量与去重、导出导入、CI 与依赖内嵌打包）。
> 相关文档：[../README.md](../README.md)（功能与使用说明）、[./RELEASE_GUIDE.md](./RELEASE_GUIDE.md)（签名公证与打包）。

---

## 一、先建立概念：软件为什么要"分层"

最小实现跑通后，代码会越长越乱。"架构"就是**规定每段代码该放哪、谁能调用谁**，让你改一处不会牵动全局。

核心原则只有几条：

| 原则 | 白话 | 违反的症状 |
|---|---|---|
| **关注点分离** | 一段代码只做一件事（显示、业务规则、存数据分开） | 改个按钮要动数据库代码 |
| **单一职责** | 一个文件/函数一个理由被修改 | 4000 行的 `app.js` |
| **依赖方向** | 上层依赖下层，下层不知道上层 | 数据库层居然 import 了 HTTP 相关代码 |
| **接口稳定、实现可换** | 对外函数签名不变，内部随便重写 | 换个 AI 厂商要改十几处 |
| **可测试** | 不联网、不开界面也能测核心逻辑 | 测试要真启动服务器 |

### 经典分层（几乎所有应用都是这几层）

```mermaid
flowchart TD
    UI["表现层 Presentation<br/>界面：页面、按钮、图表"]
    API["接口层 API / Controller<br/>收请求、校验参数、返回 JSON"]
    SVC["服务层 Service（业务逻辑）<br/>出题、组卷、判分、同步编排"]
    DOM["领域模型 Domain<br/>书、笔记、题目、作答 这些'概念'及规则"]
    REPO["数据访问层 Repository<br/>SQL 读写"]
    EXT["外部适配层 Adapters<br/>微信读书客户端、AI 客户端"]
    DB[("SQLite 数据库")]
    UI --> API --> SVC
    SVC --> DOM
    SVC --> REPO --> DB
    SVC --> EXT
```

- **接口层（路由）**：只做"翻译"——把 HTTP 请求变成函数调用。*路由表*就是"网址 → 处理函数"的对照表，替代一长串 `if path == ...`。
- **服务层**：真正的"业务"。例如"组一套卷子"=按方案从题库抽题、不够就让 AI 补出、记录会话。它**不关心**请求从哪来、数据怎么存。
- **数据访问层**：只管 SQL。业务层说"给我这本书的笔记"，不写 SQL。
- **适配层**：把外部世界（微信读书、各家 AI）包起来，业务层只面对统一接口。换厂商只改适配器。

---

## 二、WeReview 的定位与理想架构

**定位**：本地优先的个人工具——把微信读书的划线/想法，变成 AI 命制的复习题，并追踪记忆效果。

由此推出几个关键特性：
1. **本地优先、单用户**：数据在自己电脑，不需要账号体系、不需要服务器集群。
2. **数据来自外部且会变**：需要"同步"，且要处理增量、失败、重复。
3. **AI 不可靠**：输出可能格式错、内容错、超时、花钱。
4. **含密钥**：微信读书 Key、AI Key 是敏感信息。
5. **长期使用**：数据会累积，需要迁移、备份、不能丢。

### 理想的整体结构

```mermaid
flowchart LR
    subgraph 桌面壳
      MAC["macOS App (Swift+WKWebView)"]
    end
    subgraph 前端
      V["视图模块：首页/日期/书/主题/统计/测验"]
      S["状态管理 + API 封装"]
    end
    subgraph 后端
      R["路由表 + 参数校验 + 统一错误"]
      SV["服务层<br/>SyncService / QuizService / GradingService / StatsService"]
      RP["仓储层 db/*"]
      AD["适配器：WeReadClient / LLMClient"]
      JOB["后台任务：同步、批量出题"]
    end
    MAC --> V --> S --> R --> SV
    SV --> RP --> DB[("SQLite")]
    SV --> AD --> WX["微信读书"]
    AD --> LLM["AI 模型"]
    SV --> JOB
```

### 理想架构的"十个维度"逐一解释

**1. 前端结构**：按视图/功能拆成多个模块（ES Modules），共用"API 封装""状态""组件"。现在不必上 React/Vue；但一旦单文件过大，至少按功能拆文件。

**2. 接口设计**：路由表、参数校验、统一的错误格式（如 `{ok:false, code, message}`）、统一状态码；接口按资源命名并有版本意识。

**3. 服务层**：业务规则集中处。例如"判分规则""题池分类（新题/错题/收藏）""同步策略"各有归属，HTTP 层和数据库层都不含业务判断。

**4. 数据层**：
- 表设计规范化 + 外键 + 索引；
- **迁移（migration）**：版本号递增，升级可重复执行、不丢数据；
- **备份/恢复**、完整性检查；
- 全文检索（FTS5）。

**5. 外部集成（适配器）**：超时、重试、限流、退避；错误分类（密钥无效 vs 网络 vs 对方挂了）；响应结构校验。

**6. AI 工程**（对本项目最特殊的一层）：
- **提示词管理**：版本化、与代码分离，便于迭代；
- **结构化输出校验**：模型返回的 JSON 必须校验，失败要重试或降级；
- **成本/用量记录**：token、调用次数；
- **质量闭环**：题目有问题可申诉/反馈 → 反过来改进（我们已有申诉雏形）；
- **去重**：避免对同一条笔记反复出同样的题。

**7. 后台任务**：同步和批量出题耗时长，应做成"提交任务 → 轮询进度/可取消"，而不是让一个 HTTP 请求卡几分钟。

**8. 配置与密钥**：密钥存系统钥匙串（macOS Keychain）而非明文文件/浏览器 localStorage；配置有统一入口与默认值。

**9. 可观测性**：结构化日志（写文件、分级别）、错误可追溯、应用内"诊断/导出日志"，方便排障。

**10. 工程化**：版本控制（git）、自动化测试（单元+集成+前端冒烟）、依赖锁定、一键打包、签名公证、自动更新、文档（README + 架构说明）。

**+ 复习算法（产品核心，不只是工程）**：真正的"温习"需要间隔重复（如 SM-2 / FSRS）：根据你答对/答错决定"这条笔记什么时候再考你"。这是把"出题工具"变成"记忆系统"的关键。（本项目底层已实现 SM-2 字段与更新，见第三部分。）

---

## 三、我们现在的状态

### ✅ 已经做了（而且不错）

| 方面 | 现状 |
|---|---|
| 功能闭环 | 同步 → 浏览 → 出题 → 作答 → 批改 → 统计，已跑通 |
| 题型丰富 | 单选/多选/不定项/判断/填空/问答；填空、问答有评分细则 |
| 题库与组卷 | 题池、抽题、方案（schemes）、测验会话 |
| 复习调度雏形 | 题目带 SM-2 字段，作答后自动更新下次复习时间（`db/quiz.py: record_attempt`） |
| 运维接口 | `GET /api/db/health` 健康检查、`GET /api/db/backup` 在线热备份 |
| 版本控制与文档 | git 已建立；README 已更新 |
| 质量机制 | 答错追问、申诉（`respond_to_appeal`）、收藏 |
| 数据层 | SQLite + FTS5 全文检索；**有版本化迁移（v1→v3）**；备份导出、健康检查 |
| 模块化 | `db/`、`ai/`、`services/`、`static/js/` 各自分层，保留旧入口薄兼容层 |
| 外部适配 | `weread_client.py`、`ai/llm_client.py` 独立；多厂商预设；演示模式（免 Key） |
| 后台任务与并发 | `services/job_service.py` 异步队列+进度条+取消；`services/sync_service.py` 线程池同步 |
| 桌面分发 | Swift 壳 + 内嵌 `vendor/` 依赖 + entitlements/签名公证脚本 + dmg |
| 安全存储 | macOS 系统钥匙串（`services/keychain_service.py`）+ 测试内存后端隔离 |
| 本地优先 | 默认只监听 `127.0.0.1`，数据在本机，支持备份与安全 `.db` 恢复 |
| 工程与测试 | 36 个测试用例按 6 模块拆分（含纯服务单测与前端冒烟）+ GitHub Actions CI |

### 🔧 需要改进（已全部在 `v0.2.0` 落地）

| 问题 | 状态与落地方式 |
|---|---|
| **`server.py` 的 if 链路由** | ✅ **已完成**：改造成声明式 `GET_ROUTES` / `POST_ROUTES` 路由表与统一调度 `_handle_exception` |
| **没有真正的服务层 & `ai_client` 过胖** | ✅ **已完成**：新增 `services/`（`quiz_service`、`grading_service`、`reading_service`、`stats_service`、`sync_service`、`keychain_service`、`job_service`、`export_service`、`update_service`）；`ai_client.py` 拆为 `ai/`（`llm_client`、`prompts`、`normalizer`、`dedup`、`grader`、`generator`） |
| **`app.js` 单文件约 4500 行** | ✅ **已完成**：拆分为 15 个原生 ES Module 文件（`static/js/*` 与 `static/js/views/*`），消除重复函数定义 |
| **错误处理不统一** | ✅ **已完成**：新增 `errors.py`（`AppError`、`ValidationError`、`AuthMissingError`、`NotFoundError`、`AIBudgetExceededError`），统一返回 `{ok:false, code, message, error}` |
| **同步是阻塞调用** | ✅ **已完成**：`services/job_service.py` + `/api/jobs*` + 前端 `#globalJobBanner` 异步进度条与取消 |
| **日志仅有 `print`** | ✅ **已完成**：新增 `app_logging.py`（`RotatingFileHandler` 写 `<data_dir>/logs/wereview.log`）+ `GET /api/logs` / `/api/logs/export` |
| **API Key 明文存 localStorage** | ✅ **已完成**：`services/keychain_service.py` 使用 macOS `/usr/bin/security`；前端 `savePreferences` 不再写明文密钥并自动迁移清理旧缓存 |
| **测试偏窄** | ✅ **已完成**：拆分为 `tests/test_{weread,ai,db,services,server,frontend_smoke}.py`（共 36 用例） |

### ❌ 缺失（进度更新：4–12 已完成，保留 1–3 与 13 为后续产品待办）

1. **完整的复习闭环**（产品层待办）：底层已有 SM-2 字段与 `record_attempt` 调度；后续待补专门的「今日复习」到期清单、笔记粒度状态与 FSRS 评估。
2. **学习计划与提醒**（产品层待办）：每日目标、到期复习数、系统通知。
3. **AI 提示词版本管理与评测**（产品层待办）：固定评测样本集与多版本效果对比（提示词已集中到 `ai/prompts.py`）。
4. ~~**AI 用量/成本统计与上限保护**~~ ✅ 已实现：`ai_usage_logs` 表（Schema v4）、模型价格估算、`AIBudgetExceededError` 每日 Token/费用/次数预算上限与前端统计/设置面板。
5. ~~**题目去重与质量打分**~~ ✅ 已实现：`ai/dedup.py`（题干 2-gram + SequenceMatcher 去重、已有题干反注提示词、0–100 质量评分 `quality_score` 与答题页质量角标）。
6. ~~**密钥安全存储**~~ ✅ 已实现：`services/keychain_service.py`（macOS 系统钥匙串 + 隔离内存测试后端 + `/api/secrets/*`）。
7. ~~**后台任务系统**~~ ✅ 已实现：`background_jobs` 表 + `services/job_service.py` + `/api/jobs*` 队列/进度/取消。
8. ~~**数据导出/导入**~~ ✅ 已实现：`services/export_service.py` 支持 Anki (`.tsv`) / CSV / Markdown / JSON 导出、JSON 幂等导入与 `POST /api/db/restore` 安全恢复（含恢复前自动备份）。
9. ~~**自动更新、代码签名与公证基础设施**~~ ✅ 已实现：`services/update_service.py` + `/api/app/check-update` + `desktop/WeReview.entitlements` + `build_app.sh` 的 `CODESIGN_IDENTITY` / `--notarize` 支持（发布时填入自有 Developer ID 证书即可启用）。
10. ~~**依赖与运行环境打包**~~ ✅ 已实现：`desktop/build_app.sh` 离线内嵌 `vendor/` 纯 Python 依赖并支持 `--pyinstaller` 可选单文件后端，`WeReviewApp.swift` 自动注入 `PYTHONPATH`。
11. ~~**CI 自动化**~~ ✅ 已实现：[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) 在 Ubuntu 与 macOS 双平台自动跑编译、单测/集成/前端冒烟与打包校验。
12. ~~**无障碍/键盘快捷键/暗色模式**~~ ✅ 已实现：`static/js/a11y_theme.js` + `styles.css` 完整 `[data-theme="dark"]`、`:focus-visible`、`.skip-link`、`aria-live` 播报、弹窗焦点恢复及全套快捷键（`?`、`Esc`、`⌘/Ctrl+,`、`1–4`、`Enter`、`F`）。
13. **多设备同步**（远期阶段可不做）：本地优先应用的跨设备冲突合并。

---

## 四、建议路线图（按"性价比"排序）

```mermaid
flowchart TD
    A["阶段0 · 地基 ✅ 完成<br/>git、README、统一错误码、结构化日志"] --> B["阶段1 · 后端整理 ✅ 完成<br/>路由表、services/、ai/ 拆分、AI 用量与去重"]
    B --> C["阶段2 · 稳定性与安全 ✅ 完成<br/>后台任务队列+取消、Keychain 钥匙串、导出/恢复"]
    C --> D["阶段3 · 前端与工程化 ✅ 完成<br/>ES Modules 拆包、暗色/快捷键/无障碍、36 用例 CI、依赖内嵌"]
    D --> E["阶段4 · 产品闭环（下一阶段）<br/>今日复习入口、笔记粒度调度、提示词评测集"]
```

**为什么这个顺序**：先保底（git/测试）→ 再整理后端（因为新功能都要往里加）→ 再稳定性 → 然后做最有价值的产品功能 → 前端拆分可与之并行 → 最后分发。每个阶段都应该**小步提交、测试通过后再进下一步**。

> [!TIP]
> 学习这套概念不需要一次吃透。遇到具体改动时，问自己三个问题：**这段代码属于哪一层？它依赖了不该依赖的东西吗？能不能不开界面不联网就测它？** 这三问覆盖了架构思想的大半。

## 五、术语小词典

- **路由（Route）**：网址到处理函数的映射。
- **服务层（Service）**：放业务规则的代码层。
- **仓储/数据访问层（Repository/DAO）**：专管数据库读写。
- **适配器（Adapter）**：把外部系统包成统一接口。
- **迁移（Migration）**：给已有数据库升级结构的脚本。
- **幂等**：同一操作重复执行结果一样（同步、迁移都应如此）。
- **重试/退避**：失败后等一会再试，间隔逐次拉长。
- **可观测性**：靠日志/指标知道系统内部发生了什么。
- **CI**：代码一提交就自动跑测试的流水线。
- **间隔重复**：按遗忘曲线安排下次复习时间的算法。

---

## 六、洋葱架构版（已于阶段 A–F 分步落地）

依赖只能**由外向内**，内层永远不知道外层的存在；`tests/test_architecture.py` 通过 Python `ast` 自动校验全部依赖规则（`LEGACY_ALLOWLIST` 已清零）：

```mermaid
flowchart TB
    BOOT["bootstrap.py (Composition Root / 主入口)"]
    subgraph OUTER["外层"]
      IF["interface/http/<br/>common · security · handler_base · endpoints · app"]
      INFRA["infrastructure/<br/>sqlite/ · weread/ · http_client · keychain · *_repositories · weread_gateway"]
    end
    subgraph MID["中层"]
      APP["application/ + services/<br/>ports(Protocol) · context · ai/ · 用例服务"]
    end
    subgraph CORE["核心"]
      DOM["domain/<br/>errors · question · scheduling · scoring · pool · normalizer · dedup"]
    end
    BOOT --> IF
    BOOT --> INFRA
    BOOT --> APP
    IF --> APP
    IF --> DOM
    INFRA -. 实现 Protocol 端口 .-> APP
    INFRA --> DOM
    APP --> DOM
```

### 硬性依赖规则
- **`domain/`**：零外部依赖（不得 import `requests` / `sqlite3` / `http` / `urllib` / `socket` / `subprocess` 及任何其他业务层）。
- **`application/` 与 `services/`**：只能依赖 `domain/`（及共享内核 `app_logging`），不得直接 import `requests` / `sqlite3` / `infrastructure` / `interface`。
- **`infrastructure/`**：可依赖 `domain/`、`application/ports.py`（实现 `Protocol` 端口），集中收口 SQLite、微信读书网关、LLM HTTP、系统钥匙串。
- **`interface/http/`**：只能依赖 `application/`、`services/` 与 `domain/`，不得越过应用层直连 `infrastructure/`。
- **`bootstrap.py`**：唯一允许同时依赖各层的组装点与启动入口（旧入口 `server.py`、`weread_client.py`、`ai_client.py`、`sync_service.py`、`db/__init__.py`、`ai/__init__.py` 均仅保留向后兼容薄垫片）。

### 分阶段提交记录
- `onion-A`：AST 架构依赖测试（`tests/test_architecture.py`）与 SM-2 / 题池特征测试（`tests/test_characterization.py`）。
- `onion-B`：抽出 `domain/` 纯领域内核（零外部依赖）。
- `onion-C1` / `onion-C2`：定义 `application/ports.py` 与 `infrastructure/` 适配器，通过 `bootstrap.configure_default()` 注入依赖。
- `onion-D`：LLM 调用统一经 `HttpClient` 端口。
- `onion-E1` / `onion-E2`：新增 `settings` / `scheme` / `system` 用例并拆分 `server.py` 至 `interface/http/`。
- `onion-F`：目录物理落位（`infrastructure/sqlite/`、`infrastructure/weread/`、`application/ai/`），主入口迁至 `bootstrap.py`，`LEGACY_ALLOWLIST` 清零，同步 CI、构建脚本与文档。
