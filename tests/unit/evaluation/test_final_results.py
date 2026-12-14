"""Final results are read from saved runs; a missing source is reported, never filled in."""

from __future__ import annotations

import json
from pathlib import Path

from marl_agents.config import PROJECT_ROOT
from marl_agents.evaluation.final_results import FIX_RUN, build_final_results


def test_missing_sources_are_marked_unavailable(tmp_path: Path) -> None:
    out = build_final_results(tmp_path / "results", tmp_path / "summary")
    assert out["sections"] and all(not s["available"] and s["missing"] for s in out["sections"])
    assert all(set(s) == {"id", "available", "missing"} for s in out["sections"])


def test_fix_outcomes_are_inconclusive_when_the_baseline_suite_cannot_run(tmp_path: Path) -> None:
    run = tmp_path / "results" / FIX_RUN
    run.mkdir(parents=True)
    metrics = {
        "ok": {"baseline": {"exit": 1, "tests": 50}, "fixes": 3,
               "outcomes": {"ruff:regression_collection": 2, "llm:no_regression_detected": 1}},
        "broken": {"baseline": {"exit": 3, "tests": 1}, "fixes": 2,
                   "outcomes": {"ruff:no_regression_detected": 2}},
        "total": {},
    }  # fmt: skip
    (run / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    fixes = next(s for s in build_final_results(tmp_path / "results", tmp_path)["sections"]
                 if s["id"] == "fixes")  # fmt: skip
    assert fixes["by_source"]["ruff"] == {"regression": 2, "no_regression": 0, "inconclusive": 2}
    assert fixes["by_source"]["llm"] == {"regression": 0, "no_regression": 1, "inconclusive": 0}
    assert fixes["total"] == 5


def test_reported_numbers_match_the_saved_runs() -> None:
    results = PROJECT_ROOT / "experiments" / "results"
    out = build_final_results(results, results.parent / "evaluation_summary")
    by_id = {s["id"]: s for s in out["sections"]}
    if not by_id["codereviewer"]["available"]:  # runs are gitignored: skip on a clean checkout
        return
    chrf = {r["config"]: round(r["chrf"], 2) for r in by_id["codereviewer"]["rows"]}
    assert chrf == {"A": 5.36, "B": 12.32, "C": 10.65, "D": 10.97}
