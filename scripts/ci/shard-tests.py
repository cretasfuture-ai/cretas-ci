#!/usr/bin/env python3
"""Deterministic test-class sharding for java-gate-pr.yml.

Usage: shard-tests.py (--list FILE | --jpa) [--shard I --shards N] [--test-root DIR]
  --jpa    select *RepositoryQueryValidationTest from compiled test classes in the module
  --list   one surefire class pattern per line ('#' comments; '*' globs, explicit names allowed)
  no --shard: print the full set. Otherwise balance by historical suite duration,
  falling back to md5(name) % N when the weights file is absent.
A pattern that matches no test file is an error (explicit names: a deleted/renamed class must not
silently drop out of the gate).
"""
import argparse
from collections import Counter
import fnmatch
import hashlib
import os
from pathlib import Path
import sys

DEFAULT_ROOT = "backend/java/cretas-api/src/test/java"


def read_patterns(path):
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]


def all_classes(root):
    names = set()
    for _, _, files in os.walk(root):
        for f in files:
            if f.endswith(".java"):
                names.add(f[:-5])
    return names


def matched(patterns, classes):
    out, empty = set(), []
    for p in patterns:
        hit = {c for c in classes if fnmatch.fnmatchcase(c, p)}
        if not hit:
            empty.append(p)
        out |= hit
    return sorted(out), empty


def shard_of(name, n):
    return int(hashlib.md5(name.encode()).hexdigest()[:8], 16) % n


WEIGHTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "java-gate-shard-weights.txt")
DEFAULT_WEIGHT = 1.0


def read_weights(path, suite="fast"):
    """'ClassName seconds' per line; '#' comments. Missing file -> None (fall back to md5 % N)."""
    if not os.path.isfile(path):
        return None
    out = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            name, secs = ln.split()
            prefix, _, simple = name.rpartition(":")
            if (prefix or "fast") == suite:
                out[simple] = float(secs)
    return out


# These full-context tests have the same test profile and no bean overrides or
# dirty contexts. Schedule compatible classes together so Spring's normal cache
# can reuse startup. Keep RANDOM_PORT and MOCK separate. These are scheduling
# hints only: the selector remains the sole source of membership.
FAST_CONTEXT_GROUPS = (
    (
        "CcpMonitoringContractTest",
        "ClerkProcessEntryIntegrationTest",
        "MaterialConsumptionPlanWideIncludingWipRepositoryQueryValidationTest",
        "MaterialConsumptionUnsettledFamilyGateTest",
        "PendingFeedGhostPlanExclusionContractTest",
        "ProductionPotContractTest",
        "QcReleaseWebDrawContractTest",
    ),
    (
        "MaterialAliasMergeContractTest",
        "PendingFeedWiringContractTest",
        "RestaurantJavaSurfaceRemovalStartupGuardTest",
        "YieldPartialOutputPhaseContractTest",
        "YieldReportProcessParamsContractTest",
        "YieldReportProductStandardsContractTest",
    ),
)


def assign_balanced(names, n, weights, suite="fast"):
    """LPT by scheduling unit, breaking ties by name and then shard index."""
    pending = set(names)
    units = []
    if suite == "fast":
        for group in FAST_CONTEXT_GROUPS:
            members = tuple(sorted(pending.intersection(group)))
            if members:
                # Reserve one cold start plus a warm test allowance per extra class.
                cold = max(weights.get(name, DEFAULT_WEIGHT) for name in members)
                units.append((cold + 5 * (len(members) - 1), members))
                pending.difference_update(members)
    units.extend((weights.get(name, DEFAULT_WEIGHT), (name,)) for name in pending)
    loads = [0.0] * n
    owner = {}
    for weight, members in sorted(units, key=lambda unit: (-unit[0], unit[1])):
        i = min(range(n), key=lambda k: (loads[k], k))
        for name in members:
            owner[name] = i
        loads[i] += weight
    return owner


def jpa_classes(module):
    # Match the original Surefire wildcard on compiled classes, including classes
    # declared in a differently named source file. Keep package names distinct.
    root = module / "target/test-classes"
    suffix = "RepositoryQueryValidationTest"
    classes = sorted(".".join(p.relative_to(root).with_suffix("").parts)
                     for p in root.rglob("*" + suffix + ".class"))
    sources = Counter(p.stem for p in (module / "src/test/java").rglob("*" + suffix + ".java"))
    missing = sources - Counter(name.rsplit(".", 1)[-1] for name in classes)
    if not classes or missing:
        raise ValueError(f"missing compiled JPA tests: {sorted(missing)}")
    return classes


def main():
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--list")
    group.add_argument("--jpa", action="store_true")
    ap.add_argument("--shard", type=int)
    ap.add_argument("--shards", type=int)
    ap.add_argument("--test-root", default=DEFAULT_ROOT)
    a = ap.parse_args()
    if a.jpa:
        suite = "jpa"
        names = jpa_classes(Path.cwd())
    else:
        suite = "pg" if os.path.basename(a.list) == "java-gate-pg-tests.txt" else "fast"
        pats = read_patterns(a.list)
        if not pats:
            sys.exit("ERROR: no patterns in %s" % a.list)
        classes = all_classes(a.test_root)
        if not classes:
            sys.exit("ERROR: no test classes under %s" % a.test_root)
        names, empty = matched(pats, classes)
        if empty:
            sys.exit("ERROR: patterns matching no test class: %s" % ", ".join(empty))
    if a.shard is not None:
        if not a.shards or not 0 <= a.shard < a.shards:
            sys.exit("ERROR: need --shards N and 0 <= --shard < N")
        weights = read_weights(WEIGHTS_FILE, suite)
        if weights is None:
            names = [n for n in names if shard_of(n, a.shards) == a.shard]
        else:
            if a.jpa:
                weights = {name: weights.get(name.rsplit(".", 1)[-1], DEFAULT_WEIGHT) for name in names}
            owner = assign_balanced(names, a.shards, weights, suite)
            names = [n for n in names if owner[n] == a.shard]
        if not names:
            sys.exit("ERROR: shard %d/%d is empty" % (a.shard, a.shards))
    print(",".join(names))


if __name__ == "__main__":
    main()
