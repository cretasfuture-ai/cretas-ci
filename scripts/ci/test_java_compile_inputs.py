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


def test_lombok_scope_and_fallback(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    pom = (ROOT / "backend/java/cretas-api/pom.xml").read_text(encoding="utf8")
    Path("pom.xml").write_text(pom, encoding="utf8")
    source = Path("src/test/java/com/cretas/aims")
    for name in ("test/util/Fixture.java", "service/rules/impl/Order.java", "gate/Fast.java"):
        path = source / name
        path.parent.mkdir(parents=True)
        path.write_text("class Example {}" if "gate/" in name else "import lombok.Data;")
    git("add", ".")
    assert BUNDLE["split_test_compile"]()
    other = source / "gate/Fast.java"
    other.write_text("import lombok.extern.slf4j.Slf4j;")
    assert not BUNDLE["split_test_compile"]()
    other.write_text("class Example {}")
    Path("pom.xml").write_text(pom.replace("org.projectlombok", "other"), encoding="utf8")
    assert not BUNDLE["split_test_compile"]()
    Path("pom.xml").write_text(pom, encoding="utf8")
    Path("target").mkdir()
    assert not BUNDLE["split_test_compile"]()


def test_split_must_compile_every_source_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sources = Path("src/test/java")
    sources.mkdir(parents=True)
    files = [sources / name for name in ["A.java", "B.java", "C.java"]]
    for source in files:
        source.touch()
    status = Path("target/maven-status/maven-compiler-plugin/testCompile")
    first = status / "ci-lombok-tests/inputFiles.lst"
    second = status / "default-testCompile/inputFiles.lst"
    first.parent.mkdir(parents=True)
    second.parent.mkdir()
    first.write_text(str(files[0].resolve()), encoding="utf8")
    for group in (files[1:], files[1:2], files, []):
        second.write_text("\n".join(str(p.resolve()) for p in group), encoding="utf8")
        if group == files[1:]:
            BUNDLE["verify_test_inputs"]()
        else:
            with pytest.raises(ValueError):
                BUNDLE["verify_test_inputs"]()


@pytest.mark.parametrize("fault", [None, "missing", "overlap", "collision", "unlisted"])
def test_parallel_compile_is_a_complete_partition(tmp_path, monkeypatch, fault):
    monkeypatch.chdir(tmp_path)
    src = Path("src/test/java")
    seed = src / "com/cretas/aims/test/Fixture.java"
    seed.parent.mkdir(parents=True)
    seed.touch()
    status = Path("target/maven-status/maven-compiler-plugin/testCompile/ci-lombok-tests")
    status.mkdir(parents=True)
    (status / "inputFiles.lst").write_text(str(seed.resolve()), encoding="utf8")
    for i in range(8):
        (src / f"Case{i}.java").write_text(" " * i)
    BUNDLE["prepare_parts"]()
    parts = Path("target/parts")
    for i in range(3):
        names = (parts / f"{i}.lst").read_text().splitlines()
        assert names and "Fixture.java" not in "".join(names)
        for name in names:
            (parts / str(i) / Path(name).with_suffix(".class")).touch()
    (parts / "0/Case7$Inner.class").touch()
    if fault == "missing":
        (parts / "0/Case7.class").unlink()
    elif fault == "overlap":
        (parts / "1.lst").write_text("Case7.java\n")
    elif fault == "collision":
        (parts / "2/Case7$Inner.class").touch()
    elif fault == "unlisted":
        (src / "Extra.java").touch()
    if fault:
        with pytest.raises(ValueError):
            BUNDLE["merge_parts"]()
        assert not Path("target/test-classes").exists()
    else:
        BUNDLE["merge_parts"]()
        assert len(list(Path("target/test-classes").glob("*.class"))) == 9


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
    jpa = yaml.safe_load((ROOT / ".github/workflows/jpa-gate-main.yml").read_text(encoding="utf8"))["jobs"]
    compiler = jpa["shared-bytecode"]["steps"][0]["with"]
    assert compiler["sparse-checkout-cone-mode"] is False
    assert compiler["sparse-checkout"] == checkout["sparse-checkout"]
    assert "sparse-checkout" not in jpa["jpa-shard"]["steps"][0]["with"]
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


@pytest.mark.parametrize("case", ["valid", "missing", "corrupt", "wrong-major", "missing-vector"])
def test_pg_runtime_only_publishes_verified_files(tmp_path, case):
    steps = JOBS["postgres-reversal-concurrency-shard"]["steps"]
    fetch, verify = steps[-4:-2]
    assert "runner.environment == 'github-hosted'" in fetch["if"]
    assert "github.run_attempt == '1'" in fetch["if"]
    assert "needs.pg-runtime.outputs.artifact" in fetch["with"]["artifact-ids"]
    assert fetch["continue-on-error"] and verify["continue-on-error"]
    assert verify["if"] == "steps.pgfiles.outcome == 'success'"
    assert "needs.pg-runtime.outputs.checksum" in verify["env"]["PG_DIGEST"]
    # Stub extraction only. The actual workflow validates the digest and tools.
    setup = """
set -eu
RUNNER_TEMP=$PWD GITHUB_ENV=$PWD/exports GITHUB_RUN_ID=42
mkdir pg-download
file=pg-download/pg13.tar.zst
echo data > "$file"
PG_DIGEST=$(sha256sum "$file" | cut -d' ' -f1)
case "$1" in
    corrupt) echo changed >> "$file" ;;
    missing) PG_DIGEST= ;;
esac
scenario=$1
tar() {
    echo extracted > marker
    tools=$prefix/lib/postgresql/13/bin
    mkdir -p "$tools" "$prefix/share/postgresql/13/extension" "$prefix/lib/postgresql/13/lib"
    touch "$prefix/share/postgresql/13/extension/vector.control"
    if [[ $scenario != missing-vector ]]; then touch "$prefix/lib/postgresql/13/lib/vector.so"; fi
    version=13.23
    if [[ $scenario == wrong-major ]]; then version=17.0; fi
    for cmd in postgres initdb psql pg_ctl createdb; do
        printf '#!/bin/bash\\necho "postgres (PostgreSQL) %s"\\n' "$version" > "$tools/$cmd"
        chmod +x "$tools/$cmd"
    done
}
"""
    shell = shutil.which("bash")
    assert shell
    proc = subprocess.run([shell, "-c", setup + verify["run"], "runtime", case], cwd=tmp_path)
    assert (proc.returncode == 0) == (case == "valid")
    assert (tmp_path / "marker").exists() == (case not in {"corrupt", "missing"})
    assert (tmp_path / "exports").exists() == (case == "valid")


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
    script = script.replace("${{ strategy.job-total }}", "22")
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
