#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_excel.py
------------------
SLG打点看板生成Skill · 核心渲染脚本

用途：
    读取一份符合本Skill规定JSON结构的"功能打点与看板设计数据"文件，
    渲染成一份结构化、可直接转交程序/BI的Excel文件（.xlsx），
    默认输出到当前工作目录，文件名 = 功能名称（feature_name字段）。

用法：
    python generate_excel.py 输入数据.json
    python generate_excel.py 输入数据.json --output-dir "自定义目录"
    python generate_excel.py 输入数据.json --name "自定义文件名(不含后缀)"

也支持直接双击运行（不带任何参数）：
    - 如果脚本所在目录下只有一份JSON（不算schema_template.json），会自动使用它；
    - 有多份则列出来让你选序号；
    - 一份都没有则会提示你把JSON文件拖进弹出的窗口，或直接粘贴文件路径。

JSON结构说明见 Skill 根目录的 SKILL.md 与 assets/schema_template.json。
"""

import os
import re
import sys
import json
import platform
import argparse
import traceback
from pathlib import Path


# ============================================================
# 0. 依赖检查
#    Skill 脚本不自行联网或修改 Python 环境；缺少依赖时给出明确提示。
# ============================================================


def _ensure_openpyxl():
    try:
        import openpyxl  # noqa: F401
        return
    except ImportError:
        pass

    print("未检测到 openpyxl，本脚本无法生成 Excel。")
    print("请在获得环境变更许可后执行：")
    print("    " + sys.executable + " -m pip install openpyxl")
    sys.exit(1)


_ensure_openpyxl()

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ============================================================
# 0. 通用工具
# ============================================================

VALID_TYPES = {"int", "string"}
VALID_REPORT_END = {"后端", "前端", "混合"}


def get_default_output_path():
    """默认写入调用者当前目录，避免绕过项目的文档导出约定。"""
    return Path.cwd()


def sanitize_filename(name):
    name = re.sub(r'[\\/:*?"<>|]', "_", str(name)).strip()
    return name or "未命名功能"


# ============================================================
# 1. 样式定义（尽量贴近 打点.png / 看板.png 的视觉风格）
# ============================================================

THIN = Side(style="thin", color="FFBFBFBF")
BORDER_ALL = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

FILL_EVENT_TITLE = PatternFill("solid", fgColor="FFFCE4A0")   # 事件标题行-淡黄
FILL_COL_HEADER = PatternFill("solid", fgColor="FF1F4E78")    # 列头行-深蓝
FILL_BAND_1 = PatternFill("solid", fgColor="FFFFFFFF")        # 数据行-白
FILL_BAND_2 = PatternFill("solid", fgColor="FFE2EFDA")        # 数据行-浅绿
FILL_FILTER = PatternFill("solid", fgColor="FF31859C")        # 筛选行-青色
FILL_DASH_TITLE = PatternFill("solid", fgColor="FFFCE4D6")    # 看板标题行-浅橙
FILL_FORMULA_ROW = PatternFill("solid", fgColor="FFF2F2F2")   # 公式说明行-浅灰
FILL_SUBTABLE_TITLE = PatternFill("solid", fgColor="FFDDEBF7")  # 子表标题-浅蓝
FILL_SELFCHECK_OK = PatternFill("solid", fgColor="FFE2EFDA")
FILL_SELFCHECK_WARN = PatternFill("solid", fgColor="FFFFF2CC")
FILL_SELFCHECK_BAD = PatternFill("solid", fgColor="FFFFC7CE")

FONT_EVENT_TITLE = Font(bold=True, size=12, color="FFB03A2E")
FONT_REPORT_END = Font(bold=True, size=10, color="FF1F4E78")
FONT_EVENT_DESC = Font(italic=True, size=10, color="FF595959")
FONT_COL_HEADER = Font(bold=True, size=10, color="FFFFFFFF")
FONT_FIELD_NAME = Font(bold=True, size=10, color="FF000000")
FONT_NORMAL = Font(size=10, color="FF000000")
FONT_FORMULA = Font(italic=True, size=9, color="FF7F7F7F")
FONT_APPROX = Font(bold=True, size=10, color="FFC00000")
FONT_FILTER_LABEL = Font(bold=True, size=10, color="FFFFFFFF")
FONT_FILTER_ITEM_MUST = Font(bold=True, size=10, color="FF000000")
FONT_FILTER_ITEM_OPT = Font(size=10, color="FFC00000")
FONT_DASH_TITLE = Font(bold=True, size=13, color="FFB03A2E")

REPORT_END_DOT = {"后端": "\u25CF 后端(Server)", "前端": "\u25CF 前端(Client)", "混合": "\u25CF 混合(Client+Server)"}

ALIGN_WRAP = Alignment(wrap_text=True, vertical="center", horizontal="left")
ALIGN_CENTER = Alignment(wrap_text=True, vertical="center", horizontal="center")


def set_cell(ws, row, col, value, font=None, fill=None, align=ALIGN_WRAP, border=BORDER_ALL):
    c = ws.cell(row=row, column=col, value=value)
    if font:
        c.font = font
    if fill:
        c.fill = fill
    if align:
        c.alignment = align
    if border:
        c.border = border
    return c


# ============================================================
# 2. 打点表渲染（Sheet 1: 打点方案）
# ============================================================

TRACKING_COLS = ["字段名", "类型", "说明", "举例", "采集端"]
TRACKING_COL_WIDTH = [22, 8, 34, 26, 10]


def build_tracking_sheet(wb, events):
    ws = wb.create_sheet("打点方案")
    for i, w in enumerate(TRACKING_COL_WIDTH, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B1"

    row = 1
    for ev in events:
        event_name = ev.get("event_name", "evt_unknown")
        event_cn = ev.get("event_cn", "")
        report_end = ev.get("report_end", "后端")
        fields = ev.get("fields", [])

        # 事件标题行
        set_cell(ws, row, 1, "\U0001F4CC " + event_name, font=FONT_EVENT_TITLE, fill=FILL_EVENT_TITLE)
        set_cell(ws, row, 2, "上报端：" + REPORT_END_DOT.get(report_end, report_end),
                  font=FONT_REPORT_END, fill=FILL_EVENT_TITLE)
        set_cell(ws, row, 3, event_cn, font=FONT_EVENT_DESC, fill=FILL_EVENT_TITLE)
        for col in (4, 5):
            set_cell(ws, row, col, "", fill=FILL_EVENT_TITLE, border=BORDER_ALL)
        ws.row_dimensions[row].height = 20
        row += 1

        # 列头行
        ws.row_dimensions[row].height = 18
        for ci, name in enumerate(TRACKING_COLS, start=1):
            set_cell(ws, row, ci, name, font=FONT_COL_HEADER, fill=FILL_COL_HEADER, align=ALIGN_CENTER)
        row += 1

        # 字段行
        for fi, f in enumerate(fields):
            band = FILL_BAND_1 if fi % 2 == 0 else FILL_BAND_2
            set_cell(ws, row, 1, f.get("field", ""), font=FONT_FIELD_NAME, fill=band)
            set_cell(ws, row, 2, f.get("type", ""), font=FONT_NORMAL, fill=band, align=ALIGN_CENTER)
            set_cell(ws, row, 3, f.get("desc", ""), font=FONT_NORMAL, fill=band)
            set_cell(ws, row, 4, f.get("example", ""), font=FONT_NORMAL, fill=band)
            set_cell(ws, row, 5, f.get("collector", report_end), font=FONT_NORMAL, fill=band, align=ALIGN_CENTER)
            ws.row_dimensions[row].height = 30
            row += 1

        row += 1  # 事件间空行

    return ws


# ============================================================
# 3. 看板表渲染（Sheet 2: 看板方案）
# ============================================================


def build_dashboard_sheet(wb, dashboards):
    ws = wb.create_sheet("看板方案")
    ws.freeze_panes = "B1"

    row = 1
    max_col_used = 6
    for db in dashboards:
        name = db.get("dashboard_name", "未命名看板")
        filters = db.get("filters", [])
        columns = db.get("columns", [])
        sub_table = db.get("sub_table")

        n_cols = max(len(columns), 6)
        max_col_used = max(max_col_used, n_cols)

        # 看板名称行
        set_cell(ws, row, 1, "\U0001F4CA " + name, font=FONT_DASH_TITLE, fill=FILL_DASH_TITLE)
        for col in range(2, n_cols + 1):
            set_cell(ws, row, col, "", fill=FILL_DASH_TITLE, border=BORDER_ALL)
        ws.row_dimensions[row].height = 22
        row += 1

        # 筛选行
        set_cell(ws, row, 1, "需要支持的筛选：", font=FONT_FILTER_LABEL, fill=FILL_FILTER, align=ALIGN_CENTER)
        for idx, flt in enumerate(filters, start=1):
            col = idx + 1
            must = ("日期" in flt) or idx == 1
            text = str(idx) + "." + flt
            font = FONT_FILTER_ITEM_MUST if must else FONT_FILTER_ITEM_OPT
            set_cell(ws, row, col, text, font=font, fill=FILL_FILTER, align=ALIGN_CENTER)
        for col in range(len(filters) + 2, n_cols + 1):
            set_cell(ws, row, col, "", fill=FILL_FILTER, border=BORDER_ALL)
        row += 1

        header_row = row
        formula_row = row + 1

        # 列头 + 公式说明行
        ws.row_dimensions[header_row].height = 26
        ws.row_dimensions[formula_row].height = 75
        for ci, colinfo in enumerate(columns, start=1):
            header_text = colinfo.get("header", "")
            is_approx = bool(colinfo.get("approx"))
            if is_approx:
                header_text = header_text + "（近似）"
            set_cell(ws, header_row, ci, header_text, font=FONT_APPROX if is_approx else FONT_COL_HEADER,
                      fill=FILL_COL_HEADER, align=ALIGN_CENTER)
            note = colinfo.get("formula") or colinfo.get("example") or ""
            set_cell(ws, formula_row, ci, note, font=FONT_FORMULA, fill=FILL_FORMULA_ROW)
        row = formula_row + 1

        # 占位数据行（浅绿banding，供BI/取数后填充，不预置假数据）
        for r in range(4):
            band = FILL_BAND_1 if r % 2 == 0 else FILL_BAND_2
            for ci in range(1, len(columns) + 1):
                set_cell(ws, row, ci, "", fill=band)
            ws.row_dimensions[row].height = 18
            row += 1

        # 子表（近似关联的漏斗类明细）
        if sub_table:
            row += 1
            sub_title = sub_table.get("title", "明细")
            sub_cols = sub_table.get("columns", [])
            set_cell(ws, row, 1, "\u21B3 " + sub_title, font=Font(bold=True, size=10, color="FF1F4E78"),
                      fill=FILL_SUBTABLE_TITLE)
            for col in range(2, max(len(sub_cols) + 1, 2) + 1):
                set_cell(ws, row, col, "", fill=FILL_SUBTABLE_TITLE, border=BORDER_ALL)
            row += 1
            # 沿用主表首列（维度/ID列）作为关联键
            first_dim_header = columns[0].get("header", "ID") if columns else "ID"
            set_cell(ws, row, 1, first_dim_header, font=FONT_COL_HEADER, fill=FILL_COL_HEADER, align=ALIGN_CENTER)
            for ci, sc in enumerate(sub_cols, start=2):
                set_cell(ws, row, ci, sc, font=FONT_COL_HEADER, fill=FILL_COL_HEADER, align=ALIGN_CENTER)
            row += 1
            for r in range(3):
                band = FILL_BAND_1 if r % 2 == 0 else FILL_BAND_2
                for ci in range(1, len(sub_cols) + 2):
                    set_cell(ws, row, ci, "", fill=band)
                row += 1

        row += 2  # 看板间空行

    for i in range(1, max_col_used + 1):
        ws.column_dimensions[get_column_letter(i)].width = 24

    return ws


# ============================================================
# 4. 机械自检（Sheet 3: 自检结果）—— 规则可核验的部分
#    语义级自检（生命周期是否完整、关联键是否合理等）仍需
#    设计者/AI在生成JSON前依据 SKILL.md 的方法论人工把关，
#    本脚本仅兜底做"格式与硬规则"层面的自动校验。
# ============================================================


def mechanical_selfcheck(data):
    results = []  # (category, item, status[OK/WARN/BAD], note)

    events = data.get("tracking_events", [])
    dashboards = data.get("dashboards", [])

    if not events:
        results.append(("打点", "是否存在打点事件", "BAD", "tracking_events 为空"))
    fail_keywords = ("失败", "fail", "异常", "退出", "取消", "cancel", "不足", "超时")
    hit_fail_path = False

    for ev in events:
        ev_name = ev.get("event_name", "(未命名事件)")
        report_end = ev.get("report_end", "")
        if report_end not in VALID_REPORT_END:
            results.append(("打点-" + ev_name, "上报端是否合法", "BAD",
                             "report_end=%r 不在 后端/前端/混合 范围内" % report_end))
        else:
            results.append(("打点-" + ev_name, "上报端是否标注", "OK", report_end))

        fields = ev.get("fields", [])
        if not fields:
            results.append(("打点-" + ev_name, "字段是否为空", "BAD", "该事件没有任何字段"))
            continue

        field_names = set()
        for f in fields:
            fname = f.get("field", "")
            ftype = f.get("type", "")
            fdesc = f.get("desc", "")
            fexample = f.get("example", "")
            field_names.add(fname)

            if ftype not in VALID_TYPES:
                results.append(("打点-" + ev_name, "字段[%s]类型是否合法" % fname, "BAD",
                                 "type=%r，本Skill仅允许 int/string" % ftype))
            if not fdesc:
                results.append(("打点-" + ev_name, "字段[%s]是否有说明" % fname, "BAD", "说明为空"))
            if not fexample:
                results.append(("打点-" + ev_name, "字段[%s]是否有举例" % fname, "BAD", "举例为空"))

            text_blob = (fdesc or "") + (fexample or "") + (fname or "")
            if any(k in text_blob for k in fail_keywords):
                hit_fail_path = True

        if not (field_names & {"role_id", "account_id"}):
            results.append(("打点-" + ev_name, "是否包含账号/角色标识字段", "WARN",
                             "未发现 role_id / account_id，若非快照类事件请确认是否遗漏"))
        else:
            results.append(("打点-" + ev_name, "是否包含账号/角色标识字段", "OK", "已包含"))

    if events and not hit_fail_path:
        results.append(("打点-全局", "是否覆盖异常/失败/退出路径", "WARN",
                         "全部事件的说明/举例中均未出现失败/异常/退出类关键词，请人工确认生命周期覆盖是否完整（P：禁止只打成功路径）"))
    elif events:
        results.append(("打点-全局", "是否覆盖异常/失败/退出路径", "OK", "检测到相关字段描述"))

    ratio_keywords = ("率", "占比", "人均", "平均", "渗透")
    if not dashboards:
        results.append(("看板", "是否存在看板", "WARN", "dashboards 为空（若本次仅设计打点，可忽略）"))

    for db in dashboards:
        db_name = db.get("dashboard_name", "(未命名看板)")
        filters = db.get("filters", [])
        columns = db.get("columns", [])

        if not any("日期" in f for f in filters):
            results.append(("看板-" + db_name, "是否包含强制日期筛选器", "BAD", "filters 中未发现日期相关筛选项"))
        else:
            results.append(("看板-" + db_name, "是否包含强制日期筛选器", "OK", "已包含"))

        has_diag_col = any(("诊断" in c.get("header", "") or "健康" in c.get("header", "")) for c in columns)
        if not has_diag_col:
            results.append(("看板-" + db_name, "是否包含诊断结论/健康度标记列", "WARN",
                             "未发现诊断/健康度列，生成脚本将自动补充占位列，请人工填写具体阈值判断规则"))
        else:
            results.append(("看板-" + db_name, "是否包含诊断结论/健康度标记列", "OK", "已包含"))

        for c in columns:
            header = c.get("header", "")
            formula = c.get("formula", "")
            is_ratio_col = any(k in header for k in ratio_keywords)
            if is_ratio_col and not formula:
                results.append(("看板-" + db_name, "指标[%s]是否写出完整公式" % header, "BAD",
                                 "该列名含比率/占比/人均类关键词，但 formula 为空，违反P4"))
            elif is_ratio_col and formula:
                if "÷" not in formula and "/" not in formula:
                    results.append(("看板-" + db_name, "指标[%s]公式格式" % header, "WARN",
                                     "formula 未见明显的除号，请确认分子分母书写完整"))

    return results


DIAG_PLACEHOLDER_COLUMN = {
    "header": "诊断结论/健康度标记",
    "formula": "由使用者按业务阈值人工设定：例如 成功率<50% 标『异常需排查』，50%~80% 标『关注』，>80% 标『健康』",
    "approx": False,
}


def build_selfcheck_sheet(wb, results):
    ws = wb.create_sheet("自检结果")
    headers = ["分类", "自检项", "结果", "说明"]
    widths = [18, 30, 8, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for ci, h in enumerate(headers, start=1):
        set_cell(ws, 1, ci, h, font=FONT_COL_HEADER, fill=FILL_COL_HEADER, align=ALIGN_CENTER)
    ws.freeze_panes = "A2"

    status_fill = {"OK": FILL_SELFCHECK_OK, "WARN": FILL_SELFCHECK_WARN, "BAD": FILL_SELFCHECK_BAD}
    status_text = {"OK": "通过", "WARN": "关注", "BAD": "不通过"}

    row = 2
    ok = warn = bad = 0
    for cat, item, status, note in results:
        fill = status_fill.get(status, FILL_BAND_1)
        set_cell(ws, row, 1, cat, font=FONT_NORMAL, fill=fill)
        set_cell(ws, row, 2, item, font=FONT_NORMAL, fill=fill)
        set_cell(ws, row, 3, status_text.get(status, status), font=Font(bold=True, size=10), fill=fill, align=ALIGN_CENTER)
        set_cell(ws, row, 4, note, font=FONT_NORMAL, fill=fill)
        if status == "OK":
            ok += 1
        elif status == "WARN":
            warn += 1
        else:
            bad += 1
        row += 1

    row += 1
    set_cell(ws, row, 1, "汇总", font=Font(bold=True, size=10), fill=FILL_BAND_2)
    set_cell(ws, row, 2, "通过 %d 项 / 关注 %d 项 / 不通过 %d 项" % (ok, warn, bad),
              font=Font(bold=True, size=10), fill=FILL_BAND_2)
    for col in (3, 4):
        set_cell(ws, row, col, "", fill=FILL_BAND_2)

    return ws, (ok, warn, bad)


# ============================================================
# 5. 说明页（Sheet 0）
# ============================================================


def build_info_sheet(wb, data, selfcheck_summary):
    ws = wb.create_sheet("说明", 0)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 70

    rows = [
        ("功能名称", data.get("feature_name", "")),
        ("方案版本", data.get("version", "V1.0")),
        ("修改说明", data.get("modify_reason", "首次设计")),
        ("生成工具", "SLG打点看板生成Skill · generate_excel.py"),
        ("自检结果", "通过 %d / 关注 %d / 不通过 %d（详见【自检结果】页，不通过项请务必修正后再转交程序/BI）" % selfcheck_summary),
        ("使用说明", "【打点方案】页可直接转交程序开发；【看板方案】页为模板/口径定义，可直接转交BI或前端搭建，"
                    "表内浅绿/白色banding行为待填充的数据占位行，不代表真实取数结果。"),
        ("类型规范", "本Skill为SLG简化版规范：字段类型仅允许 int / string 两种，力求打点简单直接、易于程序落地。"),
    ]
    for i, (k, v) in enumerate(rows, start=1):
        set_cell(ws, i, 1, k, font=Font(bold=True, size=10), fill=FILL_BAND_2)
        set_cell(ws, i, 2, v, font=FONT_NORMAL, fill=FILL_BAND_1)
        ws.row_dimensions[i].height = 30

    id_mappings = data.get("id_mappings", [])
    if id_mappings:
        row = len(rows) + 3
        set_cell(ws, row, 1, "需建立映射表的ID字段清单", font=Font(bold=True, size=11, color="FFB03A2E"), fill=FILL_DASH_TITLE)
        set_cell(ws, row, 2, "", fill=FILL_DASH_TITLE)
        row += 1
        set_cell(ws, row, 1, "字段", font=FONT_COL_HEADER, fill=FILL_COL_HEADER, align=ALIGN_CENTER)
        set_cell(ws, row, 2, "映射说明", font=FONT_COL_HEADER, fill=FILL_COL_HEADER, align=ALIGN_CENTER)
        row += 1
        for i, m in enumerate(id_mappings):
            band = FILL_BAND_1 if i % 2 == 0 else FILL_BAND_2
            set_cell(ws, row, 1, m.get("field", ""), font=FONT_FIELD_NAME, fill=band)
            set_cell(ws, row, 2, m.get("mapping_note", ""), font=FONT_NORMAL, fill=band)
            row += 1

    return ws


# ============================================================
# 6. 主流程
# ============================================================


def inject_diag_column(data):
    """对每个看板，若没有诊断结论列，自动补一列占位，保证P: 至少1列诊断结论。"""
    for db in data.get("dashboards", []):
        columns = db.get("columns", [])
        has_diag = any(("诊断" in c.get("header", "") or "健康" in c.get("header", "")) for c in columns)
        if not has_diag:
            columns.append(dict(DIAG_PLACEHOLDER_COLUMN))
            db["columns"] = columns
    return data


def build_workbook(data):
    data = inject_diag_column(data)
    results = mechanical_selfcheck(data)
    ok = sum(1 for r in results if r[2] == "OK")
    warn = sum(1 for r in results if r[2] == "WARN")
    bad = sum(1 for r in results if r[2] == "BAD")

    wb = Workbook()
    wb.remove(wb.active)

    build_tracking_sheet(wb, data.get("tracking_events", []))
    build_dashboard_sheet(wb, data.get("dashboards", []))
    build_selfcheck_sheet(wb, results)
    build_info_sheet(wb, data, (ok, warn, bad))

    wb._sheets.sort(key=lambda s: {"说明": 0, "打点方案": 1, "看板方案": 2, "自检结果": 3}.get(s.title, 9))
    wb.active = 0

    return wb, results, (ok, warn, bad)


def resolve_input_path(arg_input, script_dir):
    """支持三种方式提供输入JSON：命令行参数 / 同目录唯一JSON自动识别 / 交互式询问（方便双击运行）。"""
    if arg_input:
        return Path(arg_input).expanduser().resolve()

    skip_names = {"schema_template.json"}
    candidates = sorted(p for p in script_dir.glob("*.json") if p.name not in skip_names)

    if len(candidates) == 1:
        print("未指定输入文件，检测到脚本所在目录下只有一个JSON文件，自动使用：" + candidates[0].name)
        return candidates[0].resolve()

    if len(candidates) > 1:
        print("未指定输入文件，检测到脚本所在目录下有多个JSON文件，请选择其中一个：")
        for i, c in enumerate(candidates, start=1):
            print("  %d. %s" % (i, c.name))
        while True:
            choice = input("请输入序号后按回车：").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(candidates):
                return candidates[int(choice) - 1].resolve()
            print("输入无效，请重新输入序号。")

    print("未指定输入文件，且脚本所在目录下没有找到可用的JSON文件。")
    print("请把你设计好的JSON文件拖到本窗口里（或直接粘贴完整路径），然后按回车：")
    while True:
        raw = input("> ").strip().strip('"')
        if not raw:
            continue
        p = Path(raw).expanduser()
        if p.exists():
            return p.resolve()
        print("找不到该文件，请确认路径是否正确后重新输入（也可以直接拖拽文件到窗口）：")


def main():
    parser = argparse.ArgumentParser(description="将打点/看板设计JSON渲染为Excel文件")
    parser.add_argument("input", nargs="?", default=None,
                         help="输入的JSON数据文件路径；双击运行时不填也可以，脚本会自动查找或询问")
    parser.add_argument("--output-dir", type=str, default=None, help="输出目录，默认当前工作目录")
    parser.add_argument("--name", type=str, default=None, help="输出文件名（不含后缀），默认取 feature_name 字段")
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    input_path = resolve_input_path(args.input, script_dir)
    if not input_path or not input_path.exists():
        print("找不到输入文件：" + str(input_path))
        sys.exit(1)

    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else get_default_output_path()
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = sanitize_filename(args.name or data.get("feature_name") or input_path.stem)
    output_path = output_dir / (filename + ".xlsx")

    wb, results, (ok, warn, bad) = build_workbook(data)
    wb.save(str(output_path))

    print("已生成Excel文件：" + str(output_path))
    print("自检结果：通过 %d 项 / 关注 %d 项 / 不通过 %d 项" % (ok, warn, bad))
    if bad:
        print("\n【存在不通过项，建议修正JSON后重新生成】：")
        for cat, item, status, note in results:
            if status == "BAD":
                print("  - [%s] %s：%s" % (cat, item, note))
    if warn:
        print("\n【以下为需要人工关注项（非阻断）】：")
        for cat, item, status, note in results:
            if status == "WARN":
                print("  - [%s] %s：%s" % (cat, item, note))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("\n========== 运行出错 ==========")
        traceback.print_exc()
        sys.exit(1)
    finally:
        # 双击运行时，窗口默认会一闭而过，看不到任何输出/报错；这里统一暂停等待回车，
        # 无论是正常结束、参数错误(argparse的SystemExit)还是异常，都会先停下来。
        if platform.system() == "Windows" and len(sys.argv) == 1 and sys.stdin.isatty():
            try:
                input("\n按回车键关闭窗口...")
            except Exception:
                pass
