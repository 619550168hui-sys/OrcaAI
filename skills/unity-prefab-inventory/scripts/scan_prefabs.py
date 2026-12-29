"""Read-only Unity prefab evidence scan. JSON is a working file, not a final report."""
import argparse
import json
import re
import subprocess
from collections import deque
from pathlib import Path


GUID = re.compile(r"guid:\s*([a-fA-F0-9]{32})")
BLOCK = re.compile(r"^--- !u!(\d+) &(-?\d+)[^\n]*\n(.*?)(?=^--- !u!|\Z)", re.M | re.S)


def scan(project, targets):
    root = Path(project).resolve()
    assets = root / "Assets"
    if not assets.is_dir() or not (root / "ProjectSettings").is_dir():
        raise ValueError(f"Not a Unity project: {root}")
    issues = []

    def read(p):
        try:
            return p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            issues.append({"path": str(p), "error": str(exc)})
            return ""

    def absolute(p):
        return str(p.resolve())

    try:
        listing = subprocess.run(['rg', '--files', '-g', '*.prefab', '-g', '*.cs', 'Assets'],
                                 cwd=root, capture_output=True, text=True, encoding='utf-8', check=True)
        files = [root / p for p in listing.stdout.splitlines()]
    except (FileNotFoundError, subprocess.CalledProcessError):
        files = list(assets.rglob('*.prefab')) + list(assets.rglob('*.cs'))
    prefabs = sorted(p for p in files if p.suffix == '.prefab')
    asset_guids = {}
    for p in prefabs:
        meta = Path(str(p) + ".meta")
        m = GUID.search(read(meta))
        if m:
            guid = m.group(1).lower()
            if guid in asset_guids:
                issues.append({"guid": guid, "error": "Duplicate prefab GUID", "paths": [str(asset_guids[guid]), str(p)]})
            else:
                asset_guids[guid] = p
    seeds = []
    for target in targets:
        normalized = target.replace("\\", "/")
        given = Path(normalized)
        matches = [p for p in prefabs if (
            (p.resolve() == given.resolve()) if given.is_absolute()
            else ((p.relative_to(root).as_posix().casefold() == normalized.casefold()) if "/" in normalized
                  else p.stem.casefold() == Path(normalized).stem.casefold())
        )]
        if len(matches) != 1:
            raise ValueError(json.dumps({"target": target, "match_count": len(matches), "candidates": [str(p) for p in matches]}, ensure_ascii=False))
        if matches[0] not in seeds:
            seeds.append(matches[0])

    graph = {}
    all_edges = []
    for p in prefabs:
        edges = []
        try:
            with p.open(encoding='utf-8-sig') as stream:
                for lineno, line in enumerate(stream, 1):
                    if lineno == 1 and not line.startswith('%YAML'):
                        issues.append({"path": str(p), "error": "Not a text YAML prefab; references unavailable"})
                        break
                    if 'guid:' not in line:
                        continue
                    for m in GUID.finditer(line):
                        dest = asset_guids.get(m.group(1).lower())
                        if dest is not None and dest != p:
                            edge = {"source": str(p), "target": str(dest), "line": lineno,
                                    "kind": "nested_prefab" if "m_SourcePrefab:" in line else "prefab_reference"}
                            edges.append((dest, edge))
                            all_edges.append(edge)
        except (OSError, UnicodeError) as exc:
            issues.append({"path": str(p), "error": str(exc)})
        graph[p] = edges

    found, queue = set(seeds), deque(seeds)
    closure_edges = []
    while queue:
        source = queue.popleft()
        for dest, edge in graph[source]:
            closure_edges.append(edge)
            if dest not in found:
                found.add(dest)
                queue.append(dest)

    # Read scripts only after building static closure. Bodies are not copied into JSON.
    cs_files = sorted(p for p in files if p.suffix == '.cs')
    cs_by_guid = {}
    cs_by_name = {}
    for p in cs_files:
        cs_by_name.setdefault(p.stem, []).append(p)
        meta = Path(str(p) + ".meta")
        if meta.exists():
            m = GUID.search(read(meta))
            if m:
                cs_by_guid[m.group(1).lower()] = p

    classes, embedded, script_paths = [], [], set()
    for p in sorted(found):
        txt = read(p)
        blocks = list(BLOCK.finditer(txt))
        go_names = {}
        for b in blocks:
            if b.group(1) == "1":
                nm = re.search(r"^  m_Name:\s*(.*)$", b.group(3), re.M)
                if nm:
                    go_names[b.group(2)] = nm.group(1).strip()
        for b in blocks:
            body = b.group(3)
            go = re.search(r"m_GameObject: \{fileID: (-?\d+)\}", body)
            node = go_names.get(go.group(1), "") if go else ""
            cls = re.search(r"^  className:\s*(\S+)", body, re.M)
            if cls:
                name = cls.group(1)
                paths = cs_by_name.get(name, []) + cs_by_name.get(name + "_AutoGen", [])
                script_paths.update(paths)
                entry = {"prefab": absolute(p), "class": name, "node": node,
                         "line": txt.count("\n", 0, b.start(3) + cls.start()) + 1,
                         "scripts": [absolute(x) for x in paths]}
                classes.append(entry)
                if node and node.startswith("_go"):
                    embedded.append(entry)
            sm = re.search(r"m_Script:.*guid:\s*([a-fA-F0-9]{32})", body)
            if sm and sm.group(1).lower() in cs_by_guid:
                script_paths.add(cs_by_guid[sm.group(1).lower()])

    hints = []
    hint_re = re.compile(r"ShowPanel|LoadPrefab|Instantiate|GetOneCached|addItem|Resources\.Load|Addressables\.")
    for p in sorted(script_paths):
        for line, code in enumerate(read(p).splitlines(), 1):
            if hint_re.search(code):
                hints.append({"path": absolute(p), "line": line, "text": code.strip(),
                              "requires_review": True})
    found_paths = {absolute(p) for p in found}
    return {
        "project": str(root), "seeds": [absolute(p) for p in seeds],
        "prefab_count_scanned": len(prefabs),
        "static_closure": [absolute(p) for p in sorted(found)],
        "static_edges": closure_edges,
        "incoming_edges": [e for e in all_edges if e["target"] in found_paths and e["source"] not in found_paths],
        "bound_classes": classes, "embedded_candidates": embedded,
        "script_paths": [absolute(p) for p in sorted(script_paths)], "code_hints": hints,
        "issues": issues,
        "limits": ["Dynamic loads, comments, conditional branches and functional relevance require code review.",
                   "Incoming references are not recursively traversed. Embedded candidates require clone-site confirmation.",
                   "Only Assets is scanned; package-owned or externally supplied prefabs require a separate check."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--target", action="append", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = scan(args.project, args.target)
    output = Path(args.out).resolve()
    project = Path(args.project).resolve()
    if output.is_relative_to(project):
        raise ValueError("Write working JSON outside the Unity project, under D:/codexProject/.../_work")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output), "scanned": result["prefab_count_scanned"],
                      "closure": len(result["static_closure"]), "hints": len(result["code_hints"]),
                      "issues": len(result["issues"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
