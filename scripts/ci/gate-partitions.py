"""Check the complete file inventory of GitHub Actions test matrices."""
import argparse
import json
from pathlib import Path


def web_report(source, dest, index, total):
    report = json.loads(source.read_text("utf-8"))
    root = Path.cwd().resolve()
    ran = {}
    for result in report["testResults"]:
        name = Path(result["name"]).resolve().relative_to(root).as_posix()
        if name in ran:
            raise ValueError(f"duplicate Vitest module {name}")
        ran[name] = len(result["assertionResults"])
    if not report["success"] or not sum(ran.values()) or sum(ran.values()) != report["numTotalTests"]:
        raise ValueError("incomplete Vitest result")
    dest.write_text(json.dumps(dict(index=index, total=total, ran=ran)), encoding="utf-8")


def verify(kind, directory, total):
    expected = None
    if kind == "web":
        expected = {p.as_posix() for pattern in ("*.test.ts", "*.spec.ts")
                    for p in Path("web-admin/src").rglob(pattern)}
    ran = {}
    for index in range(1, total + 1):
        record = json.loads((directory / f"{kind}-{index}.json").read_text("utf-8"))
        if record["index"] != index or record["total"] != total or not record["ran"]:
            raise ValueError(f"invalid {kind} partition {index}")
        if kind == "python":
            if expected is None:
                expected = record["expected"]
            if record["expected"] != expected:
                raise ValueError(f"pytest collection differs on shard {index}")
        duplicate = ran.keys() & record["ran"].keys()
        if duplicate:
            raise ValueError(f"duplicate files: {sorted(duplicate)[:10]}")
        ran.update(record["ran"])
    actual = ran if kind == "python" else {"web-admin/" + name for name in ran}
    if not expected or actual != expected:
        raise ValueError(f"incomplete {kind} partition: {sorted(set(expected or []) ^ set(actual))[:10]}")
    print(f"GATE_COVERAGE {kind} shards={total} files={len(ran)} tests={sum(ran.values())} duplicates=0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("python", "web", "web-report"))
    parser.add_argument("total", type=int)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--index", type=int)
    args = parser.parse_args()
    if args.kind == "web-report":
        web_report(args.directory / "vitest.json", args.directory / f"web-{args.index}.json", args.index, args.total)
    else:
        verify(args.kind, args.directory, args.total)
