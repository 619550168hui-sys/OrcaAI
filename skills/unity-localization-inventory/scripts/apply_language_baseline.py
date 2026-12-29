"""Resolve confirmed Unity localization keys against the user's baseline workbook."""

import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


BASELINE = Path(r"C:\Users\yanghui02\Downloads\小闪\Y-语言表.xlsx")
SHEET = "LangStringCN"


def apply_baseline(inventory):
    entries = [entry for entry in inventory["fixedKeys"] if entry.get("commentedOut") is not True]
    if not entries:
        return

    keys = set()
    for entry in entries:
        key = entry["key"]
        if not isinstance(key, str) or not key.strip():
            raise ValueError("固定 KEY 必须是非空字符串")
        keys.add(key)

    matches = defaultdict(list)
    with closing(load_workbook(BASELINE, read_only=True, data_only=True, keep_links=False)) as book:
        sheet = book[SHEET]
        header = next(sheet.iter_rows(min_row=1, max_row=1, min_col=2, max_col=3, values_only=True))
        if header != ("id", "value"):
            raise ValueError(f"{SHEET} 的 B1、C1 应为 id、value")
        for row, (key, value) in enumerate(
            sheet.iter_rows(min_row=4, min_col=2, max_col=3, values_only=True), start=4
        ):
            if key in keys:
                matches[key].append((row, "" if value is None else str(value)))

    origin = f"{BASELINE} · {SHEET}"
    for entry in entries:
        key = entry["key"]
        rows = matches[key]
        values = {value for _, value in rows if value}
        evidence = [
            f"{origin} · B{row} (id) / C{row} (value)" + ("，value 为空" if not value else "")
            for row, value in rows
        ]
        if not rows:
            evidence.append(f"{origin} · B 列 (id) 未找到 KEY {key}")
        elif len(values) > 1:
            evidence.append(f"{origin} · KEY {key} 的非空 value 不一致，中文留空")
        entry["text"] = next(iter(values)) if len(values) == 1 else ""
        entry["languageEvidence"] = evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        with args.input.open(encoding="utf-8-sig") as source:
            inventory = json.load(source)
        apply_baseline(inventory)
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(inventory, target, ensure_ascii=False, indent=2)
            target.write("\n")
    except (OSError, KeyError, ValueError, BadZipFile, InvalidFileException) as error:
        parser.exit(1, f"基准语言表核对失败：{error}\n")


if __name__ == "__main__":
    main()
