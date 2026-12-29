"""Extract the submitted Excel case sheet into a disabled RE QA baseline."""
import argparse
import hashlib
import io
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.dont_write_bytecode = True
helpers = Path(__file__).resolve().parents[1] / "assets" / "skills"
sys.path.insert(0, str(helpers / "unity-functional-test-cases" / "scripts"))
from validate_cases import CASE_HEADERS, NS, read_sheet

CASE_SHEET = "测试用例"


def read_cases(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = [
            sheet for sheet in workbook.findall("s:sheets/s:sheet", NS)
            if sheet.get("name") == CASE_SHEET
        ]
        if len(sheets) != 1 or sheets[0].get("state", "visible") != "visible":
            raise ValueError("需要唯一且可见的「测试用例」页签。")
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        relation_id = sheets[0].get(f"{{{NS['r']}}}id")
        target = next(
            entry.attrib["Target"] for entry in relationships if entry.get("Id") == relation_id
        )
        sheet_path = (
            target.lstrip("/") if target.startswith("/")
            else posixpath.normpath(posixpath.join("xl", target))
        )
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [
                "".join(t.text or "" for t in item.findall(".//s:t", NS))
                for item in strings.findall("s:si", NS)
            ]
        tree, cells = read_sheet(archive, sheet_path, shared)

    if tree.findall("s:mergeCells/s:mergeCell", NS):
        raise ValueError("用例页含合并单元格，需先核对原表。")
    rows = {}
    for address, (value, formula) in cells.items():
        if formula:
            raise ValueError(f"{address} 含公式，请提供固定文本的用例基线。")
        if not value:
            continue
        column, row = re.fullmatch(r"([A-Z]+)([1-9]\d*)", address).groups()
        if len(column) != 1 or column > "J":
            raise ValueError(f"用例区域外有内容：{address}")
        rows.setdefault(int(row), [""] * 10)[ord(column) - ord("A")] = value

    if rows.pop(1, None) != list(CASE_HEADERS):
        raise ValueError("「测试用例」表头与十列约定不一致。")
    if not rows:
        raise ValueError("未找到用例。")
    cases = []
    seen = set()
    for row, values in sorted(rows.items()):
        identifier, module, category, title, kind, preconditions, steps, expected, _, _ = values
        if not re.fullmatch(r"TC[0-9]{3,}", identifier) or identifier in seen:
            raise ValueError(f"第 {row} 行用例编号无效或重复：{identifier!r}")
        if any(not value.strip() for value in values[1:8]):
            raise ValueError(f"第 {row} 行（{identifier}）缺少必填文本。")
        seen.add(identifier)
        cases.append(dict(
            id=identifier, row=row, module=module, category=category, title=title, kind=kind,
            preconditions=preconditions, steps=steps, expected=expected,
            disabledReason="尚未逐项核对本轮步骤映射与执行条件。",
        ))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--version", default="")
    args = parser.parse_args()
    try:
        if args.workbook.suffix.lower() != ".xlsx":
            raise ValueError("请输入 .xlsx 文件。")
        data = args.workbook.read_bytes()
        cases = read_cases(data)
        baseline = dict(
            source=args.workbook.name, version=args.version, sheet=CASE_SHEET,
            sha256=hashlib.sha256(data).hexdigest(), cases=cases,
        )
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(baseline, output, ensure_ascii=False, indent=2)
            output.write("\n")
        print(json.dumps(dict(source=baseline["source"], sha256=baseline["sha256"], count=len(cases)),
                         ensure_ascii=False))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError,
            StopIteration, ET.ParseError, zipfile.BadZipFile) as error:
        parser.exit(1, f"无法建立用例基线：{error}\n")


if __name__ == "__main__":
    main()
