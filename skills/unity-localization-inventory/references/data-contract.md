# 数据契约与运行说明

Codex 分析工程并准备 UTF-8 JSON。查表脚本为固定 KEY 填写简体中文和证据，导出脚本按核对后的 JSON 生成 Excel。

## 基准语言表

简体中文统一以用户提供的 `C:\Users\yanghui02\Downloads\小闪\Y-语言表.xlsx` 为准。读取 `LangStringCN` 页签，B 列为 `id`，C 列为 `value`，第 4 行起为数据。工作簿单元格作为源数据读取。

`scripts/apply_language_baseline.py` 按原始字符串精确匹配已确认的固定 KEY，重填 `text` 和 `languageEvidence`。命中时记录工作簿路径、页签和 B/C 单元格。未命中、`value` 为空或同一 KEY 的非空值冲突时，中文留空，保留 KEY 并正常计数，批注写明原因。基准文件无法读取或表头不符时，报告核对失败。写死文本和动态配置沿用各自的工程证据。

## JSON v1

顶层必须提供 `version: 1`、`feature`（功能名）和以下五个数组，无记录用 `[]`。

| 数组 | 每条记录 |
|---|---|
| `prefabs` | `name` 实际名称；`path` 工程相对路径；`purpose` 用途；`relation` 功能关联；`evidence` 非空字符串数组 |
| `fixedKeys` | `sourceType` 必填，仅 `prefab`／`code`；`key` 字符串；`text` 简体中文字符串或空字符串；`prefabs` 已确认预制体相对路径数组；`evidence` 该来源类型的使用来源数组；`languageEvidence` 基准语言表来源或未匹配原因数组，由查表脚本填写 |
| `literals` | `position` 唯一使用位置；`kind` 为 `literal` 或 `expression`；`text` 原文／代码表达形式；`prefabs` 相对路径数组；`evidence` 来源数组；`variables` 变量说明数组（expression 时非空） |
| `configs` | `table` 已确认源表名称；`sheet` 源表页签或空字符串；`field` 语言字段；`usage` 读取用途；`evidence` 表定位及调用链数组 |
| `pending` | `sheet` 为 `prefabs`／`texts`／`config`；`known` 已知来源或内容；`reason` 未确认原因；`evidence` 非空来源数组 |

所有证据必须来自实际分析，不是生成器自动证明。代码引用包含路径、成员和行列；Prefab 包含路径、节点／序列化对象标识及属性；语言表含路径、页签、KEY 和简体中文列。预制体归属不明时 `prefabs: []`，不创造虚假路径。

### 来源类型扩展（保持 version: 1）

`prefab` 表示 KEY 固定写在预制体组件／序列化字段中；`code` 表示代码固定值或可还原的常量。代码中的 KEY 赋值到预制体仍归 `code`，`prefabs` 仅表达实际展示关联，不能用作来源类型推断。

固定 KEY 以 `[sourceType, key]` 为身份，同类型内合并；同 KEY 跨类型保留两条、计 2。各类型的 evidence、prefabs 及应用位置信息分别汇总，不跨类型复制。相同 KEY 的非空中文冲突在两种类型间也报错。

旧数据缺少 `sourceType` 或取值非法时拒绝导出，须回查实际来源后补齐；不能默认某一种来源或按旧关联字段猜测。只有已完成来源补齐的旧数据才继续适用下面的应用位置兼容规则。

### 应用位置扩展（保持 version: 1）

新的分析必须在每条 `fixedKeys` 和 `literals` 记录提供以下字段：

| 字段 | 内容 |
|---|---|
| `applications` | 类别字符串数组，仅允许 `界面`、`按钮`、`飘字`；无法确认时 `[]` |
| `applicationEvidence` | 分类依据字符串数组；存在已确认类别时非空，分别注明各类别对应的绑定／调用来源 |
| `applicationUnknownReasons` | 未确认原因字符串数组；类别为空时必须非空；已知与未知用途并存时保留未知来源及原因 |

类别按最终展示位置判断，详见统计规则。同来源类型内合并固定 KEY／合并重复位置时，三个字段分别去重汇总，不因已有某个类别而丢弃其它类别或未确认原因。输出类别固定顺序 `界面、按钮、飘字`，用顿号连接。F 列批注保存依据和原因；完全未知时 F 列留空但计数不变。

为兼容旧版分析 JSON，只有这三个字段全部不存在时，才自动使用空类别和批注 `旧数据未记录应用位置，尚未重新分析`。不能根据旧字段猜测类别。只提供部分新字段不当作旧数据：仍须有 applications 数组，并满足对应依据／原因要求。新生成的数据不能故意省略字段来绕过分析。

`position` 使用规范化 `/` 相对路径和精确位置，例如 `prefab:Assets/UIPrefabs/X.prefab:fileID=101:property=m_Text` 或 `code:Assets/@Scripts/X.cs:Class.Method:line=20:col=9:arg=0`。同一行多个位置要区分列／槽位；重复检索必须复用同一标识。嵌套／变体按实际实例绑定及覆盖证据辨别，不能按文案内容造标识。

已明确标明已注释的功能记录通常不输入；若保留在中间数据用于审计，须设置 `commentedOut: true` 和 `exclusionReason`（明确排除依据），程序排除它。未确认是否停用不可设置此标志。`fixedKeys.text` 缺失不是排除依据。

相同 KEY 的非空中文互相冲突、相同 position 的文本／类型冲突时程序报错，必须回到来源核实；不能随意选一条。KEY 使用字符串，不去掉前导零或改变大小写。无 KEY 文本不得带 `key`。动态配置不得带展开的 `key`／`keys`／`text`／`texts`。

只在目标功能需要的字段上追踪。数据表或字段无法确认时用 pending；仅页签无法确认允许正式配置来源 `sheet: ""`。

## 运行环境

调用 `load_workspace_dependencies` 得到 Node、Python、Node.js packages 的实际路径。查表使用该 Python 环境自带的 `openpyxl` 只读打开基准表。使用当前 Spreadsheets 技能要求的标记流程，在首个工作簿创建命令前运行其 `container_tools/mark_artifact_operation_started.mjs` 一次。

在会话临时目录建立指向返回 packages 目录的 `node_modules` junction（Windows）或 symlink；不要放在工程目录，不复制运行库。`--modules-dir` 显式传入返回 packages 路径，脚本通过官方包入口加载 artifact-tool，不依赖已安装 Skill 的相邻 node_modules。

以下命令中变量由当前会话设置为实际绝对路径；PowerShell 调用路径需要 `&`，值使用单引号或变量，避免把源文本拼成命令执行。

```powershell
& $pythonExe -X utf8 "$skillDir/scripts/apply_language_baseline.py" --input "$tempDir/analysis.json" --output "$tempDir/analysis-resolved.json"
if ($LASTEXITCODE -ne 0) { throw '基准语言表核对失败' }
& $nodeExe "$skillDir/scripts/export_inventory.mjs" --input "$tempDir/analysis-resolved.json" --modules-dir $modulesDir --preview-dir "$tempDir/previews"
& $nodeExe "$skillDir/scripts/verify_inventory.mjs" --input "$tempDir/analysis-resolved.json" --xlsx $resultPath --python $pythonExe
```

导出 JSON 返回 `output`（结果文件）、`total`、`pending` 数量和 `previews` 临时目录。默认输出 `D:\策划自建库\多语言`；`--output-dir` 只用于用户指定的路径或隔离测试，不能将测试文件混入正式输出。时间戳固定 Asia/Shanghai，文件名非法字符改 `_`；同秒冲突等待下一秒，最多重试 10 次，不覆盖旧文件。

三个页签固定表头；第二页签共六列，F1 为应用位置。有正式行时创建仅覆盖正式明细的 Excel 表以支持筛选（第二页签 B:F），无明细时不制造空明细。A2 为正式类型列 D 的 COUNTA 公式（空明细为 0），其它 A 列为空。单元格批注使用 Notes，保存位置、变量及应用分类依据／未知原因，不再增加其它列。数据文本按文本格式写入，保留 `=`、前导单引号、换行、非中文和数字形状 KEY。

同 KEY 在 `prefab` 和 `code` 两种来源中均有正式记录时，对应两行 B:F 设置浅橙色底色 `#FCE4D6`，A 列不着色。同类型内部重复或仅中文相同不标橙。A2 批注说明计数口径及橙色含义。

渲染预览只保存临时目录：每页前 12 行，以及位于后面的待确认区域。人工查看三个页签；跨来源标橙行、长文本等特殊行在必要时另查。源文本超过 Excel 单元格或行高限制时程序报错，不擅自截断／增列／改计数，报告具体位置并请求处理布局。

## 验证

`verify_inventory.mjs` 用返回的 Python 标准库 ZIP/XML 独立检查已保存的 XLSX，无需安装第三方 Python 包。检查页签顺序、完整单元格值、来源类型及其内部 KEY 唯一性、跨来源两行 B:F 的实际底色及 A 列／其它明细无误标、第六列类别顺序／合法值、未知原因批注、仅允许的总数公式、KEY 文本格式、缓存总数、冻结表头、明细筛选范围及全部预期批注。

```powershell
& $nodeExe "$skillDir/scripts/verify_inventory.mjs" --self-test "$tempDir/tests"
```

自检生成 `fixture.json`、`empty.json` 和 `legacy.json`，覆盖来源拆分、去重、标橙、信息隔离、空结果及已补来源但缺应用位置的旧数据；也检查缺来源类型的旧数据会被拒绝。用合成 JSON 直接测试导出和校验，查看三个页签及待确认区预览。基准查表另用实际存在、`value` 为空和未命中的 KEY 测试。正式统计时核对源码范围和每类证据。

安装后的技能不打包上述临时数据、输出、预览、node_modules 或依赖运行库。交付 RAR 应包含整个 `unity-localization-inventory` 顶层文件夹及其说明、参考文件和脚本。
