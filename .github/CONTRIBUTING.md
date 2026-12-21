# 参与贡献（Contributing to 书问 Readview）

感谢你关注 **书问 Readview**！无论是修复 Bug、改进交互体验、优化命题 Prompt，还是完善文档，都非常欢迎提交 Issue 或 Pull Request。

## 本地开发环境

### 环境要求
- Python 3.11+（推荐 3.13）
- macOS 13+（仅在打包原生 `WeReview.app` 时需要 Swift 编译器；Web 模式支持 macOS / Linux / Windows）

### 启动项目
```bash
git clone https://github.com/nevergonna-github/-Readview.git
cd -Readview
pip install -r requirements.txt
python3 bootstrap.py
```
默认监听 `http://127.0.0.1:8765`。开发调试时可开启「设置 → 接入与 API → 免 Key 演示模式」，无需消耗真实 API 额度即可体验完整流程。

## 架构约定（必读）

本项目采用**轻量洋葱架构**，依赖方向严格由外向内，并由 `tests/test_architecture.py` 通过 AST 自动校验（豁免清单为空）：

- `domain/`：纯领域规则（错误、题型常量、SM-2、判分、题池、归一化、去重），**零外部依赖**。
- `application/` & `services/`：端口协议（`application/ports.py`）、上下文注入、AI 编排与业务用例，仅依赖 `domain/` 与 `app_logging`。
- `infrastructure/`：SQLite 持久化、微信读书网关、HTTP 客户端、macOS 系统钥匙串，实现 `application/ports.py`。
- `interface/http/`：HTTP 路由、安全校验与响应序列化，不得直接 import `infrastructure/`。
- `bootstrap.py`：唯一组装点与启动入口。

详细分层说明请参阅 [`docs/ARCHITECTURE_GUIDE.md`](../docs/ARCHITECTURE_GUIDE.md)。

## 提交前检查清单

在提交 PR 前，请确保本地全部检查通过：

```bash
# 1. 全量单元、集成、架构规则与前端 ES Module 冒烟测试
WEREVIEW_KEYCHAIN_BACKEND=memory python3 -B -m unittest discover -s tests -v

# 2. 若修改了 macOS 桌面端或打包脚本，请验证构建与签名
bash desktop/build_app.sh
codesign --verify --deep --strict dist/WeReview.app
```

## 提交规范
- 保持单次 PR 聚焦一个明确主题，附带对应单元测试或复现步骤。
- 严禁提交任何个人 API Key、本地数据库文件（`data/`、`*.db`）或日志文件（`*.log`）。
- 遵循现有前端原生 ES Module 风格（不引入额外 Node/打包构建链）及深色模式/无障碍兼容要求。
