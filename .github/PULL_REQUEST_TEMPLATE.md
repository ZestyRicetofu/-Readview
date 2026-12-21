## 变更说明
<!-- 简要说明本次 PR 解决了什么问题或新增了什么功能 -->

## 变更类型
- [ ] Bug 修复
- [ ] 新功能
- [ ] 架构 / 重构
- [ ] 文档 / 构建配置

## 自检清单
- [ ] 已运行全量测试：`WEREVIEW_KEYCHAIN_BACKEND=memory python3 -B -m unittest discover -s tests -v`（含架构依赖校验与前端冒烟）
- [ ] 未提交任何个人 API Key、`data/`、`*.db`、`*.log` 等本地文件
- [ ] 如涉及前端样式改动，已确认浅色与深色模式（`[data-theme="dark"]`）显示正常
- [ ] 如涉及桌面端或依赖改动，已验证 `bash desktop/build_app.sh` 打包通过
