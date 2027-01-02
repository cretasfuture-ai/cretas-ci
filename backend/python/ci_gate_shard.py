"""Only loaded by Python Gate (-p ci_gate_shard). Keep pytest order within files."""
from collections import Counter
import json
import os
from pathlib import Path

import pytest


def assign(counts, weights, total):
    # Whole modules stay together. Approximate the cost of new tests by their count.
    loads = [0.0] * total
    owners = {}
    costs = {p: weights.get(p, 0.04 * n) for p, n in counts.items()}
    for path in sorted(counts, key=lambda p: (-costs[p], p)):
        slot = min(range(total), key=loads.__getitem__)
        owners[path] = slot + 1
        loads[slot] += costs[path]
    return owners


class GateShard:
    def __init__(self, index, total, output):
        self.index, self.total, self.output = index, total, output
        self.finished = Counter()

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, items):
        # Partition after pytest's own -k, --deselect and project collection hooks.
        yield
        self.counts = Counter(i.nodeid.split("::", 1)[0] for i in items)
        weights = json.loads(Path(__file__).with_name("ci_gate_seconds.json").read_text("utf-8"))
        owners = assign(self.counts, weights, self.total)
        items[:] = [i for i in items if owners[i.nodeid.split("::", 1)[0]] == self.index]
        self.selected = Counter(i.nodeid for i in items)
        if not self.selected:
            raise pytest.UsageError("empty Python Gate shard")

    def pytest_runtest_logfinish(self, nodeid):
        self.finished[nodeid] += 1

    def pytest_sessionfinish(self, session, exitstatus):
        if exitstatus:
            return
        if not self.finished or self.finished != self.selected:
            raise pytest.UsageError("Python Gate started/completed set differs from selection")
        ran = Counter()
        for node, count in self.finished.items():
            ran[node.split("::", 1)[0]] += count
        self.output.write_text(json.dumps(dict(index=self.index, total=self.total,
                                               expected=self.counts, ran=ran)), encoding="utf-8")
        print(f"GATE_SHARD {self.index}/{self.total} executed={sum(ran.values())} selected={sum(self.counts.values())}")


def pytest_configure(config):
    index, total = map(int, os.environ["GATE_SHARD"].split("/"))
    if not 1 <= index <= total:
        raise pytest.UsageError("invalid Python Gate shard")
    config.pluginmanager.register(GateShard(index, total, Path(os.environ["GATE_REPORT"])))
