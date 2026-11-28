"""Integrated two-agent evaluation: Code Review alone, Bug Detection alone, and both through LangGraph.

    .venv/Scripts/python scripts/integrated_eval.py --config configs/groq.yaml

On the planted-issue repository (17 labelled issues + one clean file), for configuration A (Static Only,
no LLM) and D (Static + LLM + RAG): each agent alone, then the orchestrated graph (both agents in
parallel + Result Aggregator). The response cache and unit caches are OFF, so every LLM run sends real
requests and the times and tokens are measured, not replayed. Writes a new results folder.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from marl_agents.agents.bug_detection import BugDetectionAgent  # noqa: E402
from marl_agents.agents.code_review import CodeReviewAgent  # noqa: E402
from marl_agents.config import load_settings  # noqa: E402
from marl_agents.core.schemas import AgentRequest  # noqa: E402
from marl_agents.evaluation.configurations import apply_configuration  # noqa: E402
from marl_agents.evaluation.metrics import ExpectedIssue, detection_metrics  # noqa: E402
from marl_agents.llm.factory import create_provider  # noqa: E402
from marl_agents.orchestration.graph import run_orchestrated  # noqa: E402

REPO = ROOT / "tests" / "fixtures" / "repos" / "planted"
SPEC = json.loads((ROOT / "tests" / "fixtures" / "repos" / "planted_expected.json").read_text(encoding="utf-8"))
EXPECTED = [ExpectedIssue.model_validate(x) for x in SPEC["issues"]]


def score(findings) -> dict:
    d = detection_metrics(findings, EXPECTED, SPEC.get("negative_files")).model_dump()
    return {k: d[k] for k in d if not isinstance(d[k], list) or k in ("found_ids", "missed_ids")}


def settings(config: Path, configuration: str):
    s = apply_configuration(load_settings(config), configuration)
    s.review.unit_cache = s.review.analysis_cache = False
    s.llm.response_cache = False
    return s


def run(config: Path, configuration: str) -> dict:
    s = settings(config, configuration)
    out: dict = {"configuration": configuration}
    for mode in ("code_review", "bug_detection", "orchestrated"):
        llm = None if configuration == "static_only" else create_provider(s.llm)
        cr = CodeReviewAgent(llm, settings=s, progress=lambda _m: None)
        bd = BugDetectionAgent(llm, settings=s, progress=lambda _m: None)
        req = AgentRequest(repo_path=str(REPO))
        t = time.perf_counter()
        if mode == "code_review":
            res = cr.run(req)
        elif mode == "bug_detection":
            res = bd.run(req)
        else:
            res = run_orchestrated(cr, bd, req)
        secs = round(time.perf_counter() - t, 2)
        row = {"seconds": secs, "findings": len(res.findings), "score": score(res.findings),
               "usage": llm.usage.snapshot() if llm else None,
               "categories": sorted({str(f.category) for f in res.findings})}
        if mode == "orchestrated":
            row["aggregation"] = res.stats["aggregation"]
            row["raised_by"] = res.stats["raised_by"]
        row["finding_list"] = [{"id": f.id, "file": f.file, "start": f.start_line, "end": f.end_line,
                                "category": str(f.category), "severity": str(f.severity),
                                "title": f.title} for f in res.findings]
        out[mode] = row
        print(configuration, mode, secs, "s", len(res.findings), "findings",
              "recall", row["score"].get("recall"), flush=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/groq.yaml")
    ap.add_argument("--configurations", default="static_only,static_llm_rag")
    a = ap.parse_args()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = ROOT / "experiments" / "results" / f"{stamp}_integrated_planted"
    folder.mkdir(parents=True)
    results = [run(ROOT / a.config, c) for c in a.configurations.split(",")]
    s = settings(ROOT / a.config, "static_llm_rag")
    meta = {"created": stamp, "repo": "tests/fixtures/repos/planted", "issues": len(EXPECTED),
            "provider": s.llm.provider, "model": s.llm.model, "temperature": s.llm.temperature,
            "seed": s.llm.seed, "embedder": s.rag.embedding_model, "response_cache": False}
    (folder / "meta.json").write_text(json.dumps(meta, indent=1))
    (folder / "metrics.json").write_text(json.dumps(results, indent=1, default=str))
    print(folder)
