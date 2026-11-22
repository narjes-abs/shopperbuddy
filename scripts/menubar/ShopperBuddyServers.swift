// Menu bar switch for the ShopperBuddy dev servers (API and Streamlit app).
// A thin shell over scripts/servers.sh. Build and install with scripts/menubar/build.sh.
// Repo location: Info.plist key ShopperBuddyRoot (set by build.sh), or env SHOPPERBUDDY_ROOT.
// Title dot: green = both servers run, orange = one, grey = none.
import Cocoa

let bundleRoot = Bundle.main.infoDictionary?["ShopperBuddyRoot"] as? String ?? ""
let root = ProcessInfo.processInfo.environment["SHOPPERBUDDY_ROOT"] ?? bundleRoot
let uiPort = ProcessInfo.processInfo.environment["UI_PORT"] ?? "8501"
let script = root + "/scripts/servers.sh"
let runDir = root + "/data/run"

@discardableResult
func servers(_ args: [String]) -> Int32 {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/bash")
    p.arguments = [script] + args
    p.currentDirectoryURL = URL(fileURLWithPath: root)
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return 127 }
    p.waitUntilExit()
    return p.terminationStatus
}

final class App: NSObject, NSApplicationDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let menu = NSMenu()
    var apiUp = false
    var uiUp = false
    var busy = false
    let work = DispatchQueue(label: "servers")

    func applicationDidFinishLaunching(_ n: Notification) {
        menu.autoenablesItems = false
        item.menu = menu
        rebuild()
        Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.tick() }
        tick()
    }

    func tick() {
        guard !busy else { return }
        work.async {
            let a = servers(["status", "api"]) == 0
            let u = servers(["status", "ui"]) == 0
            DispatchQueue.main.async {
                self.apiUp = a
                self.uiUp = u
                self.rebuild()
            }
        }
    }

    func run(_ args: [String]) {
        busy = true
        rebuild()
        work.async {
            servers(args)
            let a = servers(["status", "api"]) == 0
            let u = servers(["status", "ui"]) == 0
            DispatchQueue.main.async {
                self.apiUp = a
                self.uiUp = u
                self.busy = false
                self.rebuild()
            }
        }
    }

    func rebuild() {
        let count = (apiUp ? 1 : 0) + (uiUp ? 1 : 0)
        let color: NSColor = count == 2 ? .systemGreen : (count == 1 ? .systemOrange : .systemGray)
        let title = NSMutableAttributedString(
            string: "\u{25CF} ", attributes: [.foregroundColor: color])
        title.append(NSAttributedString(string: "SB"))
        item.button?.attributedTitle = title

        menu.removeAllItems()
        if root.isEmpty || !FileManager.default.fileExists(atPath: script) {
            add("Repo not found: set SHOPPERBUDDY_ROOT", nil, enabled: false)
            add("Quit", #selector(quit))
            return
        }
        let state = busy ? "working..." : (count == 2 ? "all running" : (count == 1 ? "one running" : "all stopped"))
        add("ShopperBuddy: \(state)", nil, enabled: false)
        menu.addItem(.separator())
        add("Start all", #selector(startAll), enabled: !busy && count < 2)
        add("Stop all", #selector(stopAll), enabled: !busy && count > 0)
        add("Restart all", #selector(restartAll), enabled: !busy)
        menu.addItem(.separator())
        add("API (:8000)  \(apiUp ? "running" : "stopped")", nil, enabled: false)
        add("Start API", #selector(startApi), enabled: !busy && !apiUp, indent: 1)
        add("Stop API", #selector(stopApi), enabled: !busy && apiUp, indent: 1)
        add("Restart API", #selector(restartApi), enabled: !busy, indent: 1)
        menu.addItem(.separator())
        add("App (:\(uiPort))  \(uiUp ? "running" : "stopped")", nil, enabled: false)
        add("Start app", #selector(startUi), enabled: !busy && !uiUp, indent: 1)
        add("Stop app", #selector(stopUi), enabled: !busy && uiUp, indent: 1)
        add("Restart app", #selector(restartUi), enabled: !busy, indent: 1)
        menu.addItem(.separator())
        add("Open app", #selector(openApp), enabled: uiUp)
        add("Open logs", #selector(openLogs))
        menu.addItem(.separator())
        add("Quit", #selector(quit))
    }

    func add(_ title: String, _ action: Selector?, enabled: Bool = true, indent: Int = 0) {
        let m = NSMenuItem(title: title, action: action, keyEquivalent: "")
        m.target = self
        m.isEnabled = enabled && action != nil
        m.indentationLevel = indent
        menu.addItem(m)
    }

    @objc func startAll() { run(["start", "all"]) }
    @objc func stopAll() { run(["stop", "all"]) }
    @objc func restartAll() { run(["restart", "all"]) }
    @objc func startApi() { run(["start", "api"]) }
    @objc func stopApi() { run(["stop", "api"]) }
    @objc func restartApi() { run(["restart", "api"]) }
    @objc func startUi() { run(["start", "ui"]) }
    @objc func stopUi() { run(["stop", "ui"]) }
    @objc func restartUi() { run(["restart", "ui"]) }
    @objc func openApp() { NSWorkspace.shared.open(URL(string: "http://localhost:\(uiPort)/")!) }
    @objc func openLogs() {
        try? FileManager.default.createDirectory(atPath: runDir, withIntermediateDirectories: true)
        NSWorkspace.shared.open(URL(fileURLWithPath: runDir))
    }
    @objc func quit() { NSApp.terminate(nil) }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = App()
app.delegate = delegate
app.run()
