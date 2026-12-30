# 文件记录与智能推荐

下面用 P 表示本 Skill 的入口。Windows 用 py.exe -3 -I -B -S -X utf8 "脚本目录/run.py" project。ROOT 是本地独立工程绝对路径，产物用相对路径，含空格加引号。

- `P recommend --recent` 比较台账里最近的至多六个项目。指定范围用 `P recommend ROOT1 ROOT2`，最多二十个互不重叠的项目。使用原保护清单时单独执行 `P recommend ROOT --policy FILE`。只查元数据和本地记录。
- `P recommend ROOT --references --json` 额外查本地脚本中的同名线索。限 800 个文件，每个 256 KiB，合计 8 MiB。不运行工程代码。命中暂缓。没命中仍需深查。动态路径、别名、原生工程、跨项目依赖和文件占用在正式核对时另查。
- `P inventory ROOT` 查看还在原路径的文件、用途和重建依据，追加 `--json` 查声明及脚本路径。旧项目不追溯生成者。
- `P note ROOT --role render --recipe build.py --input assets/scene.blend work/001.png work/002.png`。仅在本轮成功建立基线后、Stop 前，在有本地台账写入权限时登记本轮自己生成的新文件。每批最多 256 个、本轮 512 个。输入最多 12 个，多次使用 `--input`。没有脚本可省略脚本和输入。不能为登记扩大权限、运行重建、重试付费调用或写入工程。失败仍可用自动记录。角色有 cache、download、preview、render、report、script、deliverable、asset、working、unknown、dependency。
- `P stage ROOT delivered` 仅按用户明确意愿标记 working 制作中、delivered 已交付、archived 已归档、closed 已结项。检测到新的任务改动回到制作中。只有已归档或结项才把旧依赖等列到深度复核，永不自动清理。

## 记录边界

开启并信任 UserPromptSubmit 与 Stop 后，比对项目在任务两端的文件状态。中途产生又消失的文件看不到。同期新增不能证明由 AI 生成。用途根据路径推断或由生成方声明。只有登记的脚本和输入指纹未变才提示有重建依据，没有实际运行重建。变动后撤销旧判断。

空间记录目录下的 files-散列.json 保存相对路径散列、文件指纹、用途和时间，不存正文、文件名、聊天或命令。已有空间汇总保留根路径。明细在项目下次记录时按 history_days 滚动过期，查询不展示过期项。项目最多跟踪 12,000 个文件、4 MiB，受扫描时间和条目预算限制。普通依赖树、识别出的敏感路径、链接和云占位排除。并发、超限、缺少会话 ID、停用或未信任可能漏记。monitor status 的 file_tracking 显示 baseline 已记起点、complete 已完成比对、unpaired 或 overlap 未配对。记录超限时不从残缺基线推断。

settings.json 关闭 track_outputs 可只保留空间统计，关闭 suggest_receipt 停止向 AI 提示用途登记。旧配置缺省均开启。停止监控不移除既有记录。

## 推荐口径

轻度列出符合格式的缓存。标准列出需要验证重建的中间件。深度列出已归档项目仍需复核的依赖和旧检查图。未知项继续保留。分档不累计，APFS 取单链接独占量，Windows 取单链接分配量，都可能受共享块或快照影响。同盘暂存按立即释放 0 B。处理前另查引用、占用、重建和撤回条件，再集中确认。推荐不产生移动计划。
