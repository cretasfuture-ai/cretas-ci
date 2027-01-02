"""Offline A/B on identical input pools. No requests to a running service."""
import argparse
import json
import os
from pathlib import Path
import secrets
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if Path(__file__).with_name(".env").exists() or not (args.model / "model.safetensors").is_file():
        parser.error("run from an isolated checkout without .env and supply local weights")
    pools = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    if not pools or args.rounds < 1 or any(len(p["documents"]) != 50 for p in pools):
        parser.error("expected nonempty 50-candidate pools and a positive number of rounds")
    os.environ.update(RERANK_PACKED_XLMR="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      MODEL_DIR=str(args.model.resolve()), RERANK_KEY=secrets.token_hex(32))

    import numpy as np
    import torch
    import app

    scorer = app.PACKED_SCORER
    if scorer is None:
        parser.error("no verified CUDA scorer")
    used = 0

    def counted(*a):
        nonlocal used
        result = scorer(*a)
        used += int(result is not None)
        return result

    def measure(req, packed):
        app.PACKED_SCORER = counted if packed else None
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start = time.perf_counter()
        scores = app.rerank(req, app.KEY)["scores"]
        torch.cuda.synchronize()
        ms = (time.perf_counter() - start) * 1000
        return np.asarray(scores), ms, torch.cuda.max_memory_allocated() / 2**20

    runs = {"stock": [], "candidate": []}
    mismatches = 0
    max_delta = 0.0
    try:
        for i in range(args.rounds):
            for j, pool in enumerate(pools):
                req = app.RerankRequest(query=pool["query"], documents=pool["documents"])
                outputs = {}
                for enabled in ((True, False) if (i+j) % 2 else (False, True)):
                    scores, ms, memory = measure(req, enabled)
                    if scores.shape != (50,) or not np.isfinite(scores).all():
                        raise ValueError("invalid scores")
                    outputs[enabled] = scores
                    runs["candidate" if enabled else "stock"].append((ms, memory))
                max_delta = max(max_delta, float(np.abs(outputs[True] - outputs[False]).max()))
                stock, fast = (np.argsort(-outputs[b], kind="stable")[:10] for b in (False, True))
                mismatches += int(not np.array_equal(stock, fast))
    finally:
        app.PACKED_SCORER = scorer
    for name, rows in runs.items():
        ms, memory = np.array(rows).T
        print(name, "p50/p95 ms", np.percentile(ms, [50, 95]), "peak allocated MiB", max(memory))
    print("packed", used, "of", len(runs["stock"]), "max delta", max_delta, "top-10 changes", mismatches)
    if not used:
        parser.error("no compacted batches")
    return int(mismatches > 0 or max_delta >= 0.002)


if __name__ == "__main__":
    raise SystemExit(main())
