import Cocoa
import Darwin
import Foundation
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var backendProcess: Process?
    private var backendPort: Int = 18765
    private var backendStderrBuffer = Data()
    private let stderrLock = NSLock()
    private var isShuttingDown = false
    private var activePollToken: UUID?

    private var appURL: URL {
        URL(string: "http://127.0.0.1:\(backendPort)/")!
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMainMenu()
        setupWindow()
        launchBackendAndLoad()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
        isShuttingDown = true
        stopBackend()
    }

    // MARK: - Window & Menu

    private func setupWindow() {
        let visibleFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let initWidth = min(1220, max(min(860, visibleFrame.width), floor(visibleFrame.width * 0.92)))
        let initHeight = min(840, max(min(600, visibleFrame.height), floor(visibleFrame.height * 0.90)))
        let contentRect = NSRect(x: 0, y: 0, width: initWidth, height: initHeight)
        window = NSWindow(
            contentRect: contentRect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "书问 Readview — 微信读书笔记 AI 温习助手"
        window.minSize = NSSize(width: 420, height: 520)
        window.center()

        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")

        webView = WKWebView(frame: contentRect, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.navigationDelegate = self
        webView.uiDelegate = self

        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        showLoadingPage()
    }

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        // 1. Application Menu
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenuItem.submenu = appMenu

        appMenu.addItem(
            withTitle: "关于 书问 Readview",
            action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)),
            keyEquivalent: ""
        )
        appMenu.addItem(.separator())
        appMenu.addItem(
            withTitle: "隐藏 书问 Readview",
            action: #selector(NSApplication.hide(_:)),
            keyEquivalent: "h"
        )
        let hideOthers = appMenu.addItem(
            withTitle: "隐藏其他",
            action: #selector(NSApplication.hideOtherApplications(_:)),
            keyEquivalent: "h"
        )
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(
            withTitle: "全部显示",
            action: #selector(NSApplication.unhideAllApplications(_:)),
            keyEquivalent: ""
        )
        appMenu.addItem(.separator())
        appMenu.addItem(
            withTitle: "退出 书问 Readview",
            action: #selector(NSApplication.terminate(_:)),
            keyEquivalent: "q"
        )

        // 2. Edit Menu (essential for Copy/Paste/Select All in WKWebView inputs)
        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "编辑")
        editMenuItem.submenu = editMenu

        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        let redoItem = editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "z")
        redoItem.keyEquivalentModifierMask = [.command, .shift]
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "拷贝", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")

        // 3. View Menu
        let viewMenuItem = NSMenuItem()
        mainMenu.addItem(viewMenuItem)
        let viewMenu = NSMenu(title: "视图")
        viewMenuItem.submenu = viewMenu

        viewMenu.addItem(
            withTitle: "重新加载",
            action: #selector(reloadPageAction(_:)),
            keyEquivalent: "r"
        )
        viewMenu.addItem(
            withTitle: "在默认浏览器中打开",
            action: #selector(openInExternalBrowserAction(_:)),
            keyEquivalent: "o"
        )

        // 4. Window Menu
        let windowMenuItem = NSMenuItem()
        mainMenu.addItem(windowMenuItem)
        let windowMenu = NSMenu(title: "窗口")
        windowMenuItem.submenu = windowMenu
        windowMenu.addItem(
            withTitle: "最小化",
            action: #selector(NSWindow.performMiniaturize(_:)),
            keyEquivalent: "m"
        )
        windowMenu.addItem(
            withTitle: "关闭窗口",
            action: #selector(NSWindow.performClose(_:)),
            keyEquivalent: "w"
        )
        NSApp.windowsMenu = windowMenu

        NSApp.mainMenu = mainMenu
    }

    @objc private func reloadPageAction(_ sender: Any?) {
        if let proc = backendProcess, proc.isRunning {
            webView.load(URLRequest(url: appURL))
        } else {
            showLoadingPage()
            launchBackendAndLoad()
        }
    }

    @objc private func openInExternalBrowserAction(_ sender: Any?) {
        NSWorkspace.shared.open(appURL)
    }

    // MARK: - Backend Discovery & Lifecycle

    private func launchBackendAndLoad() {
        stopBackend()

        guard let resourcePath = Bundle.main.resourcePath else {
            showErrorPage(title: "找不到应用资源目录", detail: "Bundle.main.resourcePath 为空。")
            return
        }

        let backendDir = (resourcePath as NSString).appendingPathComponent("backend")
        let standaloneBin = (backendDir as NSString).appendingPathComponent("readview-server")
        let entryPy = (backendDir as NSString).appendingPathComponent("bootstrap.py")
        let vendorDir = (backendDir as NSString).appendingPathComponent("vendor")
        let hasStandalone = FileManager.default.isExecutableFile(atPath: standaloneBin)
        let hasVendoredRequests = FileManager.default.fileExists(
            atPath: (vendorDir as NSString).appendingPathComponent("requests/__init__.py")
        )

        guard hasStandalone || FileManager.default.fileExists(atPath: entryPy) else {
            showErrorPage(
                title: "缺少内置后端脚本",
                detail: "未找到：\(entryPy)"
            )
            return
        }

        backendPort = findAvailablePort()
        let pythonPath = hasStandalone ? standaloneBin : findPythonWithRequests(vendorDir: hasVendoredRequests ? vendorDir : nil)
        let shellKeys = loadShellApiKeys()

        let proc = Process()
        if hasStandalone {
            proc.executableURL = URL(fileURLWithPath: standaloneBin)
            proc.arguments = []
        } else {
            proc.executableURL = URL(fileURLWithPath: pythonPath)
            proc.arguments = ["-B", "-u", entryPy]
        }
        proc.currentDirectoryURL = URL(fileURLWithPath: backendDir)

        var env = ProcessInfo.processInfo.environment
        env["HOST"] = "127.0.0.1"
        env["PORT"] = String(backendPort)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["READVIEW_QUIET"] = "1"
        if hasVendoredRequests {
            let existingPyPath = env["PYTHONPATH"] ?? ""
            env["PYTHONPATH"] = existingPyPath.isEmpty
                ? "\(vendorDir):\(backendDir)"
                : "\(vendorDir):\(backendDir):\(existingPyPath)"
        }
        if (env["READVIEW_DATA_DIR"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            if let dataDir = appSupport?.appendingPathComponent("ReadView", isDirectory: true) {
                try? FileManager.default.createDirectory(at: dataDir, withIntermediateDirectories: true)
                env["READVIEW_DATA_DIR"] = dataDir.path
            }
        }
        for (k, v) in shellKeys {
            if (env[k] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                env[k] = v
            }
        }
        proc.environment = env

        let stderrPipe = Pipe()
        stderrLock.lock()
        backendStderrBuffer = Data()
        stderrLock.unlock()

        stderrPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let chunk = handle.availableData
            if chunk.isEmpty { return }
            guard let self else { return }
            self.stderrLock.lock()
            if self.backendStderrBuffer.count < 8192 {
                self.backendStderrBuffer.append(chunk)
            }
            self.stderrLock.unlock()
        }
        proc.standardError = stderrPipe
        proc.standardOutput = FileHandle.nullDevice

        let token = UUID()
        activePollToken = token

        proc.terminationHandler = { [weak self] terminated in
            stderrPipe.fileHandleForReading.readabilityHandler = nil
            guard let self else { return }
            if self.isShuttingDown { return }
            DispatchQueue.main.async {
                guard self.activePollToken == token else { return }
                if self.webView.url?.host != "127.0.0.1" {
                    let diag = self.readStderrText()
                    self.showErrorPage(
                        title: "内置服务未能启动 (退出码 \(terminated.terminationStatus))",
                        detail: "Python: \(pythonPath)\n\n\(diag.isEmpty ? "请确认该 Python 环境已安装 requests（pip install requests）。" : diag)"
                    )
                }
            }
        }

        do {
            try proc.run()
            backendProcess = proc
            pollBackendReady(token: token, deadline: Date().addingTimeInterval(10.0))
        } catch {
            showErrorPage(
                title: "无法启动 Python 后端",
                detail: "尝试执行 \(pythonPath) 失败：\(error.localizedDescription)"
            )
        }
    }

    private func pollBackendReady(token: UUID, deadline: Date) {
        guard activePollToken == token, !isShuttingDown else { return }

        if let proc = backendProcess, !proc.isRunning {
            return
        }

        let statusURL = URL(string: "http://127.0.0.1:\(backendPort)/api/health")!
        let session = URLSession(configuration: .ephemeral)
        var req = URLRequest(url: statusURL)
        req.timeoutInterval = 0.8

        session.dataTask(with: req) { [weak self] _, response, _ in
            guard let self else { return }
            DispatchQueue.main.async {
                guard self.activePollToken == token, !self.isShuttingDown else { return }
                if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                    self.webView.load(URLRequest(url: self.appURL))
                    return
                }
                if Date() >= deadline {
                    let diag = self.readStderrText()
                    self.showErrorPage(
                        title: "连接本地服务超时",
                        detail: "端口 127.0.0.1:\(self.backendPort) 在 10 秒内未就绪。\n\(diag)"
                    )
                    return
                }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) {
                    self.pollBackendReady(token: token, deadline: deadline)
                }
            }
        }.resume()
    }

    private func stopBackend() {
        activePollToken = nil
        guard let proc = backendProcess else { return }
        backendProcess = nil
        if proc.isRunning {
            proc.terminate()
            let waitUntil = Date().addingTimeInterval(1.5)
            while proc.isRunning && Date() < waitUntil {
                Thread.sleep(forTimeInterval: 0.05)
            }
            if proc.isRunning {
                kill(proc.processIdentifier, SIGKILL)
            }
        }
    }

    private func readStderrText() -> String {
        stderrLock.lock()
        let copy = backendStderrBuffer
        stderrLock.unlock()
        return String(data: copy, encoding: .utf8)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
    }

    private func findAvailablePort() -> Int {
        for port in 18765...18775 {
            if canBindLocalPort(UInt16(port)) {
                return port
            }
        }
        return findEphemeralPort() ?? 18765
    }

    private func canBindLocalPort(_ port: UInt16) -> Bool {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return false }
        defer { Darwin.close(fd) }

        var yes: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = port.bigEndian
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))

        let result = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { saPtr in
                Darwin.bind(fd, saPtr, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return result == 0
    }

    private func findEphemeralPort() -> Int? {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        if fd < 0 { return nil }
        defer { Darwin.close(fd) }

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))

        let bound = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { saPtr in
                Darwin.bind(fd, saPtr, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if bound != 0 { return nil }

        var actual = sockaddr_in()
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let got = withUnsafeMutablePointer(to: &actual) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { saPtr in
                Darwin.getsockname(fd, saPtr, &len)
            }
        }
        if got != 0 { return nil }
        return Int(UInt16(bigEndian: actual.sin_port))
    }

    private func findPythonWithRequests(vendorDir: String? = nil) -> String {
        var candidates: [String] = []
        if let custom = ProcessInfo.processInfo.environment["READVIEW_PYTHON"],
           !custom.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            candidates.append(custom.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        candidates.append(contentsOf: [
            "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3",
            "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
        ])

        var firstExisting: String?
        for path in candidates where FileManager.default.isExecutableFile(atPath: path) {
            if firstExisting == nil {
                firstExisting = path
            }
            if checkPythonHasRequests(path, vendorDir: vendorDir) {
                return path
            }
        }
        return firstExisting ?? "/usr/bin/python3"
    }

    private func checkPythonHasRequests(_ pythonPath: String, vendorDir: String? = nil) -> Bool {
        let probe = Process()
        probe.executableURL = URL(fileURLWithPath: pythonPath)
        probe.arguments = ["-c", "import requests"]
        if let vendorDir {
            var env = ProcessInfo.processInfo.environment
            env["PYTHONPATH"] = vendorDir
            probe.environment = env
        }
        probe.standardOutput = FileHandle.nullDevice
        probe.standardError = FileHandle.nullDevice
        let done = DispatchSemaphore(value: 0)
        probe.terminationHandler = { _ in done.signal() }
        do {
            try probe.run()
        } catch {
            return false
        }
        if done.wait(timeout: .now() + 2.0) == .timedOut {
            probe.terminate()
            return false
        }
        return probe.terminationStatus == 0
    }

    private func loadShellApiKeys() -> [String: String] {
        let keys = ["WEREAD_API_KEY", "OPENAI_API_KEY", "AI_API_KEY"]
        let currentEnv = ProcessInfo.processInfo.environment
        let allPresent = keys.allSatisfy {
            !(currentEnv[$0] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }
        if allPresent {
            return [:]
        }

        let probe = Process()
        probe.executableURL = URL(fileURLWithPath: "/bin/zsh")
        probe.arguments = [
            "-c",
            "[[ -f ~/.zprofile ]] && source ~/.zprofile >/dev/null 2>&1; " +
            "[[ -f ~/.zshrc ]] && source ~/.zshrc >/dev/null 2>&1; " +
            "printf '%s\\0%s\\0%s' \"$WEREAD_API_KEY\" \"$OPENAI_API_KEY\" \"$AI_API_KEY\"",
        ]
        let outPipe = Pipe()
        probe.standardOutput = outPipe
        probe.standardError = FileHandle.nullDevice

        let done = DispatchSemaphore(value: 0)
        probe.terminationHandler = { _ in done.signal() }
        do {
            try probe.run()
        } catch {
            return [:]
        }

        if done.wait(timeout: .now() + 1.5) == .timedOut {
            probe.terminate()
            return [:]
        }

        let data = outPipe.fileHandleForReading.readDataToEndOfFile()
        let parts = data.split(separator: 0, omittingEmptySubsequences: false)
        var result: [String: String] = [:]
        for (idx, key) in keys.enumerated() where idx < parts.count {
            if let value = String(data: Data(parts[idx]), encoding: .utf8)?
                .trimmingCharacters(in: .whitespacesAndNewlines),
               !value.isEmpty {
                result[key] = value
            }
        }
        return result
    }

    // MARK: - WKNavigationDelegate & WKUIDelegate

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }

        if url.scheme == "readview-action" && url.host == "retry" {
            decisionHandler(.cancel)
            showLoadingPage()
            launchBackendAndLoad()
            return
        }

        if let scheme = url.scheme?.lowercased() {
            if scheme == "about" || scheme == "data" || scheme == "blob" {
                decisionHandler(.allow)
                return
            }
            if scheme == "http" || scheme == "https" {
                let host = url.host?.lowercased() ?? ""
                if (host == "127.0.0.1" || host == "localhost") && navigationAction.targetFrame != nil {
                    decisionHandler(.allow)
                    return
                }
            }
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }

        decisionHandler(.allow)
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url {
            let host = url.host?.lowercased() ?? ""
            if host == "127.0.0.1" || host == "localhost" {
                webView.load(navigationAction.request)
            } else {
                NSWorkspace.shared.open(url)
            }
        }
        return nil
    }

    // MARK: - Built-in Loading & Error Pages

    private func showLoadingPage() {
        let html = """
        <!DOCTYPE html>
        <html lang="zh-CN">
        <head><meta charset="utf-8" />
        <style>
          body {
            margin: 0; height: 100vh; display: grid; place-items: center;
            background: #faf8f3; color: #1c2220;
            font-family: "Inter", "Source Han Sans SC", "Noto Sans SC", -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
          }
          .box { text-align: center; }
          .mark {
            width: 68px; height: 68px; margin: 0 auto 16px; border-radius: 16px;
            background: linear-gradient(180deg, #22594c 0%, #13352d 100%);
            display: grid; place-items: center;
            box-shadow: 0 12px 28px rgba(21, 57, 48, 0.22);
          }
          .mark svg { width: 46px; height: 46px; }
          h2 { margin: 0 0 6px; font-size: 18px; letter-spacing: 0.01em; }
          p { margin: 0; color: #5a635e; font-size: 13.5px; }
        </style></head>
        <body>
          <div class="box">
            <div class="mark">
              <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" fill="none">
                <path d="M332 80H136C118.327 80 104 94.327 104 112V400C104 417.673 118.327 432 136 432H376C393.673 432 408 417.673 408 400V176" stroke="#FAF8F3" stroke-width="24" stroke-linecap="butt" stroke-linejoin="round"/>
                <path d="M368 80H376C393.673 80 408 94.327 408 112V144" stroke="#FAF8F3" stroke-width="24" stroke-linecap="butt" stroke-linejoin="round"/>
                <line x1="166" y1="80" x2="166" y2="432" stroke="#FAF8F3" stroke-width="24"/>
                <line x1="220" y1="192" x2="352" y2="192" stroke="#FAF8F3" stroke-width="22"/>
                <line x1="220" y1="244" x2="352" y2="244" stroke="#D4862F" stroke-width="22"/>
                <line x1="220" y1="296" x2="312" y2="296" stroke="#FAF8F3" stroke-width="22"/>
              </svg>
            </div>
            <h2>书问 Readview 正在启动本地书房服务…</h2>
            <p>正在连接内置后端并准备界面</p>
          </div>
        </body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    private func showErrorPage(title: String, detail: String) {
        let escTitle = escapeHtml(title)
        let escDetail = escapeHtml(detail)
        let html = """
        <!DOCTYPE html>
        <html lang="zh-CN">
        <head><meta charset="utf-8" />
        <style>
          body {
            margin: 0; padding: 32px; background: #faf8f5; color: #1f2421;
            font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
          }
          .card {
            max-width: 680px; margin: 48px auto; background: #fff;
            border: 1px solid #e5dfd5; border-radius: 14px; padding: 26px;
          }
          h2 { margin-top: 0; color: #b53a2d; }
          pre {
            background: #f4f0e8; padding: 12px; border-radius: 8px;
            white-space: pre-wrap; word-break: break-word; font-size: 13px;
          }
          .btn {
            display: inline-block; margin-top: 14px; padding: 10px 18px;
            border-radius: 9px; background: #245c4f; color: #fff;
            text-decoration: none; font-weight: 600; font-size: 14px;
          }
        </style></head>
        <body>
          <div class="card">
            <h2>\(escTitle)</h2>
            <pre>\(escDetail)</pre>
            <a class="btn" href="readview-action://retry">重试启动</a>
          </div>
        </body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    private func escapeHtml(_ str: String) -> String {
        str.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()
