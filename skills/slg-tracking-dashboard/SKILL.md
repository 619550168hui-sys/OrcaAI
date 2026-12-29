---
name: slg-tracking-dashboard
description: 为 SLG 游戏功能设计打点/埋点、TLOG 字段与配套数据看板，并从结构化 JSON 生成可交付 Excel。适用于用户提出“打点”“埋点”“TLOG”“数据看板”“打点方案转 Excel”等需求；不用于需要复杂数据治理、跨系统迁移或行业研究的完整数据分析方案。
---

# SLG 打点与看板生成

把功能文档转成结构化打点方案和看板定义，最终用随附脚本生成一份 Excel。

## 工作流

1. 阅读用户提供的功能文档及项目内已有打点命名；不要改动源文档。
2. 明确核心操作、看板受众、要回答的业务问题、关联系统和可复用的历史命名。
3. 按下列约束设计 JSON。以 [schema_template.json](assets/schema_template.json) 为起点，不直接修改模板文件。
4. 将任务 JSON 放在当前项目的主题目录或其 `_work` 子目录。
5. 运行：

   ```powershell
   python <本Skill目录>\scripts\generate_excel.py <输入JSON> --output-dir <交付目录>
   ```

   输出目录必须遵守当前项目的 `AGENTS.md` 或用户明确指定的文档目录；不要默认写到桌面。
6. 查看终端汇总和工作簿的“自检结果”页。存在“不通过”时修正 JSON 后重新生成；“关注”项需人工判断。
7. 最终只交付 Excel，并给出绝对路径链接；JSON 可留在 `_work` 作为中间文件。

## 打点约束

- 事件名使用 `evt_模块_动作`，优先复用项目已有命名。
- 覆盖入口曝光、点击/提交、成功结算、失败/异常/取消等完整生命周期，不能只设计成功路径。
- `report_end` 只能是 `后端`、`前端` 或 `混合`。混合事件的每个字段必须填写 `collector`。
- 字段名使用英文 `snake_case`；类型只允许 `int` 或 `string`。
- 每个字段必须有一句话说明和真实感示例值。
- 每个业务事件通常包含 `role_id` 或 `account_id`；系统快照等例外需能解释。
- 资源或货币变化优先记录 `before` 与 `after`，不要只记录差值。
- 跨事件转化必须设计稳定关联键，例如 `request_id`。
- 需要配置表映射的 ID 必须列入 `id_mappings`。

## 看板约束

- 看板只保留真正用于决策的指标，不机械复制全部打点字段。
- `filters` 第一项为“日期范围”，其余筛选器按业务需要添加。
- 名称含“率、占比、人均、平均、渗透”的列必须填写完整公式，写明分子、分母及统计范围。
- 无强关联键、只能近似关联的指标设置 `approx: true`。
- 每个看板至少有一列“诊断结论”或“健康度标记”，给出可执行阈值。
- 漏斗链路放入 `sub_table`，主表保持简洁。
- 看板中的数据行是空白模板，不填造假的示例业务数据。

## JSON 结构

顶层字段：

- `feature_name`、`version`、`modify_reason`
- `id_mappings[]`: `field`、`desc`、`mapping_note`
- `tracking_events[]`: `event_name`、`event_cn`、`report_end`、`fields[]`
- `fields[]`: `field`、`type`、`desc`、`example`，混合采集时另填 `collector`
- `dashboards[]`: `dashboard_name`、`filters[]`、`columns[]`，可选 `sub_table`
- `columns[]`: `header`，按需填写 `formula`、`example`、`approx`

脚本固定生成“说明、打点方案、看板方案、自检结果”四个工作表。

## 边界

如果用户要求跨天双写、历史数据迁移、完整数据治理、行业对标或复杂统计建模，不要强行塞进该 Excel 模板；改为按用户需要输出独立分析方案。

