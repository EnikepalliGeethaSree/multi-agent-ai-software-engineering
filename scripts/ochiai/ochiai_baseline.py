"""Ochiai spectrum-based fault-localisation baseline on the same BugsInPy bugs as the Bug Detection Agent.

    .venv/Scripts/python scripts/ochiai/ochiai_baseline.py run   [--split dev|test|all] [--jobs 3]
    .venv/Scripts/python scripts/ochiai/ochiai_baseline.py score

`run`  : for each bug, exports the buggy commit from the cached bare repository into an isolated working
         copy and runs the bug's test file(s) inside a Docker container (python:<bug version>), with the
         bug's pinned requirements, recording per-test coverage contexts and per-test outcomes.
`score`: computes line-level Ochiai, aggregates to functions (max over the function's lines, innermost
         function, the same `file::qualname` names as the agent), ranks the functions and scores the
         gold functions exactly as the agent's localisation runs (the gold sets are read from the agent's
         saved predictions). Writes a new results folder; earlier results are never modified.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from marl_agents.ingestion.models import FileKind, classify  # noqa: E402
from marl_agents.parsing.python_ast import SymbolKind, parse_python  # noqa: E402

RES = ROOT / "experiments" / "results"
BUGS = ROOT / "capstone-datasets" / "bugsinpy" / "projects"
REPOS = ROOT / "data" / "cache" / "bugsinpy" / "repos"
RESOLVED = ROOT / "data" / "cache" / "bugsinpy" / "resolved"
WORK = ROOT / "data" / "cache" / "ochiai"
HARNESS = Path(__file__).resolve().parent
AGENT_RUNS = {
    "dev": {c: f"20261111T14035{s}Z_bugsinpy_localization_dev_{c}_n20" for c, s in
            (("static_only", "7"), ("llm_only", "8"), ("static_llm", "8"), ("static_llm_rag", "8"))},
    "test": {"static_only": "20261111T192728Z_bugsinpy_localization_test_static_only_n20",
             "llm_only": "20261111T192729Z_bugsinpy_localization_test_llm_only_n20",
             "static_llm": "20261111T192729Z_bugsinpy_localization_test_static_llm_n20",
             "static_llm_rag": "20261111T192730Z_bugsinpy_localization_test_static_llm_rag_n20"},
}


def agent_rows(split: str, config: str) -> dict[str, dict]:
    path = RES / AGENT_RUNS[split][config] / "predictions.jsonl"
    return {r["sample_id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def bug_ids(split: str) -> list[str]:
    return list(agent_rows(split, "static_llm"))


def info(bug: str) -> dict[str, str]:
    project, num = bug.rsplit("-", 1)
    text = (BUGS / project / "bugs" / num / "bug.info").read_text(encoding="utf-8")
    return dict(re.findall(r'(\w+)="([^"]*)"', text))


def designated_tests(bug: str) -> list[str]:
    project, num = bug.rsplit("-", 1)
    text = (BUGS / project / "bugs" / num / "run_test.sh").read_text(encoding="utf-8")
    out = []
    for line in text.replace("\r", "").splitlines():
        parts = line.split()
        if not parts:
            continue
        if "unittest" in parts:
            out += [p for p in parts[parts.index("unittest") + 1:] if not p.startswith("-")]
        else:
            out += [p for p in parts if "::" in p or p.endswith(".py")]
    return out


def norm(test_id: str) -> str:
    """'a/b.py::C::t[x]' and 'a.b.C.t' -> 'a.b.C.t'."""
    t = re.sub(r"\[.*\]$", "", test_id.strip())
    t = t.replace(".py::", "::").replace("::", ".").replace("/", ".")
    return t.removesuffix(".py")


def export_commit(bug: str) -> Path:
    project = bug.rsplit("-", 1)[0]
    sha = json.loads((RESOLVED / f"{bug}.json").read_text(encoding="utf-8"))["buggy_commit"]
    dest = WORK / "work" / bug
    if (dest / ".exported").exists():
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    tar_path = WORK / "work" / f"{bug}.tar"
    subprocess.run(["git", "-c", "protocol.ext.allow=never", "-C", str(REPOS / f"{project}.git"),
                    "archive", "--format=tar", "-o", str(tar_path), sha], check=True)
    with tarfile.open(tar_path) as tf:
        tf.extractall(dest, filter="data")
    tar_path.unlink()
    # as in BugsInPy's checkout: the buggy source with the fixed commit's version of the test file(s)
    resolved = json.loads((RESOLVED / f"{bug}.json").read_text(encoding="utf-8"))
    for tf_path in resolved["sample"]["test_files"]:
        blob = subprocess.run(["git", "-C", str(REPOS / f"{project}.git"), "show",
                               f"{resolved['fixed_commit']}:{tf_path}"], capture_output=True)
        if blob.returncode == 0:
            (dest / tf_path).parent.mkdir(parents=True, exist_ok=True)
            (dest / tf_path).write_bytes(blob.stdout)
    (dest / ".exported").write_text(sha)
    return dest


HEAVY: set[str] = set()  # all projects attempted (18 GB free after cleanup)
MIN_FREE_GB = 3.0


def image_for(version: str) -> str:
    major_minor = ".".join(version.split(".")[:2])
    # the full python:3.6 image is already present; newer versions use slim images to save disk
    return f"python:{major_minor}-slim"


def free_gb() -> float:
    import shutil
    return shutil.disk_usage(str(ROOT)).free / 1e9


def run_bug(bug: str) -> dict:
    out = WORK / "out_v2" / bug
    if (out / "coverage.json").exists() and (out / "outcomes.json").exists():
        return {"bug": bug, "status": "cached"}
    out.mkdir(parents=True, exist_ok=True)
    if bug.rsplit("-", 1)[0] in HEAVY:
        st = {"bug": bug, "status": "not_run_disk_budget"}
        (out / "status.json").write_text(json.dumps(st))
        return st
    if free_gb() < MIN_FREE_GB:
        st = {"bug": bug, "status": "not_run_disk_space", "free_gb": round(free_gb(), 2)}
        (out / "status.json").write_text(json.dumps(st))
        return st
    meta = info(bug)
    project, num = bug.rsplit("-", 1)
    src = export_commit(bug)
    tests = json.loads((RESOLVED / f"{bug}.json").read_text(encoding="utf-8"))["sample"]["test_files"]
    files = sorted({t for t in tests} | {d.split("::")[0] for d in designated_tests(bug) if "::" in d or d.endswith(".py")})
    if not files:
        files = tests
    start = time.time()
    cmd = ["docker", "run", "--rm", "--name", f"ochiai-{bug}", "--cpus", "3", "--memory", "2400m",
           "-v", f"{src}:/work", "-v", f"{BUGS / project / 'bugs' / num}:/bug:ro",
           "-v", f"{HARNESS}:/harness:ro", "-v", f"{out}:/out", "-e", f"TEST_FILES={' '.join(files)}", "-e", f"BUG_PYTHONPATH={meta.get('pythonpath', '')}",
           image_for(meta["python_version"]), "bash", "/harness/run_in_container.sh"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    status = {"bug": bug, "image": image_for(meta["python_version"]), "test_files": files,
              "seconds": round(time.time() - start, 1), "docker_exit": proc.returncode}
    (out / "status.json").write_text(json.dumps(status, indent=1))
    return status


def cmd_run(split: str, jobs: int) -> None:
    sh = HARNESS / "run_in_container.sh"
    sh.write_bytes(sh.read_bytes().replace(b"\r\n", b"\n"))
    bugs = bug_ids("dev") + bug_ids("test") if split == "all" else bug_ids(split)
    with ThreadPoolExecutor(jobs) as ex:
        for st in ex.map(run_bug, bugs):
            print(json.dumps(st), flush=True)


# ------------------------------------------------------------------------------------------- scoring
def function_scores(bug: str) -> tuple[str, dict[str, float], dict]:
    out = WORK / "out_v2" / bug
    st_path = out / "status.json"
    st = json.loads(st_path.read_text()) if st_path.exists() else {}
    if st.get("status", "").startswith("not_run"):
        return st["status"], {}, {}
    if not (out / "outcomes.json").exists() or not (out / "coverage.json").exists():
        return "environment_failed", {}, {}
    outcomes: dict[str, str] = json.loads((out / "outcomes.json").read_text())
    by_norm: dict[str, list[str]] = {}
    for nid in outcomes:
        by_norm.setdefault(norm(nid), []).append(nid)
    wanted = {norm(d) for d in designated_tests(bug)}
    designated = [nid for n in wanted for nid in by_norm.get(n, [])]
    # a designated id may name a whole class: include its methods
    for n in wanted:
        designated += [nid for k, ids in by_norm.items() if k.startswith(n + ".") for nid in ids]
    failing = {nid for nid in designated if outcomes.get(nid) in ("failed", "error")}
    passing = {nid for nid, o in outcomes.items() if o == "passed"}
    detail = {"tests_run": len(outcomes), "designated_found": len(set(designated)),
              "failing": len(failing), "passing": len(passing)}
    if not designated:
        return "designated_test_not_collected", {}, detail
    if not failing:
        return "failure_not_reproduced", {}, detail
    cov = json.loads((out / "coverage.json").read_text())
    src = WORK / "work" / bug
    scores: dict[str, float] = {}
    nf = len(failing)
    for path, data in cov.get("files", {}).items():
        rel = path.replace("\\", "/").removeprefix("./")
        if classify(rel) is not FileKind.CODE or not rel.endswith(".py"):
            continue
        contexts = data.get("contexts") or {}
        if not contexts:
            continue
        try:
            module = parse_python((src / rel).read_text(encoding="utf-8", errors="replace"), rel)
        except Exception:
            continue
        funcs = [s for s in module.symbols if s.kind is not SymbolKind.CLASS]
        for line_s, ctxs in contexts.items():
            ctx = set(ctxs)
            ef = len(ctx & failing)
            if not ef:
                continue
            ep = len(ctx & passing)
            score = ef / math.sqrt(nf * (ef + ep))
            line = int(line_s)
            around = [s for s in funcs if s.start_line <= line <= s.end_line]
            if not around:
                continue
            f = min(around, key=lambda s: s.end_line - s.start_line)
            name = f"{rel}::{f.qualname}"
            scores[name] = max(scores.get(name, 0.0), score)
    return "complete", scores, detail


def expected_rank(scores: dict[str, float], gold: set[str]) -> float | None:
    """Rank of the best gold function, ties resolved by their mean position (random tie-breaking)."""
    best = None
    for g in gold & set(scores):
        s = scores[g]
        higher = sum(1 for v in scores.values() if v > s)
        tied = sum(1 for v in scores.values() if v == s)
        r = higher + (tied + 1) / 2
        best = r if best is None else min(best, r)
    return best


def topk(ranks: list[float | None], k: int) -> float:
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks) if ranks else 0.0


def mrr(ranks: list[float | None]) -> float:
    return sum(1 / r for r in ranks if r) / len(ranks) if ranks else 0.0


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def cmd_score() -> None:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = RES / f"{stamp}_ochiai_bugsinpy_dev_test_n40"
    folder.mkdir(parents=True)
    rows, summary = [], {}
    for split in ("dev", "test"):
        agents = {c: agent_rows(split, c) for c in AGENT_RUNS[split]}
        split_rows = []
        for bug in bug_ids(split):
            gold = set(agents["static_llm"][bug]["gold_functions"])
            status, scores, detail = function_scores(bug)
            st = json.loads((WORK / "out_v2" / bug / "status.json").read_text()) if (WORK / "out_v2" / bug / "status.json").exists() else {}
            rank = expected_rank(scores, gold) if status == "complete" else None
            row = {"sample_id": bug, "split": split, "status": status, "gold_functions": sorted(gold),
                   "ochiai_rank": rank, "functions_scored": len(scores),
                   "top_functions": sorted(scores, key=lambda n: -scores[n])[:10], **detail,
                   "image": st.get("image"), "seconds": st.get("seconds"),
                   **{f"agent_rank_{c}": agents[c][bug]["gold_rank"] for c in agents}}
            split_rows.append(row)
        rows += split_rows
        ok = [r for r in split_rows if r["status"] == "complete"]
        res = {"bugs": len(split_rows), "ochiai_eligible": len(ok),
               "status_counts": {s: sum(1 for r in split_rows if r["status"] == s) for s in {r["status"] for r in split_rows}}}
        methods = {"ochiai": [r["ochiai_rank"] for r in ok]}
        methods.update({c: [r[f"agent_rank_{c}"] for r in ok] for c in AGENT_RUNS[split]})
        for name, ranks in methods.items():
            k1 = sum(1 for r in ranks if r is not None and r <= 1)
            res[name] = {"top1": round(topk(ranks, 1), 3), "top1_ci": wilson(k1, len(ranks)),
                         "top3": round(topk(ranks, 3), 3), "top5": round(topk(ranks, 5), 3),
                         "top10": round(topk(ranks, 10), 3), "mrr": round(mrr(ranks), 3)}
        hit = lambda r: r is not None and r <= 1  # noqa: E731
        for c in AGENT_RUNS[split]:
            b = sum(1 for r in ok if hit(r[f"agent_rank_{c}"]) and not hit(r["ochiai_rank"]))
            cc = sum(1 for r in ok if hit(r["ochiai_rank"]) and not hit(r[f"agent_rank_{c}"]))
            res[c]["mcnemar_top1_vs_ochiai"] = {"agent_only": b, "ochiai_only": cc, "p": round(mcnemar_exact(b, cc), 4)}
        summary[split] = res
    with open(folder / "predictions.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    (folder / "metrics.json").write_text(json.dumps(summary, indent=1))
    (folder / "meta.json").write_text(json.dumps({
        "baseline": "Ochiai (spectrum-based), function level = max line score, innermost function",
        "spectrum": "tests in the bug's test file(s); failing = BugsInPy-designated tests that fail; passing = tests that pass",
        "ties": "expected rank under random tie-breaking (mean position)",
        "sandbox": "Docker python:<major.minor of bug.info>, pinned BugsInPy requirements, --cpus 3 --memory 3g",
        "agent_runs": AGENT_RUNS, "created": stamp}, indent=1))
    print(folder)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "score"])
    ap.add_argument("--split", default="all")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    cmd_run(a.split, a.jobs) if a.cmd == "run" else cmd_score()
