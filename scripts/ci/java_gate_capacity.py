"""Size both Java Gate matrices from one read-only snapshot before fan-out."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
from urllib.request import Request, urlopen


def matrices(busy):
    # Standard hosted jobs share the Team limit. Leave two slots on quiet runs.
    # Keep enough workers for the Spring contexts and PostgreSQL connection cap.
    count = max(36, min(58, 60 - busy))
    pg = round(count * 22 / 50)
    return {"fast": list(range(count - pg)), "pg": list(range(pg))}


def fetch(path):
    url = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"
    req = Request(url, headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]})
    with urlopen(req, timeout=3) as response:
        return json.load(response)


def occupied(current, read=fetch):
    # Repository visibility only. A sibling workflow or another repository may
    # acquire more slots while these jobs are being scheduled.
    runs = read("runs?status=in_progress&per_page=20")
    if runs["total_count"] > 20:
        return 60
    ids = {int(run["id"]) for run in runs["workflow_runs"]} | {current}

    def workers(run):
        jobs = read(f"runs/{run}/jobs?per_page=100")
        if jobs["total_count"] > 100:
            return 60
        return sum(
            job["status"] in ("in_progress", "queued")
            and not (run == current and job["name"] in ("shared-bytecode", "pg-runtime"))
            and any(label.lower().startswith(("ubuntu-", "windows-", "macos-"))
                    for label in job["labels"])
            for job in jobs["jobs"]
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        return sum(pool.map(workers, ids))


if __name__ == "__main__":
    busy = occupied(int(os.environ["GITHUB_RUN_ID"]))
    plan = matrices(busy)
    print(f"JAVA_CAPACITY repo_busy={busy} fast={len(plan['fast'])} pg={len(plan['pg'])}", file=sys.stderr)
    for suite, indexes in plan.items():
        print(f"{suite}={json.dumps(indexes)}")
