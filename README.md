# ARILIEN 项目清理助手

**这个项目以后还要改，现在能清理哪些文件？**

**这是一款主要给 AI 助手用的项目清理工具，目前以 Codex Skill 的形式提供。** 你在对话里告诉 Codex 哪个项目要整理、以后还要改什么。Codex 按照 Skill 的步骤调用本地脚本，结合能读到的工程引用和重建结果，把可以移走、应该保留和暂时拿不准的文件列到同一张清单里。你看过理由，再决定这次移哪些。

**默认只读 · 按批确认 · 可整批撤回 · 监控可选**

[GitHub 已发布版本](https://github.com/huanghaodong4/arilien-project-cleanup/releases/latest) · [macOS 说明](macos/00-先读我.txt) · [Windows 说明](windows/00-先读我.txt) · [MIT 许可证](LICENSE)

## 1.0.3 下载与更新

[Mac 安装器](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/Arilien-Cleanup-macOS-1.0.3.dmg) · [Mac 脚本包](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/Arilien-Cleanup-macOS-1.0.3.zip) · [Windows 试用版](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/Arilien-Cleanup-Windows-1.0.3.zip) · [更新说明](https://github.com/huanghaodong4/arilien-project-cleanup/releases/tag/v1.0.3)

先用 03 智能预览判断是否值得清理。需要检查时间线和历史版本时，选 11 深度只读。两种预览都不移动文件。

新版会提示 HTML 时间线中缺失的素材，单列仍被引用的历史备份，并在写入报告前检查目录的实际位置。Mac 已本机实测，图形版未经 Apple 公证。Windows 已做兼容测试，建议先运行 01 自测。

已有未定制的 1.0.0 至 1.0.2 可通过 10 备份升级，保留设置。Mac 图形版可选「备份并升级旧版」。升级后重新生成清单，旧回执仍可撤回。

- 新装默认放在用户目录的 .agents/skills，自定义 CODEX_HOME 优先其中的 skills。检测到一份旧安装时沿用它，两份时停止并指出路径。
- 07 可预览停用触发器的范围，06 只移除本工具的匹配项。09 可手动完整统计一个指定项目。05 区分历史采样与配置状态。
- 准备前查看预算，发生冲突或中断时先只读核对。[完整操作说明](macos/arilien-project-cleanup/references/recovery.md)

## 哪些时候适合用

| 你正在做的事 | 可以直接对 Codex 说 | AI 要核对什么 |
| --- | --- | --- |
| 视频已经交付，下周还要改口播 | “预览可以重做，原画质导出的能力要保留。先只看。” | 区分预览和合成所需的源图，核对原声、字幕和原片是否仍可用 |
| 和 AI 写代码，反复构建了好几版 | “帮我找出能从现有源码重建的缓存。旧版本单列。” | 核对源码和构建依赖，验证能否重建，标出仍被其他版本使用的文件 |
| 用 AI 做项目，最近硬盘空间掉得很快 | “这周是项目变大了，还是会话记录变大了？” | 若已开启监控并有历史记录，比较本机采样数据。记录不足时只报告现状 |

## 和常见清理工具有什么不同

| 你想解决的问题 | 适合的工具 | 你会得到什么 |
| --- | --- | --- |
| “哪几个目录最大？” | 磁盘空间分析工具 | 按大小排列的目录和文件，便于快速定位 |
| “系统和应用积累了哪些常见缓存？” | 系统或应用清理工具 | 按已知路径和规则找到的缓存、日志等候选项 |
| “移走这些文件，下周还能继续改吗？” | ARILIEN 项目清理助手 + Codex | 结合你要保留的项目能力，说明引用关系、验证结果和拿不准的地方，确认后按批暂存并留回执 |

**同一个文件夹，为什么会有不同的判断？**

假设一个叫“逐帧截图”的文件夹里有 90 张 PNG。

- 如果它们只是验片时导出的截图，原片还在，已验证可以重新生成，也没有工程依赖，就能列入候选。
- 如果合成脚本按每秒 30 帧读入这些图，它们就是一段 3 秒动画的源素材。想继续改这段动画，就要留着。
- 如果工程需要外接盘上的素材，盘却没接上，AI 会列出缺少的证据，先保留相关文件。

所以，清理前先说清楚**你希望保留什么能力**。只想保留成片、以后还要改剪、需要还原某个历史版本，核对的文件范围都会不同。即使只想留成片，原片和工程也不会因此自动获准移走。

## 先试一句话

安装后，在一个具体项目里打开 Codex，输入下面这段话。

> 用 $arilien-project-cleanup 看看这个项目里什么最占空间。我之后还要换口播、按原画质重新导出。先列清单，告诉我哪些能重建、哪些还在用、哪些暂时判断不了。不要移动文件。

**只想试试看？** Mac 打开安装器选「预览」，Windows 解压后运行 `03-Preview.cmd`。这一步无需安装 Skill，只会在项目外生成占用报告。下面这种带处理建议的清单，需要再由 Codex 结合项目文件核实。

### 一张清单会告诉你什么

以下是示例，实际结果取决于项目内容和验证条件。

| 发现的文件 | 建议 | 判断依据 |
| --- | --- | --- |
| 可以重新生成的程序缓存 | 推荐移走 | 源码仍在，副本重建通过，也没有保留项依赖它 |
| 名为“旧版”的渲染结果 | 单独选择 | 只有旧工程用它，移走会影响回看那一版 |
| 原声、字幕、调色文件、逐帧源图 | 保留 | 继续改剪或按原画质重出时还会用到 |
| 外接盘断开后只剩代理的工程 | 暂缓 | 预览能播放，仍无法验证能否用原片导出 |

### 怎么操作

1. **查看。** 先看各组占用多少空间、为什么要保留，以及移走会影响什么。只读清单不能直接执行。
2. **确认。** 让助手验证候选，看到可确认清单后，回复“只移这次的推荐项”。多个项目可以合在一次确认里。旧版本要单独点名，新的清单需要重新选择。
3. **试用或撤回。** 移走后重开工程，检查素材链接并试一次导出。如果需要恢复，告诉助手“撤回刚才那批，保留同名新文件”。出现同名冲突时会停下，不覆盖新文件。

## 移走之后，硬盘会立刻空出来吗？

**通常不会。** 文件仍在同一个磁盘上，这段时间可以验证项目能否正常工作。请保留完整的批次报告目录和移走的文件。回执记录了去向，本身没有备份文件内容。

| 平台 | 文件去向 | 使用边界 |
| --- | --- | --- |
| macOS | 当前用户的废纸篓 | 仅支持同卷移入，需要相应目录和占用信息的访问权限 |
| Windows 试用版 | 原项目旁的 `Arilien-Recovery-*` 目录 | 仅支持本地固定 NTFS 卷，清空 Windows 回收站不会移除这个目录 |

工具没有永久删除或定时清空命令。清空废纸篓、丢失撤回区或回执后，可能无法恢复。多项目操作会预检，断电或并发修改仍可能导致部分完成，需按实际日志核对。

## 它能自动做多少

- **空间提醒可选。** 开启后，Codex 在你提交请求和一轮工作结束时采样。可以查看本地项目和会话的占用变化。提醒只提示风险，不会自动移动文件，也不会清理聊天记录。
- **清理要有依据。** Windows 的快捷推荐目前只覆盖能从对应源码重新编译的 Python 字节码。其他文件需要核查入口、外部依赖和独立验证结果。识别不了的原生工程或断开的外链会暂缓，实际剪辑仍需在原软件中验证。
- **授权由助手核对。** 脚本会检查当次清单、选择范围和文件变化。命令行参数本身不能证明操作者身份。只使用可信的本地脚本和自己核对过的报告。

## 下载和安装

| 系统 | 建议下载 | 操作 |
| --- | --- | --- |
| macOS 13 或以上，Apple 芯片和 Intel | [图形安装器 DMG](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/Arilien-Cleanup-macOS-1.0.3.dmg) | 打开磁盘映像，运行 Arilien Cleanup，先选「预览」或「仅运行自测」 |
| macOS 脚本版 | [Mac ZIP](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/Arilien-Cleanup-macOS-1.0.3.zip) | 解压后运行 `02-Install.command`，或查看下方终端命令 |
| Windows 10 / 11 试用版 | [Windows ZIP](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/Arilien-Cleanup-Windows-1.0.3.zip) | 解压后双击 `03-Preview.cmd` 体验，`02-Install.cmd` 自测并安装 |

Mac 需要 Python 3.9+，Windows 需要原生 Python 3.12+。无需第三方 Python 包、管理员权限或单独的模型 API 密钥。首次安装会在临时目录里验证样例移动与恢复，不会操作现有项目。已有不同版本会停止，不覆盖个人设置。安装后新开 Codex 会话。

Mac 应用采用本地临时签名，未取得 Apple Developer ID 公证。系统若阻止打开，不要关闭安全保护。可以改用脚本 ZIP，核对代码后在解压目录里运行以下命令。

```sh
python3 -I -B -S setup.py test
python3 -I -B -S setup.py install
```

Windows 可在 PowerShell 中从解压目录运行。

```powershell
py -3 -I -B -S -X utf8 .\arilien-project-cleanup\scripts\run.py selftest
py -3 -I -B -S -X utf8 .\setup.py install
```

## 开启或关闭空间提醒

安装时默认不开启。安装器的监控页和两个平台的脚本入口都可以控制它。

| 入口 | 用途 |
| --- | --- |
| `04-EnableMonitor` | 备份已有配置，合并本工具的两条触发器。请本人在 Codex 审核 `UserPromptSubmit` 和 `Stop` |
| `05-MonitorStatus` | 在项目中完成一次对话后，核对最近记录时间 |
| `06-DisableMonitor` | 停用本工具的监控，保留历史记录 |

在已安装 Skill 的 `settings.json` 里可以调阈值。默认磁盘剩余 60、30、15 GB 时分档提醒，项目当天增长 5 GB 时提示，同级提醒默认冷却 24 小时。

监控在本地记录项目路径、时间和容量等信息，不保存提示词正文。脚本不向项目作者发送遥测。通过 Codex 分析文件时，仍需留意你提供给模型的内容。

## 源码与验证

- [Mac 操作说明](macos/arilien-project-cleanup/references/batch.md) · [Windows 操作说明](windows/arilien-project-cleanup/references/operations.md)
- [测试范围和发布记录](CHANGELOG.md) · [下载校验码](https://github.com/huanghaodong4/arilien-project-cleanup/releases/download/v1.0.3/SHA256SUMS.txt)
- 在仓库根目录执行 `python3 tools/package.py` 可生成双端 ZIP。安装 Xcode 后，在 Mac 上运行 `bash tools/make-dmg.sh` 构建双架构图形版。产物在 `dist/`。
- 脚本随操作系统和用户权限而运行。只打开可信安装包，只使用自己生成并核实过的报告。请勿在公开 Issue 中上传个人素材、原始清单、配置、回执或会话记录。
