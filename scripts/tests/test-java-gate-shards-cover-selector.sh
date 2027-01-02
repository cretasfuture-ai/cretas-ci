#!/usr/bin/env bash
# GUARDS=.github/workflows/jpa-gate-main.yml,scripts/ci/compile-java-classes.sh,scripts/ci/java-gate-shard-weights.txt,.github/workflows/java-gate-pr.yml,scripts/ci/shard-tests.py,scripts/ci/java_gate_capacity.py,scripts/ci/java-gate-fast-patterns.txt,scripts/ci/java-gate-pg-tests.txt,scripts/ci/java-gate-pg-tests-floor.txt,backend/java/cretas-api/src/test/java/**
# 分片覆盖闸 (2026-11-10): fast-contracts / postgres-reversal-concurrency 拆成 4 片并行后,
# 所有分片的并集必须 == 原选择器匹配到的集合, 分片之间不重叠。丢类或丢片必须变红。
#
# 判据 (独立于 shard-tests.py 的匹配实现: 这里自己用 fnmatch 走一遍测试源码树):
#   1. workflow 里每个 *-shard job 的 matrix.shard 恰好是 0..N-1, 且与 --shards N 的 N 一致 (漏一片 => 红)
#   2. 对每片真的跑 shard-tests.py, 并集 == 独立算出的全集, 两两不相交, 每片非空
#   3. 阴性对照: 拿掉一个类 / 拿掉一片, 本闸的比较函数必须判红 (证明它能红)
set -euo pipefail
ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
exec python3 -I - "$ROOT_DIR" <<'PY'
import fnmatch, os, re, runpy, subprocess, sys

root = sys.argv[1]
wf = open(os.path.join(root, ".github/workflows/java-gate-pr.yml"), encoding="utf-8").read()
test_root = os.path.join(root, "backend/java/cretas-api/src/test/java")
JOBS = {
    "fast-contracts-shard": "scripts/ci/java-gate-fast-patterns.txt",
    "postgres-reversal-concurrency-shard": "scripts/ci/java-gate-pg-tests.txt",
}


def job_block(name):
    m = re.search(r"^  %s:\s*$" % re.escape(name), wf, re.M)
    if not m:
        sys.exit("FAIL: workflow 里没有 job %s" % name)
    rest = wf[m.end():]
    n = re.search(r"^  [A-Za-z0-9_-]+:\s*$", rest, re.M)
    return rest[: n.start()] if n else rest


classes = set()
for _, _, files in os.walk(test_root):
    classes |= {f[:-5] for f in files if f.endswith(".java")}
if len(classes) < 500:
    sys.exit("FAIL: 只扫到 %d 个测试类, 仪器坏了" % len(classes))


def independent_full(listfile):
    pats = [l.strip() for l in open(os.path.join(root, listfile), encoding="utf-8")
            if l.strip() and not l.lstrip().startswith("#")]
    full = set()
    for p in pats:
        hit = {c for c in classes if fnmatch.fnmatchcase(c, p)}
        if not hit:
            sys.exit("FAIL: 清单模式 %s 没有匹配任何测试类" % p)
        full |= hit
    return full


def verdict(full, shards):
    """红的原因列表; 空 = 全覆盖且不重叠。"""
    bad, seen = [], set()
    union = set()
    for i, s in enumerate(shards):
        if not s:
            bad.append("分片 %d 为空" % i)
        dup = union & s
        if dup:
            bad.append("分片 %d 与前面重叠: %s" % (i, sorted(dup)[:3]))
        union |= s
    if union != full:
        bad.append("并集 != 全集: 漏 %s 多 %s" % (sorted(full - union)[:5], sorted(union - full)[:5]))
    return bad


problems = []
plan = runpy.run_path(os.path.join(root, "scripts/ci/java_gate_capacity.py"))["matrices"]
selector = runpy.run_path(os.path.join(root, "scripts/ci/shard-tests.py"))
for job, listfile in JOBS.items():
    blk = job_block(job)
    suite, total = ("fast", 28) if job == "fast-contracts-shard" else ("pg", 22)
    axis = "shard: ${{ fromJSON(needs.shared-bytecode.outputs." + suite + " || '" + str(list(range(total))) + "') }}"
    if axis not in [line.strip() for line in blk.splitlines()]:
        sys.exit("FAIL: %s matrix source or fallback changed" % job)
    if '--shard "${{ matrix.shard }}" --shards ${{ strategy.job-total }} ' not in blk:
        sys.exit("FAIL: %s selector must use actual matrix size" % job)
    if listfile not in blk:
        problems.append("%s: 没引用 %s" % (job, listfile))
    full = independent_full(listfile)
    # Check every live size against the independent selector, then exercise
    # the complete fallback through the real CLI and its negative controls.
    weights = selector["read_weights"](selector["WEIGHTS_FILE"], suite)
    sizes = set()
    for busy in range(61):
        axis = plan(busy)[suite]
        size = len(axis)
        if not size or axis != list(range(size)):
            sys.exit("FAIL: %s invalid shard indices %s" % (job, axis))
        if size in sizes:
            continue
        sizes.add(size)
        owners = selector["assign_balanced"](full, size, weights, suite)
        if suite == "fast":
            for group in selector["FAST_CONTEXT_GROUPS"]:
                if len({owners[name] for name in group if name in owners}) > 1:
                    problems.append("%s/%d: split Spring context %s" % (job, size, group))
        dynamic = [{name for name, owner in owners.items() if owner == i} for i in axis]
        problems.extend("%s/%d: %s" % (job, size, b) for b in verdict(full, dynamic))
    print("READING: %s live sizes=%s fallback=%d" % (job, sorted(sizes), total))
    shards = []
    for i in range(total):
        out = subprocess.run([sys.executable, os.path.join(root, "scripts/ci/shard-tests.py"),
                              "--list", os.path.join(root, listfile), "--shard", str(i),
                              "--shards", str(total), "--test-root", test_root],
                             capture_output=True, text=True)
        if out.returncode != 0:
            problems.append("%s shard %d: %s" % (job, i, out.stderr.strip()))
            shards.append(set())
        else:
            shards.append(set(out.stdout.strip().split(",")))
    print("READING: %s full=%d per_shard=%s" % (job, len(full), [len(s) for s in shards]))
    bad = verdict(full, shards)
    problems += ["%s: %s" % (job, b) for b in bad]
    # 阴性对照: 必须能红
    victim = sorted(shards[0])[0]
    dropped_class = [shards[0] - {victim}] + shards[1:]
    if not verdict(full, dropped_class):
        problems.append("%s: 阴性对照失效: 漏掉类 %s 没被判红" % (job, victim))
    if not verdict(full, shards[:-1]):
        problems.append("%s: 阴性对照失效: 漏掉最后一片没被判红" % job)
    print("  ok - %s 阴性对照: 漏一个类 / 漏一片都会被判红" % job)

# M1: PG 清单只增不减 —— 全集是从清单自己算的, 挡不住清单被删减, 所以另钉一份下限。
def lines(path):
    return [l.strip() for l in open(os.path.join(root, path), encoding="utf-8")
            if l.strip() and not l.lstrip().startswith("#")]
floor, cur = lines("scripts/ci/java-gate-pg-tests-floor.txt"), set(lines("scripts/ci/java-gate-pg-tests.txt"))
lost = [c for c in floor if c not in cur]
print("READING: pg floor=%d current=%d lost=%s" % (len(floor), len(cur), lost))
if len(floor) < 100:
    problems.append("PG 下限清单只有 %d 行, 仪器坏了" % len(floor))
if lost:
    problems.append("PG 清单丢了这些类(同一 PR 里也要改 floor 并写理由): %s" % lost)

# M5: 汇总 job 必须 always() + 非 success 就 exit 1; 否则分片红了汇总被跳过, 跳过的必需检查按通过算。
# 2026-11-12 (合并队列准备): 汇总 job 的 needs 变成列表 [changes, <shard>] ⇒ 用 YAML 解析 needs,
#   ⛔ 不再用 "needs: <shard>" 子串 (列表写法下恒假, 字符串写法下又可能被注释喂饱)。
import yaml
jobs_yaml = (yaml.safe_load(wf) or {}).get("jobs") or {}


def needs_of(job_cfg):
    n = (job_cfg or {}).get("needs")
    if n is None:
        return []
    return [n] if isinstance(n, str) else list(n)


# Exercise the standalone JPA workflow's actual matrix and selector, including
# duplicate simple names in distinct packages and a class without a matching file stem.
from pathlib import Path
import tempfile
jpa = yaml.safe_load((Path(root) / ".github/workflows/jpa-gate-main.yml").read_text(encoding="utf8"))["jobs"]
worker = jpa["jpa-shard"]
axis = worker["strategy"]["matrix"]["shard"]
if axis != list(range(len(axis))) or len(axis) < 2 or worker["strategy"]["fail-fast"] is not False:
    sys.exit("FAIL: incomplete JPA matrix")
if needs_of(worker) != ["shared-bytecode"] or set(needs_of(jpa["jpa-gate"])) != {"shared-bytecode", "jpa-shard"}:
    sys.exit("FAIL: JPA jobs disconnected")
if '--jpa --shard "${{ matrix.shard }}" --shards ${{ strategy.job-total }}' not in str(worker["steps"]):
    sys.exit("FAIL: JPA selector does not use the matrix")
with tempfile.TemporaryDirectory() as tmp:
    module = Path(tmp)
    command = [sys.executable, os.path.join(root, "scripts/ci/shard-tests.py"), "--jpa"]
    compiled = module / "target/test-classes"
    expected = set()
    for src in Path(test_root).rglob("*RepositoryQueryValidationTest.java"):
        rel = src.relative_to(test_root)
        expected.add(".".join(rel.with_suffix("").parts))
        output = compiled / rel.with_suffix(".class")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.touch()
    for pkg in ("one", "two"):
        (compiled / pkg).mkdir()
        (compiled / pkg / "ExtraRepositoryQueryValidationTest.class").touch()
        expected.add(pkg + ".ExtraRepositoryQueryValidationTest")
    (compiled / "OtherTest.class").touch()
    (compiled / "OtherRepositoryQueryValidationTest$Nested.class").touch()
    groups = []
    for i in axis:
        part = subprocess.check_output(command + ["--shard", str(i), "--shards", str(len(axis))],
                                       cwd=tmp, text=True).strip().split(",")
        groups.append(set(part))
    problems.extend(verdict(expected, groups))
    if not verdict(expected, groups[:-1]) or not verdict(expected, groups + groups[:1]):
        sys.exit("FAIL: missing or duplicate JPA shards were accepted")
    missing = module / "src/test/java/MissingRepositoryQueryValidationTest.java"
    missing.parent.mkdir(parents=True)
    missing.touch()
    bad = subprocess.run(command, cwd=tmp, capture_output=True, text=True)
    if bad.returncode == 0 or "MissingRepositoryQueryValidationTest" not in bad.stderr:
        sys.exit("FAIL: missing compiled JPA test was accepted")
    print("READING: JPA shards=%d union=%d including two duplicate-stem fixtures" % (len(axis), len(expected)))

# 2026-11-19: 判定抽到 scripts/ci/java-gate-shard-summary.sh (被同 PR 更新的 run 取代时放行, 场景测试
#   test-java-gate-shard-summary.sh)。汇总 job 要么内联 success 白名单, 要么把 needs.<shard>.result 交给该脚本,
#   且脚本自己带 success 白名单 + exit 1。
summary_src = open(os.path.join(root, "scripts/ci/java-gate-shard-summary.sh"), encoding="utf-8").read()


def agg_ok(blk, agg=None, shard=None):
    if not re.search(r"^    if:.*always\(\)", blk, re.M):
        return False
    if "exit 1" in blk and '= "success"' in blk:
        return True
    return bool(agg and shard
                and ("RESULT: ${{ needs.%s.result }}" % shard) in blk
                and ('run: bash scripts/ci/java-gate-shard-summary.sh %s "$RESULT"' % agg) in blk
                and "exit 1" in summary_src and '= "success" ] && exit 0' in summary_src)


for agg, shard in (("fast-contracts", "fast-contracts-shard"), ("postgres-reversal-concurrency", "postgres-reversal-concurrency-shard")):
    blk = job_block(agg)
    if agg not in jobs_yaml:
        sys.exit("FAIL: YAML 解析出的 jobs 里没有 %s —— 仪器和 workflow 对不上了" % agg)
    needs = needs_of(jobs_yaml[agg])
    print("READING: %s needs=%s" % (agg, needs))
    if shard not in needs or not agg_ok(blk, agg, shard):
        problems.append("%s 汇总 job 必须 needs %s、if 含 always()、非 success 就 exit 1" % (agg, shard))
    if agg_ok(blk.replace("always()", ""), agg, shard):
        problems.append("%s: 阴性对照失效: 去掉 always() 没被判红" % agg)
    # 阴性对照: needs 里拿掉分片 (字符串与列表两种写法) 必须判红
    if shard in needs_of({"needs": [x for x in needs if x != shard]}) or shard in needs_of({"needs": "changes"}):
        problems.append("%s: 阴性对照失效: needs 拿掉 %s 没被判红" % (agg, shard))
    if shard not in needs_of({"needs": shard}) or shard not in needs_of({"needs": ["changes", shard]}):
        problems.append("%s: 阳性对照失效: needs 的字符串/列表写法没被识别" % agg)
    print("  ok - %s 汇总 job: needs 含 %s + always() + success 白名单 (阴性对照: 去掉 always() / 拿掉分片 needs 都会红)" % (agg, shard))

if problems:
    for p in problems:
        print("FAIL: " + p)
    sys.exit(1)
print("PASS: 分片并集 == 选择器全集, 无重叠")
PY
