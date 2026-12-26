import AppKit
import ServiceManagement

// Keep the app next to mac/, private/ and the project-local Python environment.
final class Player: NSObject, NSApplicationDelegate {
    let root = Bundle.main.bundleURL.deletingLastPathComponent()
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let song = NSMenuItem(title: "Sticky Music", action: nil, keyEquivalent: "")
    let connection = NSMenuItem(title: "正在連接…", action: nil, keyEquivalent: "")
    let login = NSMenuItem(title: "登入時啟動", action: #selector(toggleLogin), keyEquivalent: "")
    let base = URL(string: "http://127.0.0.1:47361")!
    var child: Process?
    var failures = 0
    var checking = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        item.button?.image = NSImage(systemSymbolName: "hifispeaker", accessibilityDescription: "Sticky Music")
        let menu = NSMenu()
        menu.addItem(song)
        menu.addItem(connection)
        menu.addItem(.separator())
        for (label, key) in [("上一首", "previous"), ("播放 / 暫停", "toggle"), ("下一首", "next")] {
            let action = menu.addItem(withTitle: label, action: #selector(control(_:)), keyEquivalent: "")
            action.representedObject = key
        }
        menu.addItem(.separator())
        menu.addItem(withTitle: "預覽與 Wi-Fi 配對", action: #selector(preview), keyEquivalent: "")
        menu.addItem(login)
        menu.addItem(withTitle: "結束 Sticky Music", action: #selector(quit), keyEquivalent: "q")
        for entry in menu.items { entry.target = self }
        item.menu = menu
        updateLogin()
        check()
        Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in self?.check() }
    }

    func launchBridge() {
        guard child?.isRunning != true else { return }
        let process = Process()
        process.executableURL = root.appendingPathComponent(".venv/bin/python")
        process.arguments = ["-u", "mac/bridge.py"]
        process.currentDirectoryURL = root
        let log = root.appendingPathComponent("private/bridge.log")
        if let file = try? FileHandle(forWritingTo: log) {
            file.seekToEndOfFile()
            process.standardOutput = file
            process.standardError = file
        }
        do {
            try process.run()
            child = process
        } catch {
            connection.title = "啟動失敗，請檢查專案位置"
        }
    }

    func check() {
        guard !checking else { return }
        checking = true
        var request = URLRequest(url: base.appendingPathComponent("state"))
        request.timeoutInterval = 2
        URLSession.shared.dataTask(with: request) { data, _, _ in
            DispatchQueue.main.async {
                self.checking = false
                guard let data,
                      let state = (try? JSONSerialization.jsonObject(with: data)) as? [String:Any],
                      let song = state["song"] as? [String:Any] else {
                    self.connection.title = "正在連接…"
                    self.failures += 1
                    if self.failures % 5 == 1 { self.launchBridge() }
                    return
                }
                self.failures = 0
                let title = song["title"] as? String ?? "Sticky Music"
                let artist = song["artist"] as? String ?? ""
                self.song.title = String((title + " · " + artist).prefix(60))
                let wifi = state["wifi"] as? String ?? ""
                let usb = state["usb"] as? Bool == true
                self.connection.title = !wifi.isEmpty ? "Wi-Fi · " + wifi : (usb ? "USB 已連接" : "等待 Sticky")
            }
        }.resume()
    }

    @objc func control(_ sender: NSMenuItem) {
        guard let action = sender.representedObject as? String else { return }
        var request = URLRequest(url: base.appendingPathComponent("control"))
        request.httpMethod = "POST"
        request.setValue("1", forHTTPHeaderField: "X-Sticky")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["action": action])
        URLSession.shared.dataTask(with: request).resume()
    }

    @objc func preview() { NSWorkspace.shared.open(base) }

    func updateLogin() {
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
    }

    @objc func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
            } else {
                try SMAppService.mainApp.register()
            }
            if SMAppService.mainApp.status == .requiresApproval {
                SMAppService.openSystemSettingsLoginItems()
            }
        } catch { NSAlert(error: error).runModal() }
        updateLogin()
    }

    @objc func quit() { NSApp.terminate(nil) }

    func applicationWillTerminate(_ notification: Notification) {
        if child?.isRunning == true { child?.terminate() }
    }
}

let app = NSApplication.shared
let delegate = Player()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
