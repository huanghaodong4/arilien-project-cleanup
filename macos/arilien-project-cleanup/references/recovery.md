# 1.0.3 操作说明

## 引用与报告位置

- 本地 HTML 媒体按页面所在目录解析，站点根路径按 web_root。支持静态 src、时间片段、查询参数和 URL 编码。引用指向的路径缺失时暂缓，单列提示最多举三条，余下路径看 report/notice-index.csv。无法据此验证动态生成的引用、远端资源、媒体能否实际解码或原软件能否重出。
- 已被非历史文件引用的快照及其下游即使未指定入口也单列。只在历史版本之间循环引用时仍可合并。历史引用数量可能远高于独立素材数，切勿据此判断丢失文件数。检查原生工程时仍应明确当前入口。
- 预览、清单和独立副本的输出位置在创建前比较已有祖先目录的文件标识。不要把输出放在工程内部或选择指向它的目录别名。
- 旧版盘点可供增量复查。移动前重新核对并确认，旧版清单不能直接移入。原恢复回执保留。

## 两级只读预览

运行方式见下文的系统前缀。以下命令每次选一条。报告放在项目外的新目录。

    project preview ROOT
    project preview ROOT --light --threshold-mib 32
    project preview ROOT --deep --policy FILE --previous OLD_REPORT --report NEW_FOLDER

--previous 指向相同工程、直接含 audit.json 的报告目录，不确定时省略。--policy 指向已有规则 JSON。未给规则时只识别有限的缓存路径，包括 OpenFilm 探测缓存与 Python 字节码。自动深入门槛在当前脚本对应的 settings.json 中用 screen_min_mib 调整，必须为正数，旧设置缺省取 64。--threshold-mib 只覆盖这一次。轻筛仍需遍历目录，不保证固定时延。自动监控不触发预览。

预览.md 记录结果。深查的 report/notice-index.csv 展示按来源分类的清单，序号从 1 起，分别对应 audit.json 内的 safety.related、notes、safety.blocked。不同来源的序号不可混用。只归并识别到的历史快照同入口、同目标和同类别，或历史对象相同的提示。仅规范化本快照自己的目标目录。已启用的旧入口、其他目录同名文件、跨项目引用保留原始判断。完整原文和阻止项仍保存在原报告里。分组不构成解除保护的依据。

## 先讲成本，再给一张清单

保留等级 L1–L4 只描述你要保留的能力。真正生效的是输入的入口、保护、待核、可重建、旧版和依赖规则，以及脚本内的原片与工程保护。每份报告显示规则数和分类。改变等级不会自动放宽限制。

先区分项目文件、报告目录和独立验证包。报告会占空间。同盘暂存预计释放 0 B，打开项目还可能重建缓存。若只为腾空间，验证开销不小于候选文件时建议保留。实际磁盘分配受文件系统、克隆和其他写入影响。

下面的命令尾部由助手执行。Mac 在当前技能目录用 `python3 -I -B -S scripts/project.py` 接 project 后面的参数，batch 和 monitor 分别换成对应脚本。Windows 用 `py -3 -I -B -S -X utf8 scripts/run.py` 接完整命令。路径一律替换为加引号的本地绝对路径。摘要取自当次操作的原始记录，不让用户手抄。

```text
project preview ROOT
project ready ROOT
project history REPORTS
project budget REPORT NEW_PACKAGE
monitor full ROOT
```

- 只看时用 preview。ready 用于已经同意准备可确认清单的情况，仅复制有匹配字节码的 Python 源码，在内存中编译，不导入项目。验证不涵盖项目业务和外部依赖。引用的媒体留在原位。
- 快捷报告在 Codex 用户目录下，Mac 用 arilien-space/reports，Windows 用 arilien-space-windows/reports。history 只读列出各次报告和副本的逻辑字节、是否有回执及未结操作。未找到独立副本的大小显示未知。单独指定的工程验证包请另外核对。保留完整批次和移走的文件，历史统计保留天数不用于删除报告。
- 完整工程走 scan、budget、package、verify、prepare 流程。默认副本预算按候选逻辑大小取值，至少 1 MiB，至多 64 MiB。目标盘额外留 16 MiB 余量。超出预算会在复制前停止，明确核定后可用 `project package REPORT NEW_PACKAGE --copy-budget BYTES`。完整包必须重新验证真实业务，缓存模式不能替代。
- 普通 TXT 最多核读 16 MiB，支持 UTF-8、有 BOM 的 UTF-16 和能往返校验的 GB18030。其他引用描述文件保留 4 MiB 边界。无法安全解码、原生工程、未验证的依赖会显示触发路径和复查提示。不要为了清理跳过检查。
- 监控超时或条目超限时显示未完成和上次完整记录，最短一小时后自动再试。手动完整统计仍跳过受保护区域，仅在明确选定的本地项目上运行。结果单列，不冒充自动事件。配置存在不代表已经信任。最后成功时间和上次错误是历史，不表示现在持续运行。

## 中断、同名冲突和分项恢复

单次移入前保存清单摘要，开始后保留打印出的 selection 摘要，完成后保留总回执摘要。不要从可疑、被改动或来历不明的记录重新计算摘要当作授权。

```text
batch inspect BUNDLE
batch inspect BUNDLE --receipt-sha256 ORIGINAL_RECEIPT
batch inspect BUNDLE --selection-sha256 ORIGINAL_SELECTION
```

第一条仅查看。后两条按是否有总回执二选一。检查会对照实际文件、指纹和原始清单，显示已移、未移或已恢复、冲突、待人工核对。另存的文件会单列。总回执尚未写出时可用原始执行前摘要核对本版批次。原始记录缺失或不匹配时只报告，禁止补造、自动重跑或自动授权。

默认 undo 仍要求整批没有冲突。向用户一次列出冲突、缺失目录和可先恢复的文件，明确选择后才执行 recover。以下示例仅恢复无冲突且目标目录还在的项目。

```text
batch recover BUNDLE --receipt-sha256 ORIGINAL_RECEIPT --inspection-sha256 CHECK --restore-clear
```

中断批次用 --selection-sha256 ORIGINAL_SELECTION 替换回执参数。CHECK 来自上一次带原始摘要的 inspect。仅在用户明确选择后，才给 --restore-clear 加 --recreate-dirs 补建缺失的子目录，或选 --save-conflicts-aside 把内容不同的旧件另存为原目录下的 arilien-….recovered。内容相同的同名新文件保持原状，旧件留在暂存区。不会覆盖、永久删除或擅自丢弃旧件。

检查后文件变动请重新核对。本次恢复前后的明细在批次的 recovery-* 子目录。若恢复再次中断，重新 inspect。恢复依赖保留实际文件与原始记录，不能替代备份。
