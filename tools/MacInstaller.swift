import SwiftUI
import AppKit

@main
struct Installer: App {
    var body: some Scene {
        WindowGroup {
            Panel()
                .frame(width: 650, height: 506)
                .onAppear {
                    NSApp.setActivationPolicy(.regular)
                    NSApp.activate(ignoringOtherApps: true)
                }
        }
        .windowResizability(.contentSize)
        .windowStyle(.hiddenTitleBar)
        .commands { CommandGroup(replacing: .newItem) {} }
    }
}

struct Panel: View {
    @State private var mode = 0
    @State private var upgrading = false
    @State private var running = false
    @State private var result = "可以先选一个项目只读预览。安装不会自动开启空间监控。"
    @State private var failed = false
    private let accent = Color(red:0.05, green:0.49, blue:0.42)
    private let options = ["安装", "预览", "空间监控"]
    var body: some View {
        VStack(alignment:.leading, spacing: 18) {
            HStack(spacing:16) {
                Image(systemName:"folder.badge.checkmark")
                    .font(.system(size:32, weight:.medium)).foregroundColor(.white)
                    .frame(width:62,height:62).background(accent,in: RoundedRectangle(cornerRadius:16))
                VStack(alignment:.leading,spacing:5) {
                    Text("项目清理助手").font(.system(size:25,weight:.semibold))
                    Text("ARILIEN   /   Codex Skill   /   1.0.3").font(.system(size:12,design:.monospaced)).foregroundStyle(.secondary)
                }
                Spacer()
                Label("默认只读",systemImage:"lock.fill").font(.system(size:12,weight:.medium))
            }
            Picker("", selection:$mode) {
                ForEach(options.indices,id:\.self) { i in Text(options[i]).tag(i) }
            }.pickerStyle(.segmented).labelsHidden().disabled(running)
            VStack(alignment:.leading,spacing:11) {
                if mode==0 {
                    Text("安装到当前用户的 Codex").font(.headline)
                    Text("先在临时目录验证移动和恢复。自测通过后再安装。已有不同版本会保留，安装无需管理员权限。")
                    HStack {
                        Button("备份并升级旧版") { upgrading=true }
                            .alert("备份并升级原安装？",isPresented:$upgrading) {
                                Button("取消",role:.cancel) {}
                                Button("确认升级") { perform("upgrade") }
                            } message: {
                                Text("只支持原版程序。原安装将改名保留，沿用个人设置，不改动监控和历史清单。")
                            }
                        Button("检查技能") { perform("discover") }
                        Button("仅运行自测") { perform("test") }
                        Spacer()
                        Button("自测并安装") { perform("install") }.buttonStyle(.borderedProminent).tint(accent)
                    }
                } else if mode==1 {
                    Text("查看项目占用").font(.headline)
                    Text("智能预览先看大小，达到门槛再核对引用。也可直接深查。两项都只读，报告存在项目外。")
                    HStack {
                        Button("手动完整统计…") { chooseProject("full") }
                        Spacer()
                        Button("深度只读…") { chooseProject("deep") }
                        Button("智能预览…") { chooseProject("preview") }
                            .buttonStyle(.borderedProminent).tint(accent)
                    }
                } else {
                    Text("可选的本地空间提醒").font(.headline)
                    Text("开启后会备份现有配置，添加两条 Codex 触发器。请在 Codex 亲自审核。监控不移动文件。")
                    HStack {
                        Button("预览关闭") { perform("disable-preview") }
                        Button("查看记录") { perform("status") }
                        Spacer()
                        Button("关闭监控") { perform("disable") }
                        Button("开启监控") { perform("enable") }
                    }
                }
            }.lineSpacing(3).controlSize(.large).disabled(running).frame(height:115)
            Divider()
            HStack {
                if running { ProgressView().controlSize(.small) }
                Text(running ? "正在处理，请暂时保留窗口和磁盘映像" : (failed ? "操作已停止" : "操作记录"))
                    .font(.headline).foregroundColor(failed ? .orange : .primary)
            }
            ScrollView {
                Text(result).textSelection(.enabled).frame(maxWidth:.infinity,alignment:.leading)
                    .font(.system(size:12,design:.monospaced)).lineSpacing(3)
            }.padding(12).background(.quaternary.opacity(0.45),in:RoundedRectangle(cornerRadius:10))
        }.padding(.horizontal,32).padding(.top,36).padding(.bottom,24)
    }

    func chooseProject(_ action:String) {
        let dialog=NSOpenPanel()
        dialog.canChooseDirectories=true
        dialog.canChooseFiles=false
        dialog.allowsMultipleSelection=false
        if dialog.runModal() == .OK, let url=dialog.url { perform(action,url.path) }
    }

    func perform(_ action:String,_ path:String?=nil) {
        guard !running,let resources=Bundle.main.resourceURL else { return }
        let dir=resources.appendingPathComponent("Payload")
        let candidates=["/opt/homebrew/bin/python3","/usr/local/bin/python3","/Library/Frameworks/Python.framework/Versions/Current/bin/python3","/usr/bin/python3"]
        guard let python=candidates.first(where:{FileManager.default.isExecutableFile(atPath:$0)}) else {
            failed=true;result="请先安装 Python 3.9 或更新版本。";return
        }
        running=true;failed=false;result="正在运行本地脚本…"
        DispatchQueue.global(qos:.userInitiated).async {
            let pipe=Pipe(), task=Process()
            task.executableURL=URL(fileURLWithPath:python)
            task.arguments=["-I","-B","-S","-X","utf8",dir.appendingPathComponent("setup.py").path,action]+(path.map{[$0]} ?? [])
            task.currentDirectoryURL=dir
            var env=ProcessInfo.processInfo.environment
            let home=FileManager.default.homeDirectoryForCurrentUser.path
            env["PATH"]=(env["PATH"] ?? "/usr/bin:/bin")+":/opt/homebrew/bin:/usr/local/bin:"+home+"/.local/bin"
            task.environment=env
            task.standardOutput=pipe; task.standardError=pipe
            task.standardInput=FileHandle.nullDevice
            do {
                try task.run()
                let data=pipe.fileHandleForReading.readDataToEndOfFile()
                task.waitUntilExit()
                let err=task.terminationStatus != 0
                let message=String(decoding:data,as:UTF8.self)
                DispatchQueue.main.async {
                    self.running=false;self.failed=err;self.result=message
                }
            } catch {
                DispatchQueue.main.async {
                    self.running=false;self.failed=true;self.result=error.localizedDescription
                }
            }
        }
    }
}
