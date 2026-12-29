# 输出实测结果

自动化测试结果统一交付为 Excel（`.xlsx`），保存到 `D:\codexProject\RE\<主题>\`。以本轮已核对的源工作簿、候选清单和实际执行记录生成结果副本。保留原用例编号、名称、顺序及用例文本，在「测试用例」页签回填「测试结果」「备注」。保留旧版，避免覆盖输入工作簿。

- 逐项记录为 UTF-8 JSON 数组，每项有 `id`、`status`、`notes`。备注写实际表现、可用证据定位，以及阻塞或未验证的具体原因。未执行用例也须记录判定和原因。
- 实际使用 GM 时，在同一工作簿的「GM 执行日志」独立页签记录时间、关联用例、用途、实际指令与参数、作用范围（目标服和账号等）及准备后的核对结果。每项 GM 记录的 JSON 字段为 `time`、`caseId`、`purpose`、`command`、`scope`、`verification`。多条用例共用的准备可将 `caseId` 留空，在用途里注明关联用例。只记录实际执行的命令。

用 Codex 工作区依赖提供的 Node.js 和对应的 node_modules 路径运行回填脚本。最后一个参数为 GM 执行记录的 UTF-8 JSON 数组文件，实际使用 GM 时须传入。

```text
<node> scripts/Fill-ReQaResults.mjs <源.xlsx> <候选.json> <逐项记录.json> <输出.xlsx> <node_modules 路径> [GM执行日志.json]
```

脚本核对源文件哈希、用例编号、名称和行序，并校验保存后的结果和 GM 记录。交付前按 Spreadsheets 规则复核原用例数量和判定统计，检查结果与证据对应关系和工作簿显示，再提供最终 Excel 的绝对路径链接。
