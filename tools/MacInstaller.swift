import SwiftUI
import AppKit

@main
struct Installer: App {
    var body: some Scene {
        WindowGroup {
            Panel()
                .frame(width: 716, height: 552)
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
    private let options = ["安装", "预览", "空间监控", "会话归档"]
    var body: some View {
        VStack(alignment:.leading, spacing: 18) {
            HStack(spacing:16) {
                Image(systemName:"folder.badge.checkmark")
                    .font(.system(size:32, weight:.medium)).foregroundColor(.white)
                    .frame(width:62,height:62).background(accent,in: RoundedRectangle(cornerRadius:16))
                VStack(alignment:.leading,spacing:5) {
                    Text("项目清理助手").font(.system(size:25,weight:.semibold))
                    Text("ARILIEN   /   Codex Skill   /   1.3.0").font(.system(size:12,design:.monospaced)).foregroundStyle(.secondary)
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
                    HStack {
                        Text("查看项目占用").font(.headline)
                        Spacer()
                        Button("会话精简副本…") { chooseSession() }
                    }
                    Text("智能推荐按用途和存储占用分组。深度只读会查工程引用。均不移动文件。")
                    HStack {
                        Button("智能推荐…") { chooseProject("recommend") }
                        Button("手动完整统计…") { chooseProject("full") }
                        Spacer()
                        Button("深度只读…") { chooseProject("deep") }
                        Button("智能预览…") { chooseProject("preview") }
                            .buttonStyle(.borderedProminent).tint(accent)
                    }
                } else if mode==3 {
                    Text("AI 会话 · 保留音画和原始记录").font(.headline)
                    Text("无损去重会在新目录保存可还原档案。恢复只写入新的独立文件夹，不导入会话库。")
                    HStack {
                        Button("分析占用…") { chooseArchive("diagnose") }
                        Button("无损去重…") { chooseArchive("pack") }
                            .buttonStyle(.borderedProminent).tint(accent)
                        Spacer()
                        Button("核验档案…") { chooseArchive("verify") }
                        Button("另存还原…") { chooseArchive("restore") }
                    }
                    Text("档案含私密数据。核验无需落盘全文。所有操作均保留原件。").font(.caption)
                } else {
                    Text("可选的本地空间提醒").font(.headline)
                    Text("开启后会备份现有配置，添加两条 Codex 触发器并记录文件变化。请在 Codex 亲自审核。监控不移动文件。")
                    HStack {
                        Button("预览关闭") { perform("disable-preview") }
                        Button("查看记录") { perform("status") }
                        Spacer()
                        Button("关闭监控") { perform("disable") }
                        Button("开启监控") { perform("enable") }
                    }
                }
            }.lineSpacing(3).controlSize(.large).disabled(running).frame(height:153)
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

    func chooseArchive(_ job:String) {
        let panel=NSOpenPanel()
        let archive=job=="verify" || job=="restore"
        panel.title=archive ? "选择含 payload.zip 的本地档案目录" : "选择本地 Codex 会话 JSONL"
        panel.showsHiddenFiles=true
        panel.canChooseDirectories=archive
        panel.canChooseFiles = !archive
        panel.allowsMultipleSelection=false
        guard panel.runModal() == .OK, let src=panel.url else {return}
        if job=="verify" || job=="diagnose" {perform(job,src.path);return}
        let to=NSOpenPanel()
        to.canChooseDirectories=true
        to.canChooseFiles=false
        to.allowsMultipleSelection=false
        to.title = job=="restore" ? "选择还原位置。将完整写出 JSONL，请预留足够空间" : "选择私有位置。会新建独立档案"
        guard to.runModal() == .OK, let dest=to.url else {return}
        let name=(job=="restore" ? "Arilien-Restored-" : "Arilien-Archive-")+String(UUID().uuidString.prefix(10))
        perform(job,src.path,dest.appendingPathComponent(name).path)
    }

    func chooseSession() {
        let source=NSOpenPanel()
        source.title="选择本地会话 JSONL，原记录保持不变"
        source.showsHiddenFiles=true
        source.canChooseDirectories=false
        source.allowsMultipleSelection=false
        guard source.runModal() == .OK, let file=source.url else {return}
        guard file.pathExtension.lowercased()=="jsonl" else {
            failed=true; result="仅支持 .jsonl 会话文件。";return
        }
        let dest=NSOpenPanel()
        dest.canChooseDirectories=true;dest.canChooseFiles=false
        dest.allowsMultipleSelection=false
        dest.title="选择私人存放位置。仅生成副本，不回写 Codex，不释放空间"
        guard dest.runModal() == .OK, let folder=dest.url else {return}
        let name="Arilien-Session-"+String(UUID().uuidString.prefix(10))
        perform("session",file.path,folder.appendingPathComponent(name).path)
    }

    func perform(_ action:String,_ path:String?=nil,_ out:String?=nil) {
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
            if action=="session", let source=path, let dest=out {
                let script=dir.appendingPathComponent("arilien-project-cleanup/scripts/slim.py").path
                task.arguments=["-I","-B","-S","-X","utf8",script,"export",source,dest]
            }
            if ["pack","diagnose","verify","restore"].contains(action), let src=path {
                let script=dir.appendingPathComponent("arilien-project-cleanup/scripts/vault.py").path
                task.arguments=["-I","-B","-S","-X","utf8",script,action,src]+(out.map{[$0]} ?? [])
            }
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
                let message=(out != nil && !err ? "写入及核验完成。保存位置 "+(out ?? "")+"\n" : "")+String(decoding:data,as:UTF8.self)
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
