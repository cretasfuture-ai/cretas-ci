"""Regression tests for the same PR workflows used by every desktop client."""
import json
from pathlib import Path
import runpy
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
VERIFY = runpy.run_path(str(ROOT / "scripts/ci/gate-partitions.py"))["verify"]
PLUGIN = runpy.run_path(str(ROOT / "backend/python/ci_gate_shard.py"))


def test_balanced_complete_deterministic():
    counts = {f"test_{n}.py": n + 1 for n in range(21)}
    weights = {"test_0.py": 100}
    owner = PLUGIN["assign"](counts, weights, 5)
    assert owner == PLUGIN["assign"](dict(reversed(list(counts.items()))), weights, 5)
    assert set(owner.values()) == set(range(1, 6))
    assert set(owner) == set(counts)
    assert list(owner.values()).count(owner["test_0.py"]) == 1


def test_pytest_selection_and_inventory(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "backend/python"))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    for i in range(6):
        (tmp_path / f"test_{i}.py").write_text(
            "import pytest\n@pytest.mark.parametrize('p',[1,2])\ndef test_case(p): pass\n"
            "def test_integration(): assert False\n", encoding="utf-8")
    for index in (1, 2):
        monkeypatch.setenv("GATE_SHARD", f"{index}/2")
        monkeypatch.setenv("GATE_REPORT", str(tmp_path / f"python-{index}.json"))
        subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "ci_gate_shard",
                        "-k", "not integration"], cwd=tmp_path, check=True)
    VERIFY("python", tmp_path, 2)
    path = tmp_path / "python-2.json"
    record = json.loads(path.read_text())
    assert sum(record["expected"].values()) == 12
    record["ran"].pop(next(iter(record["ran"])))
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        VERIFY("python", tmp_path, 2)


def test_web_missing_and_duplicate_modules(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "web-admin/src"
    src.mkdir(parents=True)
    names = ["src/first.spec.ts", "src/second.test.ts"]
    for i, name in enumerate(names, 1):
        (tmp_path / "web-admin" / name).touch()
        (tmp_path / f"web-{i}.json").write_text(json.dumps(dict(index=i, total=2, ran={name: 3})))
    VERIFY("web", tmp_path, 2)
    (src / "new.test.ts").touch()
    with pytest.raises(ValueError):
        VERIFY("web", tmp_path, 2)
    (tmp_path / "web-2.json").write_text(json.dumps(dict(index=2, total=2, ran={names[0]: 3})))
    with pytest.raises(ValueError, match="duplicate"):
        VERIFY("web", tmp_path, 2)


@pytest.mark.parametrize("flow,worker,summary,parts", [
    ("python-gate", "python-shard", "pytest", [1, 2, 3, 4, 5]),
    ("web-admin-gate", "web-check", "vitest", [1, 2, 3, 4, "build"]),
])
def test_required_checks(flow, worker, summary, parts):
    jobs = yaml.safe_load((ROOT / f".github/workflows/{flow}.yml").read_text(encoding="utf8"))["jobs"]
    assert jobs[worker]["strategy"]["matrix"]["part"] == parts
    assert jobs[worker]["strategy"]["fail-fast"] is False
    assert jobs[summary]["needs"] == ["changes", worker]
    assert "!cancelled()" in jobs[summary]["if"]
    steps = jobs[summary]["steps"]
    guard = steps[1 if summary == "vitest" else 0]
    assert guard["env"]["MATRIX_RESULT"] == "${{ needs." + worker + ".result }}"
    assert 'test "$MATRIX_RESULT" = success' in guard["run"]
    assert not guard.get("continue-on-error")
    assert "gate-partitions.py" in jobs[summary]["steps"][-1]["run"]
    assert not jobs[worker].get("continue-on-error")
