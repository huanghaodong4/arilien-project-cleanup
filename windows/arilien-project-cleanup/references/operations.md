# 操作手册

在 Windows PowerShell 中使用。下文变量是助手操作示例。每次报告、独立副本和批次路径都必须新建在所有源目录以外，互不嵌套。留足副本空间。使用绝对路径。操作前核实当前设备、用户授权和项目入口。

```powershell
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$Tool = Join-Path $HOME '.agents\skills\arilien-project-cleanup\scripts\run.py'
if (!(Test-Path -LiteralPath $Tool)) { $Tool = Join-Path $CodexHome 'skills\arilien-project-cleanup\scripts\run.py' }
$Root = 'D:\视频项目\样例'
py -3 -I -B -S -X utf8 $Tool preview $Root
py -3 -I -B -S -X utf8 $Tool monitor status --all
```

没有 py 启动器时用 python 替换 py -3。只看用 preview 即止。快捷报告在 CODEX_HOME 下的 arilien-space-windows/reports。全量盘点显示逻辑大小，分配空间以系统查询值估计。硬链接和查询失败项按未知处理。监控逻辑大小不能代表磁盘唯一占用。

## 生成一次可确认的选择单

用户要求整理且同意验证时，可以用下列命令。它只处理有源代码、匹配当前 Python 字节码版本和时间戳、能在独立副本中重新编译的缓存，不执行源码。也会显示其余文件的占用。确认没有跨工程引用，留存输出的清单目录 B 和摘要 PIN。没有候选就不问。

```powershell
py -3 -I -B -S -X utf8 $Tool ready $Root
```

**其它项目请按下面的完整流程。** 用户不需要手填 JSON。不要自动将临时扩展名、缓存目录或未引用素材标为可重建。没有独立验证就只列待核。盘点规则用 UTF-8 JSON，键为从根目录起的相对路径，统一用正斜杠。条目写实际依据。文件名以真实大小写为准。

```json
{
  "level":"L3",
  "entries":{"film.html":"当前时间线"},
  "protect":{"assets":"需保留的所有原件"},
  "rebuildable":{"work/probe.tmp":"已从独立副本验证能重建"},
  "retired":{"history/v1.txt":"仅在已确认被新版本取代时才列出"},
  "edges":{"film.html":["assets"]},
  "unknown":{"notes":"材料待核"}
}
```

entries 为必须保留的入口。edges 补动态依赖。没有该路径就不要写示例键。只读摸底可只写 level。L1 保交付，L2 保定制，L3 保重出，L4 保历史恢复。不能因选级自动清除历史。scan 支持 --previous 上次同根报告和 --duplicates，可选，后者需要读取更多文件。

```powershell
py -3 -I -B -S -X utf8 $Tool project scan $Root $Policy $Report
py -3 -I -B -S -X utf8 $Tool project package $Report $Copy
py -3 -I -B -S -X utf8 $Tool project verify $Report $Copy
```

最后一行只校验副本文件，不会授予移动资格。纯字节码场景可追加 cache。其他场景需要独立离线测试。在无法读取原目录和网络的独立环境中实际打开、修改并重出，检查文件、时间线、字幕、声音、位深和色彩。单纯播放代理不合格。外部验证由实际验收者负责，这个工具不会启动 Windows Sandbox 或证明陈述真实。不可伪造测试、复用旧结果或用自报文字绕开保护。

验收记录为独立文件，含 audit（本次 audit.json 的小写 SHA-256）、package（绝对副本目录）、offline、original_disconnected、passed 三个布尔值 true，以及具体的 test、result、reviewer。移动选择说明为另一个 JSON，含 ids（inventory.csv 中数字编号数组）、impact、recovery、external_review、test_result 四个非空说明，warnings（按 warnings.json 的从 0 开始的序号字符串逐项写核实结果，无警告则空对象），unresolved 必须为空数组。新增文件及不明引用都先停下检查。

```powershell
py -3 -I -B -S -X utf8 $Tool project verify $Report $Copy external $Evidence
py -3 -I -B -S -X utf8 $Tool project prepare $Report $Selection
py -3 -I -B -S -X utf8 $Tool batch review $B $Report
```

一个项目也走 batch，可追加其他相关报告，包含只扫描的暂缓项目。检查 review.md、choices.csv、keep.csv、related.csv。若为只读汇总，末尾加 --view-only。保存展示时的清单摘要。只接受用户本人的明确选择，摘要和参数只供核对，不能替代授权。

## 单次执行和撤回

在用户明确同意本单推荐项时，Choice 才可设为 recommended。其他情况按明确同意的组号精确指定，例如 P1A,P2B。不得把用户的疑问解释为同意。参数都是已记录变量，不让用户抄写。

```powershell
py -3 -I -B -S -X utf8 $Tool batch move $B --confirmed-review-sha256 $PIN --once $Choice
```

保留输出的子清单摘要、总回执摘要和所在目录。每个项目同级新建一个专有撤回区，任何人仍可从资源管理器访问。多项目先整体预检，运行时断电或并发写入可能只完成一部分。发生中断就停止，按 execution/selection.json 的原摘要与各子目录 batch.json、move.jsonl 对照实际状态，禁止重试整批。重开工程复核。以下命令按用户意图分别使用。

```powershell
# 只读复核
py -3 -I -B -S -X utf8 $Tool batch recheck $B --receipt-sha256 $ReceiptPin
# 用户明确撤回本批
py -3 -I -B -S -X utf8 $Tool batch undo $B --receipt-sha256 $ReceiptPin
# 仅中断时核对 selection.json 内该子项目 code、token 后有针对性地恢复
py -3 -I -B -S -X utf8 $Tool project restore $Part --confirmed-plan-sha256 $PartPin
```

切勿据当前文件重新计算授权摘要。回执无法恢复已被清空的文件。不要搬动、改名、删除撤回区或回执。外部软件写回同名内容时保留双方。重试前先核实实际状态。
