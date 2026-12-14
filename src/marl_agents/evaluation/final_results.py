"""The final, reported results (paper Tables IV-IX and the presentation), read from saved runs.

The dashboard's Evaluation page shows only these. Every value is read from a named run folder in
`experiments/results/` or from `experiments/evaluation_summary/groq_final_results.json` (itself
re-verified from saved predictions by `scripts/groq_final_results.py`); nothing is typed in here.
A section whose source files are missing is returned with `available: false` and the missing path,
never with placeholder numbers. Model: Groq openai/gpt-oss-120b, temperature 0 (D36: no other
provider's runs are mixed in).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

CONFIGS = ["A", "B", "C", "D"]
CONFIG_LABEL = {
    "A": "Static only",
    "B": "LLM only",
    "C": "Static + LLM",
    "D": "Static + LLM + RAG",
}
KEY_TO_LETTER = {"static_only": "A", "llm_only": "B", "static_llm": "C", "static_llm_rag": "D"}

# The runs the paper and presentation report (see paper/Paper6_Experiments_and_Notes.md).
CODEREVIEWER_ABLATION = "20261122T125404Z_ablation_codereviewer_msg"
OCHIAI_RUN = "20261122T165608Z_ochiai_bugsinpy_dev_test_n40"
RETRIEVAL_RUN = "20261122T114047Z_retrieval_src"
FIX_RUN = "20261122T145847Z_fix_validation_clean_repos"
INTEGRATED_RUN = "20261122T125931Z_integrated_planted"
GROQ_FINAL = "groq_final_results.json"
RETRIEVERS = [
    ("hashing", "Hashing (used)"),
    ("bm25", "BM25"),
    ("sentence-transformers/all-MiniLM-L6-v2", "MiniLM"),
    ("flax-sentence-embeddings/st-codesearch-distilroberta-base", "CodeSearch"),
    ("random_baseline", "Random"),
]


class MissingSource(FileNotFoundError):
    """A source file of a reported result is not on disk."""


def _load(path: Path) -> Any:
    if not path.is_file():
        raise MissingSource(str(path))
    return json.loads(path.read_text(encoding="utf-8"))


def _section(name: str, build: Any) -> dict[str, Any]:
    try:
        return {"id": name, "available": True, **build()}
    except MissingSource as exc:
        logger.warning("final results: %s unavailable (%s missing)", name, exc)
        return {"id": name, "available": False, "missing": str(exc)}


def _codereviewer(results: Path, summary: Path) -> dict[str, Any]:
    m = _load(results / CODEREVIEWER_ABLATION / "metrics.json")
    table = m["tables"][0]
    rows = []
    for row in table["rows"]:
        letter = row["configuration"]["letter"]
        v = row["values"]
        rows.append(
            {
                "config": letter,
                "label": CONFIG_LABEL[letter],
                "bleu4": v["bleu4"],
                "rouge_l": v["rouge_l"],
                "chrf": v["chrf"],
                "coverage": v["coverage"],
            }
        )
    # Paired bootstrap lines as the run wrote them; only the chrF part of each is shown.
    tests = []
    for line in table.get("statistics", []):
        if "paired bootstrap" not in line:
            continue
        pair = line.split(" (", 1)[0]
        chrf = next(
            (p.strip() for p in line.split(": ", 1)[1].split("; ") if p.startswith("chrF")), None
        )
        if chrf:
            tests.append({"pair": pair, "chrf": chrf})
    groq = _load(summary / GROQ_FINAL)["planted"]["configurations"]
    planted = [
        {
            "config": c,
            "label": CONFIG_LABEL[c],
            "recall_mean": groq[c]["issue_recall"]["mean"],
            "issues_found_per_run": groq[c]["issues_found_per_run"],
        }
        for c in CONFIGS
        if c in groq
    ]
    return {
        "title": "Code Review Agent: CodeReviewer comment generation (n = 150) and planted issues",
        "rows": rows,
        "n": 150,
        "bootstrap": tests,
        "planted": planted,
        "planted_issues": _load(summary / GROQ_FINAL)["planted"]["issues"],
        "sources": [CODEREVIEWER_ABLATION, *(r for rs in m["runs"].values() for r in rs)],
    }


def _bugsinpy(summary: Path) -> dict[str, Any]:
    b = _load(summary / GROQ_FINAL)["bugsinpy"]
    out: dict[str, Any] = {
        "title": "Bug Detection Agent: BugsInPy (20 bugs per split)",
        "splits": {},
    }
    sources: list[str] = []
    for split in ("dev", "test"):
        loc, det = b[f"localization_{split}"], b[f"detection_{split}"]
        rows = []
        for c in CONFIGS:
            lo, de = loc.get(c), det.get(c)
            if lo is None or de is None:
                continue
            sources += [lo["run"], de["run"]]
            rows.append(
                {
                    "config": c,
                    "label": CONFIG_LABEL[c],
                    "top_1": lo["top_1"],
                    "top_3": lo["top_3"],
                    "top_5": lo["top_5"],
                    "mrr": lo["mrr"],
                    "precision": de["precision"],
                    "recall": de["recall"],
                    "f1": de["f1"],
                    "told_apart": de["told_apart"],
                    "bugs": de["bugs"],
                    "false_positives_per_bug": de["false_positives_per_bug"],
                }
            )
        out["splits"][split] = rows
    out["sources"] = sources
    return out


def _ochiai(results: Path) -> dict[str, Any]:
    m = _load(results / OCHIAI_RUN / "metrics.json")
    splits = {}
    for split in ("dev", "test"):
        s = m[split]
        rows = [
            {
                "method": "Ochiai",
                "top1": s["ochiai"]["top1"],
                "top5": s["ochiai"]["top5"],
                "mrr": s["ochiai"]["mrr"],
                "p_vs_ochiai": None,
            }
        ]
        for key, letter in KEY_TO_LETTER.items():
            r = s[key]
            rows.append(
                {
                    "method": letter,
                    "label": CONFIG_LABEL[letter],
                    "top1": r["top1"],
                    "top5": r["top5"],
                    "mrr": r["mrr"],
                    "p_vs_ochiai": r["mcnemar_top1_vs_ochiai"]["p"],
                }
            )
        splits[split] = {"bugs": s["ochiai_eligible"], "of": s["bugs"], "rows": rows}
    return {
        "title": "Baseline: Ochiai spectrum-based fault localisation",
        "splits": splits,
        "sources": [OCHIAI_RUN],
    }


def _retrieval(results: Path) -> dict[str, Any]:
    m = _load(results / RETRIEVAL_RUN / "metrics.json")
    rows = [
        {
            "method": label,
            "recall10": m[key]["recall@10"],
            "precision10": m[key]["precision@10"],
            "mrr": m[key]["mrr"],
            "ndcg10": m[key]["ndcg@10"],
        }
        for key, label in RETRIEVERS
        if key in m
    ]
    return {
        "title": "RAG retrieval comparison",
        "rows": rows,
        "chunks": m["n_chunks"],
        "queries": m["n_queries"],
        "relevance": m["relevance"],
        "sources": [RETRIEVAL_RUN],
    }


def _evidence(results: Path) -> dict[str, Any]:
    abl = _load(results / CODEREVIEWER_ABLATION / "metrics.json")
    rows = []
    for key, runs in abl["runs"].items():
        letter = KEY_TO_LETTER[key]
        if letter == "A":
            continue  # no LLM findings to validate
        funnel = _load(results / runs[0] / "metrics.json").get("llm_funnel", {})
        raw = funnel.get("llm_findings_raw")
        rejected = funnel.get("llm_rejected_by_reason", {}).get("evidence_not_found", 0)
        if raw:
            rows.append(
                {
                    "config": letter,
                    "raw": raw,
                    "evidence_rejected": rejected,
                    "rate": rejected / raw,
                    "run": runs[0],
                }
            )
    return {
        "title": "Evidence validation (CodeReviewer, n = 150)",
        "rows": rows,
        "sources": [r["run"] for r in rows],
    }


def _fixes(results: Path) -> dict[str, Any]:
    m = _load(results / FIX_RUN / "metrics.json")
    by_source: dict[str, dict[str, int]] = {}
    repos = []
    for repo, r in m.items():
        if repo == "total" or not isinstance(r, dict) or "baseline" not in r:
            continue
        base = r["baseline"]
        # pytest exit 0/1 = the suite ran (1: some tests already failed before any fix). Any other
        # code means the suite could not run, so a fix's outcome there cannot be judged.
        valid = base["exit"] in (0, 1) and base["tests"] > 1
        repos.append(
            {
                "repo": repo,
                "fixes": r["fixes"],
                "baseline_tests": base["tests"],
                "baseline_valid": valid,
            }
        )
        for outcome, n in r["outcomes"].items():
            source, result = outcome.split(":", 1)
            slot = by_source.setdefault(
                source, {"regression": 0, "no_regression": 0, "inconclusive": 0}
            )
            if not valid:
                slot["inconclusive"] += n
            elif result.startswith("regression"):
                slot["regression"] += n
            else:
                slot["no_regression"] += n
    return {
        "title": "Fix validation (each repository's own tests)",
        "by_source": by_source,
        "repos": repos,
        "total": sum(r["fixes"] for r in repos),
        "sources": [FIX_RUN],
    }


def _integrated(results: Path) -> dict[str, Any]:
    runs = _load(results / INTEGRATED_RUN / "metrics.json")
    rows = []
    for r in runs:
        letter = KEY_TO_LETTER.get(r["configuration"], r["configuration"])
        for agent in ("code_review", "bug_detection", "orchestrated"):
            a = r.get(agent)
            if not isinstance(a, dict):
                continue
            s = a["score"]
            rows.append(
                {
                    "config": letter,
                    "agent": agent,
                    "recall": s["recall"],
                    "precision": s["precision"],
                    "seconds": a["seconds"],
                    "findings": a["findings"],
                }
            )
    d = next((r for r in runs if r["configuration"] == "static_llm_rag"), None)
    aggregation = d["orchestrated"].get("aggregation") if d else None
    return {
        "title": "Integrated run: both agents through LangGraph (planted repository)",
        "rows": rows,
        "aggregation": aggregation,
        "sources": [INTEGRATED_RUN],
    }


def build_final_results(results_dir: Path, summary_dir: Path) -> dict[str, Any]:
    return {
        "model": "Groq openai/gpt-oss-120b, temperature 0",
        "configs": CONFIG_LABEL,
        "sections": [
            _section("codereviewer", lambda: _codereviewer(results_dir, summary_dir)),
            _section("bugsinpy", lambda: _bugsinpy(summary_dir)),
            _section("ochiai", lambda: _ochiai(results_dir)),
            _section("retrieval", lambda: _retrieval(results_dir)),
            _section("evidence", lambda: _evidence(results_dir)),
            _section("fixes", lambda: _fixes(results_dir)),
            _section("integrated", lambda: _integrated(results_dir)),
        ],
    }
