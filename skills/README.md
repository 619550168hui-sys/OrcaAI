# Codex Skills 汇总

本目录保存 Codex 已有技能（Agent Skills）。内容同步自本机 `C:\Users\yanghui02\.codex\skills`，同步日期：2026-12-29。

- **个人/项目安装技能**：11 个，位于 `skills/` 顶层。
- **Codex 内置系统技能**：7 个，位于 `skills/.system/`。
- `re-planning-workbench` 原为指向 `D:\PlannerHuiProject\资深系统策划\Skill\re-planning-workbench` 的目录联接（junction），仓库中已展开为实体文件；其余目录按原样复制。
- 本仓库只包含 `~/.codex/skills` 下的技能；`~/.codex/plugins/cache` 中由插件捆绑的技能（figma、remotion、spreadsheets 等）未包含在内。

## 目录结构

```text
skills/
├── .system/                       # Codex 内置系统技能（7 个）
│   ├── create-statusline/
│   ├── imagegen/
│   ├── match-settings-to-the-task/
│   ├── openai-docs/
│   ├── review-agent/
│   ├── skill-creator/
│   └── skill-installer/
├── anti-defensive-writing/        # 个人/项目技能（11 个）
├── dsh-subagent/
├── humanizer/
├── humanizer-zh/
├── karpathy-guidelines/
├── re-planning-workbench/
├── re-unity-qa/
├── slg-tracking-dashboard/
├── unity-functional-test-cases/
├── unity-localization-inventory/
├── unity-prefab-inventory/
└── README.md                      # 本索引
```

## 按需求快速选择

| 需求 | 推荐技能 |
| --- | --- |
| 中文文章/文档去“AI 味”、润色 | `humanizer-zh`（长文/博客/书稿）或 `humanizer`（职场公文、自媒体、中英双语、声调拟合） |
| 学术/技术/报告写作更直接、少免责声明 | `anti-defensive-writing` |
| 写代码、评审、重构时减少 LLM 常见错误 | `karpathy-guidelines` |
| 评审指定代码变更（只读） | `.system/review-agent` |
| 把子任务委派给 DeepSeek / DSH | `dsh-subagent` |
| 创建或更新 skill | `.system/skill-creator` |
| 安装 skill（官方列表或 GitHub） | `.system/skill-installer` |
| 查 Codex / ChatGPT Work 行为、配置、排障 | `.system/openai-docs` |
| 调整 Codex 自身设置（深度/速度/成本/并行） | `.system/match-settings-to-the-task` |
| 自定义 Codex CLI 状态栏 | `.system/create-statusline` |
| 生成或编辑位图（插画、纹理、mockup 等） | `.system/imagegen` |
| RE 系统策划工作台（档案检索、影响评审、策划案、配置核查、数值模拟、数据复盘、验收） | `re-planning-workbench` |
| RE 手游功能自动化测试 / QA 插件同步 / 续测 | `re-unity-qa` |
| 生成 Unity 人工测试用例 Excel | `unity-functional-test-cases` |
| 统计 Unity 功能多语言 KEY / 写死文本 | `unity-localization-inventory` |
| 导出 Unity 界面关联预制体清单 | `unity-prefab-inventory` |
| 设计 SLG 打点/埋点/TLOG 并生成看板 Excel | `slg-tracking-dashboard` |

## 个人/项目技能（11 个）

| 技能（目录） | 作用 | 适用场景 / 触发条件 | 备注与边界 |
| --- | --- | --- | --- |
| [`anti-defensive-writing`](anti-defensive-writing/SKILL.md) | 去除防御性写作：删掉不必要的免责声明、模糊限定、自我否定、道歉式措辞和过度解释，保留必要的范围、准确性、安全/法律/伦理/方法边界。 | 论文、摘要、引言、贡献声明、讨论、结论、技术说明、基金申请、产品/政策/专业报告等，希望文字更清楚、直接、简洁、有底气时。 | 纯写作指导，仅一个 `SKILL.md`，无脚本、无外部依赖。 |
| [`dsh-subagent`](dsh-subagent/SKILL.md) | 通过 DSH Subagent MCP（`dsh_*` 工具）把子任务派发给 DeepSeek / DSH 独立会话，支持继续、查看进度和停止；Codex 负责拆分、授权边界与验收。 | 有明确工作目录和验收标准的调查、实现与验证；用户要求用 DeepSeek/DS/DSH 作为 Codex 子 agent 时。 | 依赖已注册的 `dsh_subagent` MCP 连接；工具缺失时先排查连接状态。 |
| [`humanizer`](humanizer/SKILL.md) | 中文深度优化版“去 AI 味”重写：消除大模型腔、机器翻译腔、互联网黑话、模板八股和空洞宏大叙事，保留事实、观点与数据；支持英文/中英双语及写作样本声调拟合（Voice Matching）。 | 职场公文/汇报、自媒体（小红书/公众号）、技术博客/文档、日常沟通，或需要对标指定作者声调时。 | v3.0.0-cn，MIT；自带 `README.md`/`README_EN.md`、`agents/openai.yaml`。与 `humanizer-zh` 功能重叠，按场景二选一即可。 |
| [`humanizer-zh`](humanizer-zh/SKILL.md) | 中文去 AI 味（偏长文写作）：处理翻译腔、空洞大词、套路化对比句、口号式结尾、列表膨胀、标点误用、术语/大小写不一致、段落节奏不自然等问题。 | 博客、专栏、书稿、非虚构章节、产品分析、长文评论；用户说“去 AI 味”“润色成中文母语表达”“减少翻译腔”时。 | 自带 `references/`（patterns、corpus、voices 等）与 `README`/`CHANGELOG`；功能与 `humanizer` 重叠。 |
| [`karpathy-guidelines`](karpathy-guidelines/SKILL.md) | 编码行为准则：先思考再写代码、避免过度设计、做外科手术式小改动、显式暴露假设、定义可验证的成功标准。 | 编写、评审或重构代码时，用于减少 LLM 常见编码错误。 | 衍生自 Andrej Karpathy 的经验总结，MIT；取舍上偏谨慎而非速度，简单任务自行判断。 |
| [`re-planning-workbench`](re-planning-workbench/SKILL.md) | RE 系统策划工作台：多功能档案与历史资料检索、变更影响评审、策划案撰写、配置核查、数值模拟、数据复盘和跨交付物测试验收。 | RE 项目的策划工作流、资料检索、评审与交付验收；单项预制体/多语言/打点/人工用例/Unity 验收使用同级专项技能。 | 原为本机 junction；含 `scripts/desk_*` 本地工作台服务、路径/备份/交付脚本及 SQLite 数据，依赖 Windows、`openpyxl`、`mcp` 等；默认路径 `D:\PlannerHuiProject\资深系统策划` 需按环境调整。 |
| [`re-unity-qa`](re-unity-qa/SKILL.md) | RE 手游功能自动化测试：自动检查并补齐 Unity MCP、人工用例生成技能与 RE QA 插件，按确认的测试计划及玩家提交的 Excel 同步、验证并运行用例，交付结果 Excel。 | RE 功能自动化测试、QA 插件同步、部署修复与续测。 | 自带 `assets/upstream/`（Unity MCP for Unity 10.3.0 编辑器包、服务端与 `unity-mcp-skill` 快照）及该目录下 `assets/skills/unity-functional-test-cases` 内嵌副本用于自修复；需 Unity 编辑器/许可证、PowerShell 7、uv、Codex Spreadsheets 能力。仅编写人工用例时改用 `unity-functional-test-cases`。 |
| [`slg-tracking-dashboard`](slg-tracking-dashboard/SKILL.md) | 为 SLG 游戏功能设计打点/埋点、TLOG 字段与配套数据看板，并从结构化 JSON 生成可交付 Excel。 | 用户提出“打点”“埋点”“TLOG”“数据看板”“打点方案转 Excel”等需求时。 | 提供 `assets/schema_template.json` 与 `scripts/generate_excel.py`；不适用于复杂数据治理、跨系统迁移或行业研究类完整数据分析方案。 |
| [`unity-functional-test-cases`](unity-functional-test-cases/SKILL.md) | 根据功能名称和相关预制体，分析 Unity3D 手游代码、配置、资源及协议，归纳带证据与置信度的功能规则，生成两个页签的 Excel 人工测试用例。 | 明确要求编写测试用例、功能验收用例或根据实现整理测试文档时。 | 含 `scripts/export_cases.mjs`、`validate_cases.py` 与 `references/workbook-contract.md`；依赖 Node.js/Python 及 Codex Spreadsheets 能力；默认只读工程。不用于仅输入预制体名、仅查关联资源、改界面或自动执行测试（自动执行用 `re-unity-qa`）。 |
| [`unity-localization-inventory`](unity-localization-inventory/SKILL.md) | 分析 Unity 功能关联的预制体、代码和配置读取关系，统计面向玩家的固定语言 KEY、写死文本及动态配置来源，输出固定三页签 Excel。 | 明确要求多语言清单、语言 KEY 或展示文本统计时。 | 个人工具：默认工程 `D:\RE\dev`、结果目录 `D:\策划自建库\多语言`；需按项目知识库配置 `.claude/knowledge/client-knowledge-base-map.md` 等读取 KB；含 Node/Python 导出与校验脚本。仅输入预制体名且未要求文本统计时改用 `unity-prefab-inventory`。 |
| [`unity-prefab-inventory`](unity-prefab-inventory/SKILL.md) | 输入 Unity UI 界面预制体名称或路径，检索其关联预制体并默认导出 Excel 清单（界面依赖、弹窗、子项、特效、公共组件）。 | 界面依赖梳理；在 Unity 项目上下文中仅输入界面名也会触发。 | 纯磁盘分析，无需打开 Unity 或 Unity Search；默认本机 RE 项目 `D:\RE\dev`。不用于修改预制体、制作界面或仅要求打开 Unity Search。 |

### 易混淆技能对照

| 对比 | 区别 |
| --- | --- |
| `humanizer` vs `humanizer-zh` | 两者都做中文“去 AI 味”。`humanizer` 覆盖公文/自媒体/双语/声调拟合，偏通用润色；`humanizer-zh` 面向博客、书稿、长文评论，带模式/语料/作者声调参考库。 |
| `humanizer*` vs `anti-defensive-writing` | 前者消除机器腔与模板句式；后者专治“防御性写作”（过度免责、模糊限定、自我否定），不改变事实与必要边界。 |
| `unity-functional-test-cases` vs `re-unity-qa` | 前者只生成人工测试用例 Excel（只读分析）；后者做 RE 自动化测试全流程（部署/补齐环境、同步 QA 插件、执行用例并回填结果）。`re-unity-qa` 包内还内嵌了一份 `unity-functional-test-cases` 快照用于自修复。 |
| `unity-prefab-inventory` vs `unity-localization-inventory` | 前者输出界面关联预制体清单；后者统计多语言 KEY 与写死文本。仅输入预制体名而未要求文本统计时用前者。 |
| `re-planning-workbench` vs 其他 RE 专项技能 | 工作台负责资料检索、评审、策划案、配置核查、数值模拟、复盘与验收；单项预制体、多语言、打点、人工用例和 Unity 验收交给各自专项技能。 |
| `.system/skill-creator` vs `.system/skill-installer` | 前者创建/更新/校验 skill；后者从官方列表或 GitHub 安装 skill。 |
| `.system/review-agent` vs `karpathy-guidelines` | `review-agent` 是对指定代码变更的只读评审流程；`karpathy-guidelines` 是写/审/重构代码时的通用行为准则。 |

## Codex 内置系统技能（7 个）

| 技能（目录） | 作用 | 适用场景 / 触发条件 | 备注与边界 |
| --- | --- | --- | --- |
| [`.system/create-statusline`](.system/create-statusline/SKILL.md) | 创建并启用 Codex CLI 的自定义 MCP 状态栏，在终端页脚展示信息。 | 用户想自定义终端页脚/状态栏，或新增一个状态栏 provider 时。 | 提供 Python 起始模板 `assets/statusline.py`、TypeScript 协议参考 `references/statusline.d.ts` 与 UI 扩展版本文件。 |
| [`.system/imagegen`](.system/imagegen/SKILL.md) | 生成或编辑位图图像（照片、插画、纹理、精灵、mockup、透明背景抠图等）。 | 需要 AI 生成的位图素材，或基于参考图做变换/变体时。 | 默认用内置 `image_gen` 工具；回退 CLI `scripts/image_gen.py` 需 `OPENAI_API_KEY`。不用于 SVG/矢量/代码原生视觉或扩展既有图标体系。 |
| [`.system/match-settings-to-the-task`](.system/match-settings-to-the-task/SKILL.md) | 根据任务调整 Codex 自身设置（深度、速度、成本、并行）。 | 用户要求改设置，或当前目标与默认设置明显不匹配时。 | 通过 `tools.codex_settings__list` / `updatable` 字段最小化修改；仅要方案时只给建议、不直接启动 worker。 |
| [`.system/openai-docs`](.system/openai-docs/SKILL.md) | Codex / ChatGPT Work 行为问答、功能查找、配置与排障，以及 OpenAI API 首次接入与模型迁移的官方文档指引。 | 询问 Codex/ChatGPT Work 能力、设置、权限、工具可用性、模型迁移等；用户显式调用 `$openai-docs` 时。 | 随附多份 `references/`（自知识、模型选择/迁移、prompting、官方文档等）与抓取脚本；回答需查官方文档/更新日志并引用来源。已有 API 集成时的 API 问题不看本技能。 |
| [`.system/review-agent`](.system/review-agent/SKILL.md) | 对指定代码变更做只读、缺陷优先的评审，返回所有作者大概率会修复的可操作发现。 | 其他 agent 委派评审未提交修改、基线分支 diff、单个 commit 或自定义评审要求时。 | 只读：不改文件、不提交、不推送、不发评审评论、不转委派给其他 agent。 |
| [`.system/skill-creator`](.system/skill-creator/SKILL.md) | 创建或更新 Codex skill，编写范围合适的指令及所需支持资源。 | 需要新建 skill 或改进现有 skill 时。 | 提供 `scripts/init_skill.py`、`generate_openai_yaml.py`、`quick_validate.py`（依赖 PyYAML）及 `references/openai_yaml.md`。 |
| [`.system/skill-installer`](.system/skill-installer/SKILL.md) | 从官方精选列表或 GitHub 仓库（含私有仓库）列出并安装 Codex skill 到 `$CODEX_HOME/skills`。 | 用户要求列出可安装技能、安装 `.curated` / `.experimental` 技能，或从指定 repo path 安装时。 | 提供 `scripts/list-skills.py`、`install-skill-from-github.py`、`github_utils.py`；默认来源为 `openai/skills`。 |

## 技能文件结构说明

每个技能目录通常包含：

- `SKILL.md`（必需）：YAML frontmatter（`name`、`description`，Codex 依据 `description` 判断何时触发）+ 任务指令正文。
- `agents/openai.yaml`（可选）：Codex/OpenAI 插件与界面元数据。
- `references/`（可选）：按需查阅的详细规则、协议、模式库。
- `scripts/`（可选）：确定性脚本，如 Excel 导出、校验、扫描、安装等。
- `assets/`（可选）：模板、图标、上游包快照等静态资源。

## 使用与还原

只还原某个技能：

```powershell
Copy-Item -Recurse -Force .\skills\humanizer-zh "$env:USERPROFILE\.codex\skills\"
```

全量还原个人技能与系统技能（会包含隐藏的 `.system` 目录）：

```powershell
$dst = "$env:USERPROFILE\.codex\skills"
Get-ChildItem -Force .\skills -Directory | ForEach-Object {
  Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force
}
```

说明：

- 覆盖已有同名技能前请先备份本机 `~/.codex/skills`。
- `.system/` 由 Codex 内置管理，通常无需手动复制；如需恢复完整快照可一并拷贝。
- 技能中的脚本依赖以各技能 `SKILL.md` / `references/` 为准；本仓库仅保存文件，不会自动安装依赖。

## 注意事项

- 部分技能含个人环境的绝对路径与平台假设，例如 `D:\RE\dev`、`D:\策划自建库\多语言`、`D:\PlannerHuiProject\资深系统策划`、PowerShell 7、Windows 本地应用数据目录等；换机或分享给他人使用时请先修改为实际路径。
- `re-unity-qa/assets/upstream/` 与 `re-unity-qa/assets/skills/` 是随技能打包的上游快照/自修复资源，不是独立技能入口；Codex 只识别顶层技能目录及其 `SKILL.md`。
- 第三方许可文件保留在各自目录：`humanizer/LICENSE`、`humanizer-zh/LICENSE`、`re-unity-qa/assets/upstream/**/LICENSE*`、`.system/*/LICENSE.txt` 等。
- 上传前已扫描文本文件中的常见密钥/令牌模式，未发现凭据或私钥内容。
