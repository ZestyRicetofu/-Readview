# WeReview 发布、签名、公证与独立运行环境指南

本文档说明如何打包分发 `WeReview.app` / `WeReview.dmg`，消除目标机器对 Python 第三方包的依赖，并完成 Apple Developer ID 签名与 Gatekeeper 公证。

## 1. 默认构建（内置 `vendor/` 依赖 + 本地 ad-hoc 签名）

```bash
bash desktop/build_app.sh        # 生成 dist/WeReview.app
bash desktop/build_app.sh --dmg  # 同时生成 dist/WeReview.dmg
```

构建脚本会自动将 `requests`、`urllib3`、`charset_normalizer`、`idna`、`certifi` 拷贝到 `Contents/Resources/backend/vendor/`，且 [`WeReviewApp.swift`](../desktop/WeReviewApp.swift) 启动后端时会自动注入 `PYTHONPATH=<backend>/vendor:<backend>`，因此目标 macOS 无需额外 `pip install requests`。

## 2. 可选独立后端二进制（PyInstaller）

若希望目标机器完全不依赖本机 Python 解释器：

```bash
pip install pyinstaller
bash desktop/build_app.sh --pyinstaller --dmg
```

构建产物将在 `Contents/Resources/backend/wereview-server` 生成独立可执行文件，Swift 宿主会自动优先启动它。

## 3. Apple Developer ID 签名与公证（Notarization）

对外公开发布前，需先在 macOS 钥匙串配置 Developer ID 证书与 `notarytool` 凭证：

```bash
# 一次性保存 notarytool 凭证
xcrun notarytool store-credentials "WeReviewNotary" \
  --apple-id "<你的 Apple ID>" \
  --team-id "<你的 Team ID>" \
  --password "<App 专用密码>"

# 使用 Hardened Runtime 签名、打包 DMG 并提交公证 + 装订票据
CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
APPLE_NOTARY_PROFILE="WeReviewNotary" \
  bash desktop/build_app.sh --dmg --notarize
```

签名权限清单位于 [`desktop/WeReview.entitlements`](../desktop/WeReview.entitlements)。

## 4. Windows 独立桌面客户端（`WeReview.exe`）与自动发版

Windows 版采用 **方案 A（`pywebview` Edge WebView2 原生窗口 + PyInstaller 单文件封装）**，入口位于 [`desktop/windows_launcher.py`](../desktop/windows_launcher.py)，构建脚本位于 [`desktop/build_windows.ps1`](../desktop/build_windows.ps1)。

- **本地构建（Windows）**：
  ```powershell
  pip install -r requirements.txt pyinstaller pywebview pillow
  pwsh -File desktop/build_windows.ps1
  ```
- **持久数据与密钥**：默认保存在 `%LOCALAPPDATA%\WeReview\`；API Key 使用 Windows 原生 **DPAPI（`crypt32.CryptProtectData`）** 按当前系统用户加密存储在 `secrets.dpapi`，无额外第三方依赖。
- **GitHub Actions 自动构建与发版**：
  - CI：[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) 已包含 `windows-build` 任务（全量单测 + 产出 `WeReview.exe` Artifact）。
  - 发版：[`.github/workflows/release.yml`](../.github/workflows/release.yml) 在推送 `v*` 标签或手动触发时并行构建 macOS `WeReview.dmg` 与 Windows `WeReview.exe` 并自动附加到 GitHub Release。

## 5. 应用内更新检查源配置

默认更新源由 [`version.py`](../version.py) 中的 `DEFAULT_UPDATE_FEED_URL` 指定，可通过环境变量 `WEREVIEW_UPDATE_URL` 覆盖为自建 JSON Feed 或 GitHub Releases API（兼容 `tag_name`/`assets` 或 `{ "latestVersion", "downloadUrl", "releaseNotes" }` 格式）。
