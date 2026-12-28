$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

Write-Host "==> Generating Windows application icon (dist\AppIcon.ico)"
New-Item -ItemType Directory -Force -Path "$RootDir\dist" | Out-Null
python -B "$RootDir\desktop\make_icon.py" "$RootDir\dist\AppIcon.ico"
if ($LASTEXITCODE -ne 0) {
  throw "Icon generation failed with exit code $LASTEXITCODE."
}

$env:PYTHONPATH = "$RootDir;$RootDir\src"
Write-Host "==> Building standalone WeReview.exe via PyInstaller (pywebview + Edge WebView2)"
pyinstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name WeReview `
  --icon "$RootDir\dist\AppIcon.ico" `
  --add-data "$RootDir\static;static" `
  --paths "$RootDir" `
  --paths "$RootDir\src" `
  --collect-submodules domain `
  --collect-data domain `
  --collect-submodules application `
  --collect-submodules services `
  --collect-submodules infrastructure `
  --collect-submodules interface `
  --collect-data webview `
  --hidden-import webview.platforms.edgechromium `
  --hidden-import webview.platforms.winforms `
  --hidden-import bootstrap `
  --hidden-import app_logging `
  --hidden-import version `
  --distpath "$RootDir\dist" `
  --workpath "$RootDir\dist\_pyi_work" `
  --specpath "$RootDir\dist\_pyi_spec" `
  "$RootDir\desktop\windows_launcher.py"
if ($LASTEXITCODE -ne 0) {
  throw "PyInstaller failed with exit code $LASTEXITCODE."
}

$ExePath = "$RootDir\dist\WeReview.exe"
if (-not (Test-Path $ExePath)) {
  throw "Build failed: $ExePath not found."
}
$SizeMB = [Math]::Round((Get-Item $ExePath).Length / 1MB, 2)
Write-Host "==> Build complete: $ExePath ($SizeMB MB)"
