# OrcaAI

本仓库用于保存和共享 Codex 技能（Agent Skills），并提供逐项作用说明，方便区分、查找与还原。

## 技能索引

完整说明见 [skills/README.md](skills/README.md)，包含每个技能的作用、适用场景、备注边界、易混淆技能对照以及还原方法。

概览：

- **个人/项目技能（11 个）**：`anti-defensive-writing`、`dsh-subagent`、`humanizer`、`humanizer-zh`、`karpathy-guidelines`、`re-planning-workbench`、`re-unity-qa`、`slg-tracking-dashboard`、`unity-functional-test-cases`、`unity-localization-inventory`、`unity-prefab-inventory`
- **Codex 内置系统技能（7 个，位于 `skills/.system/`）**：`create-statusline`、`imagegen`、`match-settings-to-the-task`、`openai-docs`、`review-agent`、`skill-creator`、`skill-installer`

## 目录结构

```text
.
├── README.md
└── skills/
    ├── .system/               # Codex 内置系统技能
    ├── <个人技能目录>/         # 各技能（SKILL.md + references/scripts/assets 等）
    └── README.md              # 技能索引与注释备注
```

## 快速分类

| 分类 | 技能 |
| --- | --- |
| 写作与润色 | `humanizer`、`humanizer-zh`、`anti-defensive-writing` |
| 编码 / 评审 / 技能管理 | `karpathy-guidelines`、`review-agent`、`skill-creator`、`skill-installer`、`dsh-subagent` |
| Unity / 游戏策划与 QA | `re-planning-workbench`、`re-unity-qa`、`unity-functional-test-cases`、`unity-localization-inventory`、`unity-prefab-inventory`、`slg-tracking-dashboard` |
| Codex 自身配置 / 文档 / 多媒体 | `create-statusline`、`match-settings-to-the-task`、`openai-docs`、`imagegen` |

## 来源同步

`skills/` 同步自本机 `C:\Users\yanghui02\.codex\skills`，同步时未发现密钥/令牌等敏感内容。部分技能包含个人环境路径（如 `D:\RE\dev`、`D:\PlannerHuiProject\资深系统策划`），在其他机器使用前请按实际环境调整，详见 [skills/README.md](skills/README.md)。
