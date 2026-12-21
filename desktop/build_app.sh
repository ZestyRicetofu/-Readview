#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
APP_BUNDLE="$DIST_DIR/WeReview.app"
ENTITLEMENTS="$ROOT_DIR/desktop/WeReview.entitlements"

# 在 /tmp 临时目录中组装并签名，避免 iCloud Desktop (FileProvider) 为新建目录注入 FinderInfo 导致 codesign 失败
# 同时将构建内容放在 .noindex 目录内，防止 Spotlight 抓取临时应用包造成重复条目
STAGE_ROOT="$(mktemp -d /tmp/wereview_build.XXXXXX)"
trap 'rm -rf "$STAGE_ROOT"' EXIT

STAGE_NOINDEX="$STAGE_ROOT/stage.noindex"
STAGE_APP="$STAGE_NOINDEX/WeReview.app"
CONTENTS_DIR="$STAGE_APP/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
RESOURCES_DIR="$CONTENTS_DIR/Resources"
BACKEND_DIR="$RESOURCES_DIR/backend"
VENDOR_DIR="$BACKEND_DIR/vendor"

BUILD_DMG=false
USE_PYINSTALLER=false
DO_NOTARIZE=false

for arg in "$@"; do
  case "$arg" in
    --dmg) BUILD_DMG=true ;;
    --pyinstaller) USE_PYINSTALLER=true ;;
    --notarize) DO_NOTARIZE=true ;;
  esac
done

APP_VERSION="$(python3 -B -c "import sys; sys.path.insert(0, '$ROOT_DIR/src'); import version; print(version.APP_VERSION)")"

echo "==> 准备构建目录: $STAGE_APP (v$APP_VERSION)"
mkdir -p "$MACOS_DIR" "$BACKEND_DIR" "$VENDOR_DIR" "$DIST_DIR"

echo "==> 复制后端模块与静态资源"
cp "$ROOT_DIR/bootstrap.py" "$BACKEND_DIR/"
cp -R "$ROOT_DIR/src" "$BACKEND_DIR/"
mkdir -p "$BACKEND_DIR/static"
cp -R "$ROOT_DIR/static/"* "$BACKEND_DIR/static/"

echo "==> 内嵌纯 Python 第三方依赖至 backend/vendor (消除本机 pip requests 依赖)"
python3 -B - "$VENDOR_DIR" <<'PY'
import importlib
import shutil
import sys
from pathlib import Path

vendor_dir = Path(sys.argv[1])
pkgs = ("requests", "urllib3", "charset_normalizer", "idna", "certifi")
for name in pkgs:
    mod = importlib.import_module(name)
    mod_file = Path(mod.__file__).resolve()
    src_dir = mod_file.parent
    dst_dir = vendor_dir / name
    shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
print(f"Vendored {len(pkgs)} packages into {vendor_dir}")
PY

if [[ "$USE_PYINSTALLER" == "true" ]]; then
  if command -v pyinstaller >/dev/null 2>&1; then
    echo "==> 使用 PyInstaller 构建独立后端可执行文件"
    pyinstaller \
      --onefile \
      --name wereview-server \
      --distpath "$BACKEND_DIR" \
      --workpath "$STAGE_ROOT/pyi_work" \
      --specpath "$STAGE_ROOT/pyi_spec" \
      --paths "$ROOT_DIR" \
      --paths "$ROOT_DIR/src" \
      "$ROOT_DIR/bootstrap.py"
  else
    echo "警告: 指定了 --pyinstaller 但未检测到 pyinstaller，将回退至内置 vendor 模式。"
  fi
fi

find "$BACKEND_DIR" -name "__pycache__" -type d -prune -exec rm -rf {} +

echo "==> 生成应用图标 AppIcon.icns"
python3 -B "$ROOT_DIR/desktop/make_icon.py" "$RESOURCES_DIR/AppIcon.icns"

echo "==> 编译原生 macOS 宿主二进制 (Swift + Cocoa + WKWebView)"
swiftc -O -swift-version 5 \
  -framework Cocoa \
  -framework WebKit \
  "$ROOT_DIR/desktop/WeReviewApp.swift" \
  -o "$MACOS_DIR/WeReview"

echo "==> 生成 Info.plist"
cat > "$CONTENTS_DIR/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>zh_CN</string>
  <key>CFBundleDisplayName</key>
  <string>书问 Readview</string>
  <key>CFBundleExecutable</key>
  <string>WeReview</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.wereview.desktop</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>WeReview</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${APP_VERSION}</string>
  <key>CFBundleVersion</key>
  <string>2</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
    <key>NSAllowsArbitraryLoadsInWebContent</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

echo "==> 清理扩展属性并进行代码签名"
xattr -cr "$STAGE_APP"
SIGN_ID="${CODESIGN_IDENTITY:--}"
if [[ "$SIGN_ID" != "-" ]]; then
  echo "    使用开发者证书签名 (Hardened Runtime): $SIGN_ID"
  codesign --force --deep --options runtime --timestamp \
    --entitlements "$ENTITLEMENTS" \
    --sign "$SIGN_ID" "$STAGE_APP"
else
  echo "    未设置 CODESIGN_IDENTITY，使用本地 ad-hoc 签名"
  codesign --force --deep --sign - "$STAGE_APP"
fi
codesign --verify --deep --strict "$STAGE_APP"

echo "==> 写入应用包: $APP_BUNDLE"
rm -rf "$APP_BUNDLE"
cp -RX "$STAGE_APP" "$APP_BUNDLE"
xattr -cr "$APP_BUNDLE" 2>/dev/null || true

echo "==> 打包完成: $APP_BUNDLE"

if [[ "$BUILD_DMG" == "true" ]]; then
  DMG_PATH="$DIST_DIR/WeReview.dmg"
  DMG_STAGE="$STAGE_ROOT/dmg"
  mkdir -p "$DMG_STAGE"
  cp -RX "$STAGE_APP" "$DMG_STAGE/WeReview.app"
  ln -s /Applications "$DMG_STAGE/Applications"
  rm -f "$DMG_PATH"
  echo "==> 生成磁盘镜像: $DMG_PATH"
  hdiutil create -volname "WeReview" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_PATH"
  if [[ "$SIGN_ID" != "-" ]]; then
    codesign --force --timestamp --sign "$SIGN_ID" "$DMG_PATH"
  fi
  echo "==> DMG 生成完成: $DMG_PATH"
fi

if [[ "$DO_NOTARIZE" == "true" ]]; then
  if [[ "$SIGN_ID" == "-" || -z "${APPLE_NOTARY_PROFILE:-}" ]]; then
    echo "错误: 公证需要同时设置 CODESIGN_IDENTITY 与 APPLE_NOTARY_PROFILE。" >&2
    exit 1
  fi
  TARGET_ARCHIVE="$STAGE_ROOT/WeReview-notarize.zip"
  if [[ "$BUILD_DMG" == "true" ]]; then
    echo "==> 提交 DMG 公证: $DIST_DIR/WeReview.dmg"
    xcrun notarytool submit "$DIST_DIR/WeReview.dmg" --keychain-profile "$APPLE_NOTARY_PROFILE" --wait
    xcrun stapler staple "$DIST_DIR/WeReview.dmg"
  else
    echo "==> 压缩并提交 .app 公证"
    ditto -c -k --keepParent "$APP_BUNDLE" "$TARGET_ARCHIVE"
    xcrun notarytool submit "$TARGET_ARCHIVE" --keychain-profile "$APPLE_NOTARY_PROFILE" --wait
    xcrun stapler staple "$APP_BUNDLE"
  fi
  echo "==> 公证与装订 (staple) 完成"
fi
