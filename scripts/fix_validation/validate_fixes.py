"""Validate the Code Review Agent's suggested fixes by running each clean repository's test suite.

    .venv/Scripts/python scripts/fix_validation/validate_fixes.py run      # Docker, per repository
    .venv/Scripts/python scripts/fix_validation/validate_fixes.py score

Fixes come from the official clean-repository runs (configuration D, Groq). For each repository an
isolated copy of the pinned commit is exported (the clone is never modified), the test suite is run
once without changes (baseline), then once per fix with only that fix applied. A fix whose run adds
failures relative to the baseline is a regression; otherwise "no regression detected", which shows the
fix does not break tested behaviour but does not prove it correct (no test targets these issues).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tarfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CLONES = ROOT / "data" / "cache" / "clean_repos"
WORK = ROOT / "data" / "cache" / "fixval"
RES = ROOT / "experiments" / "results"
RUNS = {
    "requests": ("20261111T115458Z_cleanrepo_requests_static_llm_rag", "src/requests",
                 "pip install -q -e '.[socks]' 'pytest-httpbin==2.1.0' 'httpbin~=0.10.0' pytest-mock "
                 "pytest-xdist trustme 'pytest>=3'",
                 "python -m pytest tests -q -p no:cacheprovider -n 4"),
    "flask": ("20261111T115751Z_cleanrepo_flask_static_llm_rag", "src/flask",
              "pip install -q -e . asgiref pytest python-dotenv pytest-xdist",
              "python -m pytest tests -q -p no:cacheprovider -n 4"),
    "pydantic": ("20261111T120830Z_cleanrepo_pydantic_static_llm_rag", "pydantic",
                 "pip install -q -e . pytz dirty-equals pytest pytest-mock pytest-pretty faker hypothesis "
                 "email-validator inline-snapshot pytest-examples pytest-benchmark 'pytest-run-parallel>=0.3.1' "
                 "packaging jsonschema time-machine cloudpickle ansi2html devtools sqlalchemy pytest-codspeed",
                 # tests/test_main.py needs a pydantic-core newer than the pinned 2.50.0 wheel
                 # (ModelFieldsSet); the Rust core is not built, so that one module is excluded.
                 "python -m pytest tests -q -p no:cacheprovider --ignore=tests/test_main.py"),
}


def fixes_for(repo: str) -> list[dict]:
    run, pkg, _, _ = RUNS[repo]
    out = []
    for line in (RES / run / "predictions.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        fx = f.get("suggested_fix")
        if fx:
            out.append({"id": f["id"], "rule_id": f.get("rule_id"), "source": fx["source"],
                        "verified": fx["verified"], "repo_path": f"{pkg}/{fx['file']}",
                        "start_line": fx["start_line"], "end_line": fx["end_line"],
                        "replacement": fx["replacement"], "diff": fx["diff"]})
    return out


def export(repo: str) -> Path:
    dest = WORK / repo / "src"
    if (dest / ".exported").exists():
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    tar = WORK / repo / "src.tar"
    subprocess.run(["git", "-C", str(CLONES / repo), "archive", "--format=tar", "-o", str(tar), "HEAD"], check=True)
    with tarfile.open(tar) as tf:
        tf.extractall(dest, filter="data")
    tar.unlink()
    (dest / ".exported").write_text("ok")
    return dest


def cmd_run(repos: list[str]) -> None:
    for repo in repos:
        _, _, install, test = RUNS[repo]
        src = export(repo)
        inp, out = WORK / repo / "in", WORK / repo / "out"
        inp.mkdir(exist_ok=True)
        out.mkdir(exist_ok=True)
        (inp / "fixes.json").write_text(json.dumps(fixes_for(repo), indent=1))
        script = f"cd /work; pip install -q --disable-pip-version-check --no-cache-dir -U pip >/dev/null; " \
                 f"export PIP_NO_CACHE_DIR=1; {install} > /out/install.log 2>&1 || echo INSTALL_FAIL >> /out/install.log; " \
                 f"python /harness/in_container.py"
        cmd = ["docker", "run", "--rm", "--name", f"fixval-{repo}", "--cpus", "4", "--memory", "3g",
               "-v", f"{src}:/work", "-v", f"{inp}:/in:ro", "-v", f"{out}:/out", "-v", f"{HERE}:/harness:ro",
               "-e", f"REPO={repo}", "-e", f"TEST_CMD={test}", "python:3.11-slim", "bash", "-c", script]
        print(repo, "->", subprocess.run(cmd).returncode, flush=True)


def cmd_run_sliced(repo: str, n: int) -> None:
    """Run one repository's fixes in n parallel containers (each runs its own baseline), then merge."""
    _, _, install, test = RUNS[repo]
    src = export(repo)
    fixes = fixes_for(repo)
    procs = []
    for i in range(n):
        inp, out = WORK / repo / f"in_{i}", WORK / repo / f"out_{i}"
        inp.mkdir(exist_ok=True)
        out.mkdir(exist_ok=True)
        (inp / "fixes.json").write_text(json.dumps(fixes[i::n], indent=1))
        script = (f"cp -a /src /work && cd /work; pip install -q --disable-pip-version-check --no-cache-dir -U pip >/dev/null; "
                  f"export PIP_NO_CACHE_DIR=1; {install} > /out/install.log 2>&1 || echo INSTALL_FAIL >> /out/install.log; "
                  f"python /harness/in_container.py")
        cmd = ["docker", "run", "--rm", "--name", f"fixval-{repo}-{i}", "--cpus", "4", "--memory", "3g",
               "-v", f"{src}:/src:ro", "-v", f"{inp}:/in:ro", "-v", f"{out}:/out", "-v", f"{HERE}:/harness:ro",
               "-e", f"REPO={repo}", "-e", f"TEST_CMD={test}", "python:3.11-slim", "bash", "-c", script]
        procs.append(subprocess.Popen(cmd))
    print(repo, "->", [p.wait() for p in procs], flush=True)
    parts = [json.loads((WORK / repo / f"out_{i}" / "results.json").read_text()) for i in range(n)]
    order = {f["id"]: k for k, f in enumerate(fixes)}
    merged = {"repo": repo, "test_cmd": parts[0]["test_cmd"], "baseline": parts[0]["baseline"],
              "baselines_per_slice": [{k: (len(v) if isinstance(v, list) else v) for k, v in p["baseline"].items() if k != "tail"} for p in parts],
              "fixes": sorted((x for p in parts for x in p["fixes"]), key=lambda x: order[x["id"]])}
    (WORK / repo / "out" / "results.json").write_text(json.dumps(merged, indent=1))


def cmd_score() -> None:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = RES / f"{stamp}_fix_validation_clean_repos"
    folder.mkdir(parents=True)
    summary, rows = {}, []
    for repo in RUNS:
        p = WORK / repo / "out" / "results.json"
        if not p.exists():
            summary[repo] = {"status": "not_run"}
            continue
        r = json.loads(p.read_text())
        b = r["baseline"]
        summary[repo] = {"baseline": {k: (len(v) if k == "failed" else v) for k, v in b.items() if k != "tail"},
                         "fixes": len(r["fixes"]),
                         "outcomes": {f"{s}:{o}": n for (s, o), n in Counter((x["source"], x["outcome"]) for x in r["fixes"]).items()}}
        rows += [{**x, "repo": repo} for x in r["fixes"]]
    total = Counter((x["source"], x["outcome"]) for x in rows)
    summary["total"] = {f"{s}:{o}": n for (s, o), n in sorted(total.items())}
    (folder / "metrics.json").write_text(json.dumps(summary, indent=1))
    with open(folder / "predictions.jsonl", "w", encoding="utf-8") as f:
        for x in rows:
            f.write(json.dumps(x) + "\n")
    (folder / "meta.json").write_text(json.dumps({"created": stamp, "image": "python:3.11-slim",
                                                  "runs": {k: v[0] for k, v in RUNS.items()},
                                                  "test_commands": {k: v[3] for k, v in RUNS.items()}}, indent=1))
    print(folder)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "runsliced":
        cmd_run_sliced(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1] == "run":
        cmd_run(sys.argv[2].split(",") if len(sys.argv) > 2 else list(RUNS))
    else:
        cmd_score()
