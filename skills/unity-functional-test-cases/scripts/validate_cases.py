#!/usr/bin/env python3
"""Validate authored Unity test-case data and an exported XLSX (read-only)."""
import argparse
import datetime as dt
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SHEETS = ["功能规则与预制体", "测试用例"]
CASE_HEADERS = ["用例编号", "一级模块", "子模块", "用例名称", "用例类型", "前置条件", "操作步骤", "预期结果", "测试结果", "备注"]
RULE_HEADERS = ["规则编号", "所属模块", "适用条件", "规则内容", "关键配置或数值", "相关预制体", "证据位置", "确认状态或推测置信度", "推测依据", "待确认问题", "未形成用例原因"]
ASSET_HEADERS = ["资源编号", "资源类型", "预制体或对象名称", "项目相对路径", "节点或生成位置", "用途", "关联方式", "相关规则编号", "确认状态", "证据位置"]
STATUSES = {"已确认", "推测·高", "推测·中", "推测·低", "待确认"}
KINDS = {"独立预制体", "内嵌模板/节点", "运行时对象", "候选资源"}
CASE_TYPES = {"正常流程", "条件分支", "边界", "异常反馈", "界面交互", "设计师验收"}
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def text_field(obj, key, label, optional=False):
    value = obj.get(key)
    need(isinstance(value, str), f"{label}.{key} 必须是字符串")
    need(optional or bool(value.strip()), f"{label}.{key} 不能为空")
    need(len(value) <= 32767, f"{label}.{key} 超过 Excel 单元格字符上限")
    need(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", value), f"{label}.{key} 包含非法控制字符")
    return value


def text_list(obj, key, label, nonempty=False):
    items = obj.get(key)
    need(isinstance(items, list) and (items or not nonempty), f"{label}.{key} 必须是{'非空' if nonempty else ''}数组")
    for i, item in enumerate(items):
        text_field({"value": item}, "value", f"{label}.{key}[{i}]")
    return items


def contained(root, value):
    return value == root or root in value.parents


def prefab_path(root, raw):
    need(isinstance(raw, str) and raw.strip(), "预制体路径不能为空")
    relative = Path(raw.replace("\\", "/"))
    need(not relative.is_absolute(), f"资源路径必须相对项目：{raw}")
    full = (root / relative).resolve()
    need(contained(root, full), f"资源路径越出项目：{raw}")
    need(full.is_file() and full.suffix.lower() == ".prefab", f"预制体不存在或类型错误：{raw}")
    return full


def evidence_list(root, obj, label, required=True):
    items = obj.get("evidence")
    need(isinstance(items, list) and (items or not required), f"{label}.evidence 缺少证据数组")
    rendered = []
    for i, item in enumerate(items):
        need(isinstance(item, dict), f"{label}.evidence[{i}] 必须是对象")
        path = text_field(item, "path", label)
        locator = text_field(item, "locator", label)
        full = Path(path)
        if not full.is_absolute():
            full = root / full
        need(full.is_file(), f"证据文件不存在：{full}")
        line = item.get("line")
        if line is not None:
            need(isinstance(line, int) and not isinstance(line, bool) and line > 0, f"证据行号非法：{path}")
            with full.open("rb") as stream:
                count = sum(1 for _ in stream)
            need(line <= count, f"证据行号越界：{path}:{line}，文件仅 {count} 行")
        rendered.append(f"{path}{':' + str(line) if line else ''} — {locator}")
    return "\n".join(rendered)


def index_rows(items, label, pattern):
    need(isinstance(items, list), f"{label} 必须是数组")
    result = {}
    for item in items:
        need(isinstance(item, dict), f"{label} 条目必须是对象")
        identifier = text_field(item, "id", label)
        need(re.fullmatch(pattern, identifier), f"{label} 编号格式错误：{identifier}")
        need(identifier not in result, f"{label} 编号重复：{identifier}")
        result[identifier] = item
    return result


def references(obj, key, label, targets, nonempty=False):
    values = text_list(obj, key, label, nonempty)
    need(len(values) == len(set(values)), f"{label}.{key} 引用重复")
    need(all(value in targets for value in values), f"{label}.{key} 有无效引用：{values}")
    return values


def prepare(data):
    need(isinstance(data, dict), "底稿必须是 JSON 对象")
    meta = data.get("meta")
    need(isinstance(meta, dict), "缺少 meta")
    for key in ("feature", "project_root", "date", "scope"):
        text_field(meta, key, "meta")
    need(re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta["date"]), "日期必须是 YYYY-MM-DD")
    dt.date.fromisoformat(meta["date"])
    root = Path(meta["project_root"])
    need(root.is_absolute(), "project_root 必须是绝对路径")
    root = root.resolve()
    need((root / "Assets").is_dir() and (root / "ProjectSettings").is_dir(), "project_root 不是可识别的 Unity 项目")
    entries = text_list(meta, "entry_prefabs", "meta", True)
    entry_paths = {prefab_path(root, entry) for entry in entries}
    text_list(meta, "limitations", "meta")
    rules = index_rows(data.get("rules"), "rules", r"R\d{3,}")
    assets = index_rows(data.get("assets"), "assets", r"P\d{3,}")
    cases = index_rows(data.get("cases"), "cases", r"TC\d{3,}")
    need(bool(rules), "至少需要一条规则")
    rule_evidence, asset_rows, coverage = {}, [], set()
    for identifier, rule in rules.items():
        for key in ("module", "condition", "behavior", "status"):
            text_field(rule, key, identifier)
        for key in ("config", "rationale", "questions", "no_case_reason"):
            text_field(rule, key, identifier, True)
        need(rule["status"] in STATUSES, f"{identifier} 状态不支持")
        if rule["status"].startswith("推测"):
            need(rule["rationale"].strip() and rule["questions"].strip(), f"{identifier} 推测必须有依据和待确认问题")
        if rule["status"] == "待确认":
            need(rule["questions"].strip(), f"{identifier} 缺少待确认判定点")
        references(rule, "asset_ids", identifier, assets)
        rule_evidence[identifier] = evidence_list(root, rule, identifier)
    file_records, node_records, confirmed_entries = set(), set(), set()
    for identifier, asset in assets.items():
        for key in ("kind", "name", "usage", "relation", "status"):
            text_field(asset, key, identifier)
        for key in ("path", "node"):
            text_field(asset, key, identifier, True)
        need(asset["kind"] in KINDS, f"{identifier} 资源类型不支持")
        need(asset["status"] in {"已确认", "待确认"}, f"{identifier} 资源状态不支持")
        refs = references(asset, "rule_ids", identifier, rules)
        for rule_id, rule in rules.items():
            need((identifier in rule["asset_ids"]) == (rule_id in refs), f"{identifier} 与 {rule_id} 关联不双向一致")
        kind = asset["kind"]
        full = prefab_path(root, asset["path"]) if asset["path"] else None
        if kind != "运行时对象":
            need(full is not None, f"{identifier} 缺少预制体或宿主路径")
        if kind in {"独立预制体", "候选资源"}:
            need(full not in file_records, f"预制体重复记录：{asset['path']}")
            file_records.add(full)
        if kind == "独立预制体":
            need(asset["status"] == "已确认", f"{identifier} 未确认独立资源应归为候选资源")
            confirmed_entries.add(full)
        if kind == "候选资源":
            need(asset["status"] == "待确认", f"{identifier} 候选资源不能标为已确认")
        if kind == "内嵌模板/节点":
            need(asset["node"].strip(), f"{identifier} 缺少宿主内节点路径")
            identity = (full, asset["node"])
            need(identity not in node_records, f"内嵌节点重复：{identity}")
            node_records.add(identity)
        proof = evidence_list(root, asset, identifier, asset["status"] == "已确认")
        asset_rows.append([identifier, kind, asset["name"], asset["path"], asset["node"], asset["usage"], asset["relation"], ", ".join(refs), asset["status"], proof])
    need(entry_paths <= confirmed_entries, "入口预制体必须列入已确认独立预制体")
    case_rows = []
    for identifier, case in cases.items():
        for key in ("module", "submodule", "title", "type", "preconditions"):
            text_field(case, key, identifier)
        need(case["type"] in CASE_TYPES, f"{identifier} 用例类型不支持")
        for key in ("result", "notes", "测试结果", "备注"):
            need(case.get(key) is None or case.get(key) == "", f"{identifier} {key} 必须真正留空")
        steps = text_list(case, "steps", identifier, True)
        expected = text_list(case, "expected", identifier, True)
        refs = references(case, "rule_ids", identifier, rules, True)
        coverage.update(refs)
        uncertainty = [f"【{rid}｜{rules[rid]['status']}｜待确认：{rules[rid]['questions']}】" for rid in refs if rules[rid]["status"] != "已确认"]
        title = f"[{', '.join(refs)}] {case['title']}"
        numbered = lambda lines: "\n".join(f"{i}、{line}" for i, line in enumerate(lines, 1))
        case_rows.append([identifier, case["module"], case["submodule"], title, case["type"], case["preconditions"], numbered(steps), "\n".join(uncertainty + [numbered(expected)]), None, None])
    rule_rows = []
    for identifier, rule in rules.items():
        need(identifier in coverage or rule["no_case_reason"].strip(), f"{identifier} 没有用例且未说明原因")
        need(identifier not in coverage or not rule["no_case_reason"].strip(), f"{identifier} 已有用例却同时声明未形成用例")
        resources = "\n".join(f"{aid} {assets[aid]['name']}" for aid in rule["asset_ids"])
        rule_rows.append([identifier, rule["module"], rule["condition"], rule["behavior"], rule["config"], resources, rule_evidence[identifier], rule["status"], rule["rationale"], rule["questions"], rule["no_case_reason"]])
    for section in (rule_rows, asset_rows, case_rows):
        for row in section:
            for value in row:
                if value is not None:
                    need(len(value) <= 32767, "组合后的文本超过 Excel 单元格字符上限，请拆分内容")
    stats = {"rules": len(rules), "cases": len(cases), "assets": len(assets), "resource_types": {kind: sum(asset["kind"] == kind for asset in assets.values()) for kind in sorted(KINDS)}, "rule_statuses": {status: sum(rule["status"] == status for rule in rules.values()) for status in sorted(STATUSES)}}
    return dict(meta=meta, rule_headers=RULE_HEADERS, rule_rows=rule_rows, asset_headers=ASSET_HEADERS, asset_rows=asset_rows, case_headers=CASE_HEADERS, case_rows=case_rows, stats=stats)


def read_sheet(archive, filename, shared):
    tree = ET.fromstring(archive.read(filename))
    cells = {}
    for cell in tree.findall(".//s:sheetData/s:row/s:c", NS):
        raw = cell.find("s:v", NS)
        value = raw.text if raw is not None and raw.text is not None else ""
        if cell.get("t") == "s":
            value = shared[int(value)]
        elif cell.get("t") == "inlineStr":
            value = "".join(t.text or "" for t in cell.findall(".//s:t", NS))
        cells[cell.get("r")] = (value, cell.find("s:f", NS) is not None)
    return tree, cells


def check_matrix(cells, start_row, matrix):
    for row_index, row in enumerate(matrix, start_row):
        for column, wanted in enumerate(row):
            address = f"{chr(65 + column)}{row_index}"
            actual, formula = cells.get(address, ("", False))
            need(not formula, f"不应含公式：{address}")
            # Artifact Tool may retain the escape apostrophe for leading '=' text.
            if isinstance(wanted, str) and wanted.startswith("=") and actual == "'" + wanted:
                actual = wanted
            need(actual == (wanted or ""), f"单元格内容不一致：{address}，应为 {str(wanted)[:50]!r}，实际 {actual[:50]!r}")


def verify_xlsx(prepared, xlsx):
    with zipfile.ZipFile(xlsx) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = workbook.findall("s:sheets/s:sheet", NS)
        need([sheet.get("name") for sheet in sheets] == SHEETS, "页签名称/顺序/数量错误")
        need(all(sheet.get("state", "visible") == "visible" for sheet in sheets), "不能隐藏工作表")
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {item.get("Id"): item.get("Target") for item in rels}
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            tree = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in tree.findall("s:si", NS)]
        loaded = []
        for sheet in sheets:
            target = targets[sheet.get(f"{{{NS['r']}}}id")]
            name = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            loaded.append(read_sheet(archive, name, shared))
        first_tree, first_cells = loaded[0]
        expected_tables = {}
        for header_key, rows_key, table_name in (("rule_headers", "rule_rows", "FunctionRules"), ("asset_headers", "asset_rows", "RelatedAssets")):
            matches = [int(re.search(r"\d+", address).group()) for address, (value, _) in first_cells.items() if address.startswith("A") and value == prepared[header_key][0]]
            need(len(matches) == 1, f"找不到唯一表头：{prepared[header_key][0]}")
            check_matrix(first_cells, matches[0], [prepared[header_key]] + prepared[rows_key])
            end_row = matches[0] + max(1, len(prepared[rows_key]))
            expected_tables[table_name] = f"A{matches[0]}:{chr(64 + len(prepared[header_key]))}{end_row}"
        case_tree, case_cells = loaded[1]
        check_matrix(case_cells, 1, [CASE_HEADERS] + prepared["case_rows"])
        need(not case_tree.findall("s:mergeCells/s:mergeCell", NS), "测试用例区域不允许合并单元格")
        for address, (value, formula) in case_cells.items():
            column, row = re.fullmatch(r"([A-Z]+)(\d+)", address).groups()
            need(not formula, f"用例页存在公式：{address}")
            if int(row) > 1 and column in {"I", "J"}:
                need(value == "", f"测试结果/备注未留空：{address}")
            if value:
                need(len(column) == 1 and column <= "J" and int(row) <= len(prepared["case_rows"]) + 1, f"测试页有额外内容：{address}")
        for tree, _ in loaded:
            pane = tree.find("s:sheetViews/s:sheetView/s:pane", NS)
            need(pane is not None and pane.get("state") in {"frozen", "frozenSplit"}, "缺少冻结窗格")
        tables = {}
        for name in archive.namelist():
            if re.fullmatch(r"xl/tables/table\d+\.xml", name):
                table = ET.fromstring(archive.read(name))
                need(table.find("s:autoFilter", NS) is not None, f"缺少表格筛选：{name}")
                tables[table.get("name")] = table.get("ref")
        need(tables.get("TestCases") == f"A1:J{max(2, len(prepared['case_rows']) + 1)}", "用例表筛选范围错误")
        for name, expected in expected_tables.items():
            need(tables.get(name) == expected, f"第一页筛选范围或行数错误：{name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--xlsx", type=Path)
    parser.add_argument("--prepare", action="store_true", help="Emit normalized matrices for the exporter")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        prepared = prepare(data)
        if args.xlsx:
            verify_xlsx(prepared, args.xlsx)
        print(json.dumps(prepared if args.prepare else {"valid": True, **prepared["stats"]}, ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile, ET.ParseError) as error:
        print(f"校验失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
