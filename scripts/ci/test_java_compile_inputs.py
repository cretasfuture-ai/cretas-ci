"""Exercise the producer's actual sparse checkout against a full test checkout."""
from pathlib import Path
import runpy
import shutil
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((ROOT / ".github/workflows/java-gate-pr.yml").read_text(encoding="utf8"))["jobs"]
BUNDLE = runpy.run_path(str(ROOT / "scripts/ci/java-class-bundle.py"))


def git(*args, stdin=None):
    return subprocess.check_output(["git", *args], text=True, input=stdin).strip()


def test_only_non_compiled_changes_can_reuse(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    git("config", "user.name", "CI")
    git("config", "user.email", "ci@example.invalid")
    git("config", "core.autocrlf", "false")
    omitted = ["backend/python/main.py", "backend/python/smartbi/api/chart.py", "web-admin/src/App.vue"]
    required = ["backend/java/cretas-api/pom.xml", "backend/java/cretas-api/src/test/java/Test.java",
                "backend/java/cretas-api/src/main/java/App.java", "backend/python/common/words.py",
                "backend/python/common/locales.json", "backend/python/config.json",
                "scripts/ci/java-class-bundle.py", ".github/workflows/java-gate-pr.yml"]
    assets = ["models/weights.onnx", "docs/guide.md", "frontend/src/app.ts", "platform/api.ts",
              "prototypes/view.html", "tests/fixture.json", "web_test_images/sample.png"]
    for path in omitted + required + assets:
        Path(path).parent.mkdir(exist_ok=True, parents=True)
        Path(path).write_text("old")
    git("add", ".")
    git("commit", "-qm", "base")
    tree = git("rev-parse", "HEAD^{tree}")
    checkout = JOBS["shared-bytecode"]["steps"][0]["with"]
    assert checkout["sparse-checkout-cone-mode"] is False
    git("sparse-checkout", "set", "--no-cone", "--stdin", stdin=checkout["sparse-checkout"])
    assert not any(Path(p).exists() for p in omitted + assets)
    assert [p for p in required if not Path(p).exists()] == []
    with monkeypatch.context() as child:
        child.chdir("backend/java/cretas-api")
        inputs = BUNDLE["compile_inputs"](producer=True)
    git("sparse-checkout", "disable")
    with pytest.raises(ValueError, match="sparse"):
        BUNDLE["compile_inputs"](producer=True)
    BUNDLE["verify_tree"](tree, inputs)
    for path in omitted:
        Path(path).write_text("changed")
    git("commit", "-qam", "non-Java only")
    BUNDLE["verify_tree"](tree, inputs)
    with pytest.raises(ValueError, match="metadata"):
        BUNDLE["verify_tree"](tree, "")
    for path in required + assets:
        Path(path).write_text("changed")
        git("commit", "-qam", "input change")
        with pytest.raises(ValueError, match="inputs changed"):
            BUNDLE["verify_tree"](tree, inputs)
        Path(path).write_text("old")
        git("commit", "-qam", "restore input")
    git("mv", required[0], "moved.xml")
    git("commit", "-qm", "rename")
    with pytest.raises(ValueError, match="inputs changed"):
        BUNDLE["verify_tree"](tree, inputs)


@pytest.mark.parametrize("name", ["fast-contracts-shard", "postgres-reversal-concurrency-shard"])
def test_worker_checks_before_restore(name):
    steps = JOBS[name]["steps"]
    assert "sparse-checkout" not in steps[0]["with"]
    verify, = [step for step in steps if step.get("if") == "steps.bytecode.outcome == 'success'"]
    script = verify["run"]
    assert 'verify-tree "$COMPILED_TREE" "$COMPILED_INPUTS" &&' in script
    assert '[[ "$COMPILED_JDK" == "$(javac -version)" ]] &&' in script
    assert script.index("verify-tree") < script.index('restore "') < script.index("CI_VERIFIED_CLASSES=1")
    assert 'restore "$RUNNER_TEMP/java-classes/classes.zip" "$BYTECODE_DIGEST"' in script


@pytest.mark.parametrize("shard,runner,restored,exit_code,publish", [
    (0, "github-hosted", False, 0, True),
    (0, "github-hosted", False, 7, False),
    (0, "github-hosted", True, 0, False),
    (1, "github-hosted", False, 0, False),
    (0, "self-hosted", False, 0, False),
])
def test_pg_local_compile_for_migration(tmp_path, shard, runner, restored, exit_code, publish):
    steps = JOBS["postgres-reversal-concurrency-shard"]["steps"]
    pg, migration = steps[-2:]
    assert migration["if"] == "${{ matrix.shard == 0 }}"
    assert "test-activity-events-migration.sh" in migration["run"]
    script = pg["run"].replace("${{ matrix.shard }}", str(shard)).replace("${{ runner.environment }}", runner)
    # Exercise the actual step with the DB/Maven subprocess stubbed, including set -e.
    setup = """
GITHUB_WORKSPACE=$PWD RUNNER_TEMP=$PWD GITHUB_ENV=$PWD/exports
CI_VERIFIED_CLASSES=$1
result=$2
python3() { echo ExampleTest; }
bash() {
    case "$1" in
        */resolve-maven.sh) echo mvn ;;
        */run-with-test-postgres.sh) echo "$@" > invocation; return "$result" ;;
        *) exit 99 ;;
    esac
}
"""
    # Resolve PATH explicitly on Windows so CreateProcess doesn't pick the WSL launcher.
    shell = shutil.which("bash")
    assert shell
    proc = subprocess.run([shell, "-c", setup + script, "pg", str(int(restored)), str(exit_code)], cwd=tmp_path)
    assert proc.returncode == exit_code
    expected = "process-resources resources:testResources surefire:test" if restored else "test"
    assert f"mvn -B {expected} -Dtest=ExampleTest" in (tmp_path / "invocation").read_text()
    output = tmp_path / "exports"
    assert (output.read_text().strip() if output.exists() else "") == ("CI_VERIFIED_CLASSES=1" if publish else "")
