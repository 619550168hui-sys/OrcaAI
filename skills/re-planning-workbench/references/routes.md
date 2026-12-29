# 任务路由

所有路径相对工程根。选中一项后完整读取所列 SKILL.md 及其要求的参考资料。五个专项 Skill 同级，输入默认沿用功能名和已核对的入口；缺少信息先查证。组合任务从证据开始，按用户要的交付逐项调用，结果互不覆盖。

| 意图 | 入口 | 交接内容 |
|---|---|---|
| 查 UI 资源 | Skill/unity-prefab-inventory/SKILL.md | 主入口、弹窗、内嵌与候选分开，证据按 GUID 与位置 |
| 文案和语言 | Skill/unity-localization-inventory/SKILL.md | 实际展示分支与参数，基准表核对，输出到本功能多语言主题 |
| 用户明确发起人工用例 | Skill/unity-functional-test-cases/SKILL.md | 以核实实现为依据，保留两个页签与空的结果列 |
| 埋点与看板 | Skill/slg-tracking-dashboard/SKILL.md | 设计目标、既有事件和来源，生成四页工作簿并核对自检 |
| Unity 实测 | Skill/re-unity-qa/SKILL.md | 原有计划、用户手动基线、插件同步、运行证据、结果流程，Setup-ReQa.ps1 指定 -SkillsRoot 指向本工程 Skill |
| 表格生成支持 | Skill/spreadsheets/SKILL.md | 读相应流程，运行库与宿主依赖单独检查，不能将复制的说明当作已部署运行时 |
| 策划案与变更评审 | references/review.md | 输入、历史依据、建议与待确认项分开 |
| 配置检查、配置差异 | Skill/spreadsheets/SKILL.md | 锁定渠道、源表与主键，比较重复、缺失、引用、字段和有业务含义的异常 |
| 数值模拟 | Skill/spreadsheets/SKILL.md | 输入、假设、计算和敏感性验证分开，默认参数可调整，校验边界 |
| 数据复盘 | 总控 | 限定授权样本与日期，核对去重口径、观察窗口、实际分母与推断限制 |

只有汇总历史阻塞、样本和断言缺口时，读取工作台历史结果即可，不进入实测流程。自动化流程不能由总控代触发人工用例生成。