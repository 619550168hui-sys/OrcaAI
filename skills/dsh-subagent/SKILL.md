---
name: dsh-subagent
description: 当用户要求用 DeepSeek、DS 或 DeepSeek Harness（DSH）作为 Codex 子 agent 时，通过 DSH Subagent MCP 委派、继续、查看进度或停止任务。适用于有明确工作目录和验收标准的调查、实现与验证。
---

# 用 DeepSeek 执行子任务

通过已注册的 `dsh_subagent` MCP 连接使用 `dsh_*` 工具。Codex 负责拆分、授权边界和验收。DeepSeek 通过独立的 DSH 会话执行，无法看到主对话。工具缺失时，报告连接状态，说明需打开新的 Codex 会话或用项目的 `doctor` 排查。仅在用户要求部署或修复时改安装或账号设置。

## 派发

- 委派一个可独立验收的结果，带上必要的项目事实、已知证据和验证方法。可并行的修改任务按文件分配写入范围。任务需要项目私有内容时，仅提供当前任务所需且获准发送给已配置模型提供方的信息。
- 用 `dsh_start` 提交 `cwd`（项目绝对路径）、简短的 `name` 和完整的 `task`。调查显式设 `permission: read-only`。获准编辑项目时设 `workspace-write`，在任务中进一步列明可写路径。DSH 的权限独立于 Codex。保留默认 `standard` preset、`deepseek-flash` 和 `max` 推理，除非用户指定其他受支持的选项。
- 适用时传达项目的 `AGENTS.md` 约定。用户要求的导出目录若在 DSH 可写范围外，由 Codex 接收内容、按原目录与权限流程落盘。

### 发给 DeepSeek 的提示词

将括号里的内容换成当前任务的实际信息，删去无关段落。

> 你是 Codex 委派的 DeepSeek 子 agent。请在【项目绝对路径】内完成【一个可独立验收的结果】。
>
> 背景与线索：【相关入口、复现步骤、已知事实、适用的项目约定】。
>
> 工作范围：【只读调查，或列明允许写入的文件与目录】。执行【允许的命令或测试】。保留工作区已有修改。遇到需要扩大范围、额外权限或不可逆操作的步骤时，先回报所需决定和已取得的证据。
>
> 验收标准：【可观察的预期行为】。用【相关测试、复现步骤或源码引用】验证。证据不足时明确标为推断或未验证。
>
> 回报结论、关键文件与行号、实际执行的检查及结果、改动清单和剩余问题。发现范围内的可恢复问题时一并处理并复验。

## 收取、追问与验收

1. 保存启动返回的 `id`，后续传作 `agent_id`。同时记录目标、验收标准和下一步。启动回执只证明任务已受理。
2. 每次启动或追问获接收后，在支持回调的 Codex 会话调用一次 `dsh_watch`。收到 `watching` 回执后可做独立工作。只剩子任务结果时结束当前回复，由 `dsh_completion` 唤醒验收。已登记回调时不要再等待或轮询。回调不可用时，保留一次不带 `seconds` 的 `dsh_wait`，直到任务进入终态。等待超时表示观察结束，可用同一 ID 继续等待。
3. 收到结果后核对终态、`finish_reason`、变更和验证证据。内联结果有 `truncated_fields` 时按需读取 `result_path`。回调异常只代表交付状态不明，先查回执与已保存的结果，再决定是否需要补收。验收通过后把结果纳入主任务。
4. 同一任务的补充工作在 agent 空闲后用 `dsh_followup`。新任务或 `context_exhausted` 用新 agent，交接已验证的结果与剩余工作。需恢复 ID 时用 `dsh_list` 按路径和名称筛选。只在用户问进度或排错时用 `dsh_status` 或 `dsh_events`。
5. 用户叫停时，已登记的回调用 `dsh_unwatch` 撤销，传入 `agent_id` 和 `result_path` 所在目录作为 `output_dir`，再用 `dsh_interrupt` 并确认停止。检查已经落盘的变更。

[MCP 用法与工具](https://github.com/dqtz5vpvj9-create/dsh-subagent-mcp/blob/8ee8a8152e4f7fa1d805bb40e8f1a10fecceabd4/docs/usage.md)
[安装与诊断](https://github.com/dqtz5vpvj9-create/dsh-subagent-mcp/blob/8ee8a8152e4f7fa1d805bb40e8f1a10fecceabd4/docs/setup.md)
