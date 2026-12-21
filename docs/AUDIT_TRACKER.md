# WeReview 安全与工程审阅追踪清单 (`AUDIT_TRACKER`)

本文档记录对静态代码审阅报告的核实结果、本轮已修复项以及暂缓演进项的留存原因与后续触发条件。

---

## 一、本轮已验证并修复的问题

| 类别 | 问题摘要 | 修复方案与落点 |
|---|---|---|
| 高危 · 信任边界 | 本地 HTTP 接口零鉴权、无 Host/Origin 校验、`/api/db/restore` 允许简单请求 | `server.py` 引入 `BoundedWeReviewServer` 每进程随机 `auth_token`（注入 `static/index.html` meta 并经 `X-WeReview-Token` 校验）；增加 `Host`/`Origin` 白名单拦截 DNS 重绑定与跨站请求；`/api/db/restore` 限制仅接受 `application/octet-stream` 或 `application/json` 且强制显式确认头/字段及无活跃任务校验；公开只读探针收口为 `GET /api/health`（`desktop/WeReviewApp.swift` 对齐）；全站导出/备份链接改走带令牌 `Blob` 下载（`static/js/api.js`、`static/js/main.js`）。 |
| 高危 · DB 恢复原子性 | `restore_db_from_bytes` 直接覆盖活动库、未校验高版本 schema、无活跃任务互斥与旧备份清理 | `db/core.py` 对齐 `_INIT_LOCK` 互斥，新增 `PRAGMA user_version > SCHEMA_VERSION` 拒绝保护；在 `db_path.parent` 同文件系统临时文件写入并执行 `PRAGMA wal_checkpoint(TRUNCATE)`、清理 stale `-wal/-shm` 后通过 `os.replace` 原子替换；自动保留最近 5 份 `wereview-pre-restore-*.db` 备份；`server.py` 拒绝后台任务运行期间恢复库。 |
| 高危 · 迁移并发与连接开销 | 30+ 公开 DB 函数频繁重开连接执行 `init_db()`、`executescript()` 隐式提交、`_connect()` 重复设 WAL | `db/core.py` 将 `_migrate_v1`/`_rebuild_notes_with_chapter_fk`/`_migrate_v2` 全部改为显式 `conn.execute(...)` 语句序列并在 `init_db()` 中使用 `_INIT_LOCK` + 单一 `BEGIN IMMEDIATE ... COMMIT` 事务；引入按 `(st_dev, st_ino, st_ctime_ns)` 索引的文件级初始化缓存；将 `PRAGMA journal_mode = WAL` 移出 `_connect()` 仅在初始化执行。 |
| 高危 · AI 预算守卫 | 并发先查后记导致竞态超限、默认值为 0 等于关闭、UTC 日切导致北京时间早 8 点前计入前一日 | `db/usage.py` 将每日预算默认阈值（未配置时）设为 `dailyCallLimit=200` / `dailyCostLimitUsd=5.0`（保留用户显式写 `0` 为不限），日统计改为本地时区零点起算；`ai/llm_client.py` 增加 `_BUDGET_LOCK` + 在途额度预占槽 `_INFLIGHT_RESERVATIONS`，在记账完成后释放，彻底堵住并发超支竞态。 |
| 中危 · 外部调用健壮性 | 无重试/退避/并发限流、并发度分散硬编码 | `weread_client.py` 集中管理网关并发度与限流间隔（`_GATEWAY_SEMAPHORE` + 最小请求间隔），对 `Timeout`/`ConnectionError`/HTTP `429/502/503/504` 增加指数退避重试（绝不重试鉴权与业务 `errcode`），支持 `WEREVIEW_WEREAD_SKILL_VERSION` 环境变量覆盖；`ai/llm_client.py` 增加同样瞬态退避重试并支持 `cancel_event.wait` 可中断退避，同时清除 `_http_post` 测试缝。 |
| 中危 · 同步失败静默降级 | `_safe_shelf`/`_safe_readdata` 捕获错误直接返回 `{}` | `services/sync_service.py` 记录告警日志、写入 `summary["warnings"]`、在存在警告时将 `sync_runs.status` 标记为 `partial` 并记录 `error_message`；前端 `static/js/jobs.js` 弹出可见提示。 |
| 中危 · 重启残留后台任务 | `background_jobs` 启动无孤儿清理 | `db/jobs.py` 与 `services/job_service.py` 新增 `fail_orphaned_jobs()`，在 `server.create_server()` 启动时自动将遗留 `queued/running/cancelling` 任务标为 `SERVER_RESTARTED` 失败。 |
| 中危 · 钥匙串旁路 | 保存钥匙串后输入框仍留明文并随每次请求发送 | `static/js/views/settings.js` 保存至钥匙串成功后立即清空密码输入框并同步清空键状态。 |
| 中危 · 更新检查 SSRF/SemVer | 接收任意 `feedUrl`、预发布号当数字比大小 | `server.py` 忽略前端传来的 `feedUrl`；`services/update_service.py` 强制 HTTPS + 域名白名单 + 拒绝内网/环回 IP + 禁止重定向，并实现 SemVer 2.0 预发布版本比较（`1.2.3-beta.4 < 1.2.3`）。 |
| 技术债 · CSV 公式注入/HTTP 限流/依赖上限 | CSV 单元格未转义公式前缀、`ThreadingHTTPServer` 无连接上限与超时、`requirements.txt` 无上限 | `services/export_service.py` 转义 `= + - @ \t \r` 开头文本；`server.py` 增加 `timeout=30` 与 32 并发信号量上限；`requirements.txt` 收紧为 `requests>=2.31.0,<3.0.0`。 |

---

## 二、暂缓 / 无法在本轮解决的事项（保留与记录）

| 编号 | 事项 | 原因说明与后续触发条件 |
|---|---|---|
| D-1 | **标准 SM-2 算法（0–5 评分）与记忆状态迁出 `questions` 表** | 将二档得分扩为 0–5 质量分需要调整前端答题后自评交互；将间隔/熟练度解耦挂靠到 `notes` / 知识单元需要升级 SQLite Schema 至 v5 并设计跨题迁移规则，超出本轮“安全与工程加固”边界。 |
| D-2 | **独立 Domain 层与 Repository 抽象接口** | ✅ **已分阶段落地（`onion-A`–`onion-F`）**：已按“轻量洋葱”方案抽出零依赖 `domain/`（`errors` / `scheduling` / `scoring` / `pool` / `question` / `normalizer` / `dedup`），定义 `application/ports.py` 协议与 `infrastructure/` 适配器（`sqlite/`、`weread/`、`http_client`、`keychain`），并由 `bootstrap.py` 统一装配；`tests/test_architecture.py` 豁免清单已清零。 |
| D-3 | **LLM 真实网络调用过程中的 Socket 中途强行中断** | `requests.post(..., timeout=90)` 在阻塞读取期间无通用跨线程安全中断机制（`ThreadPoolExecutor` 无法安全杀线程）；当前已在重试退避阶段接入 `cancel_event.wait()`，完整请求中途取消需后续切换为流式 SSE 分块读取（`stream=True`）后逐 chunk 检查取消标志。 |
| D-4 | **跨进程持久化任务队列** | 本地单用户桌面应用关闭后后台 Python 子进程随之退出，引入 Celery/独立 Worker 进程反而增加打包与运维复杂度；当前“启动时清理孤儿任务”已满足状态一致性需求。 |
| D-5 | **第三方接口版本耦合与精准计费限制** | 微信读书 `SKILL_VERSION` 取决于外部网关兼容策略（本轮已抽取环境变量可配，同时保留 `upgrade_info` 提示通道）；OpenAI 兼容接口部分中转站不返回 `usage` 或真实账单金额，本地基于 `len/2.2` 与价格表的估算仍为近似值，实际扣费以 API 提供商控制台为准。 |
| D-6 | **CI 质量门禁深化与前端 JS 单元测试框架** | 当前前端未引入 Node/Vitest 等额外构建依赖，保持原生 ES Module 零编译直出（由 `test_frontend_smoke.py` + macOS `jsc -m` 验证）；后续如需前端逻辑单测与 `ruff`/`mypy` 门禁，可单独规划开发依赖链。 |
