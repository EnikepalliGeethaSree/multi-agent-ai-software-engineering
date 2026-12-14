"""Minimal LangGraph orchestrator: Code Review and Bug Detection in parallel, then the aggregator.

    START --> code_review   --+
          \\-> bug_detection --+--> aggregate --> END

The nodes are the agents' existing wrappers (`make_code_review_node`, `make_bug_detection_node`), so
the agents stay plain Python and runnable on their own; LangGraph only schedules them. Each node
writes its own state key, so the parallel branches never conflict. LangGraph is imported lazily
(`llm` extra).

The result is an ordinary `ReviewResult` (agent "orchestrator"), so every report renderer works on
it; `stats["aggregation"]` holds the per-agent counts and `stats["agents"]` each agent's own stats.

Parallelism: both agent nodes are in the same LangGraph superstep, and LangGraph's synchronous
`invoke` runs the tasks of one superstep concurrently on a thread pool. `stats["workflow"]` records
each node's start/end and worker thread, so the overlap is measured, not assumed.

Failures: an agent node that raises does not stop the graph. It records the error, the aggregator
merges what the other agent produced and the result is marked partial. If both fail, the run fails.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, TypedDict

from marl_agents.agents.bug_detection import BugDetectionAgent, make_bug_detection_node
from marl_agents.agents.code_review import CodeReviewAgent
from marl_agents.agents.code_review.node import make_code_review_node
from marl_agents.core.schemas import AgentRequest, ReviewResult, RunMetadata
from marl_agents.orchestration.aggregator import Aggregation, aggregate
from marl_agents.orchestration.events import WorkflowRecorder, node_intervals, overlap_s

logger = logging.getLogger(__name__)
AGENT_NODES = ("code_review", "bug_detection")


class OrchestrationError(RuntimeError):
    """Both agents failed: there is nothing to aggregate."""


class OrchestratorState(TypedDict, total=False):
    request: AgentRequest
    code_review_result: ReviewResult
    bug_detection_result: ReviewResult
    code_review_error: str
    bug_detection_error: str
    result: ReviewResult


def _observed(
    name: str,
    agent: CodeReviewAgent,
    inner: Callable[[dict[str, Any]], dict[str, Any]],
    recorder: WorkflowRecorder | None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Wrap an agent node: emit its start/finish, time it, and turn a crash into an error key."""

    def node(state: dict[str, Any]) -> dict[str, Any]:
        if recorder is not None:
            recorder.emit(name, "running")
            agent.on_stage = recorder.stage_hook(name)
        t = time.perf_counter()
        try:
            out = inner(state)
        except Exception as exc:  # partial result: the other agent's findings still count
            logger.exception("agent node %s failed", name)
            message = f"{type(exc).__name__}: {exc}"
            if recorder is not None:
                recorder.emit(name, "failed", error=message, duration_s=time.perf_counter() - t)
            return {f"{name}_error": message}
        result: ReviewResult = out[f"{name}_result"]
        if recorder is not None:
            recorder.emit(
                name,
                "completed",
                duration_s=round(time.perf_counter() - t, 4),
                findings=len(result.findings),
                review_status=result.stats.get("review_status", "complete"),
            )
        return out

    return node


def _trace(results: dict[str, ReviewResult], agg: Aggregation) -> dict[str, Any]:
    """Findings before aggregation, each pointing at the final finding it became."""
    final_of = {member: item.finding.id for item in agg.findings for member in item.members}
    before = [
        {
            "agent": agent,
            "id": f.id,
            "file": f.file,
            "start_line": f.start_line,
            "end_line": f.end_line,
            "category": str(f.category),
            "severity": str(f.severity),
            "confidence": f.confidence,
            "title": f.title,
            "final_id": final_of.get((agent, f.id)),
        }
        for agent, r in results.items()
        for f in r.findings
    ]
    after = [
        {
            "id": item.finding.id,
            "raised_by": item.raised_by,
            "members": [{"agent": a, "id": i} for a, i in item.members],
            "status": "merged" if len(item.members) > 1 else "unique",
        }
        for item in agg.findings
    ]
    return {"before": before, "after": after}


_SUM_USAGE_SKIP = {"model", "provider"}
_SUM_UNITS = ("units_total", "units_skipped", "units_from_cache", "units_deduplicated")
_SAME_INPUT = ("bytes_reviewed", "lines_reviewed", "files_reviewed", "files_total", "python_files")


def combine_agent_stats(
    agent_stats: dict[str, dict[str, Any]], wall_clock_s: float | None = None
) -> dict[str, Any]:
    """Top-level performance stats of an orchestrated run, built from the agents' own stats.

    Both agents read the same input, so size fields take the larger value. Tokens, LLM calls,
    review units and stage times are added up: they are work done by two agents. The total is
    wall-clock time (the agents ran at the same time), so stage times can add up to more than the
    total, and `concurrency` says how many agents ran. Nothing is estimated: a field no agent
    measured stays absent.
    """
    stats = list(agent_stats.values())
    out: dict[str, Any] = {}
    for key in ("mode", "static_enabled", "llm_enabled", "rag_enabled"):
        if key in stats[0]:
            out[key] = stats[0][key]
    for key in _SAME_INPUT:
        values = [s[key] for s in stats if isinstance(s.get(key), int | float)]
        if values:
            out[key] = max(values)
    for key in _SUM_UNITS:
        values = [s[key] for s in stats if isinstance(s.get(key), int | float)]
        if values:
            out[key] = sum(values)
    out["run_type"] = "warm" if any(s.get("run_type") == "warm" for s in stats) else "cold"

    usages = [s["llm_usage"] for s in stats if isinstance(s.get("llm_usage"), dict)]
    if usages:
        usage: dict[str, Any] = {}
        for u in usages:
            for k, v in u.items():
                if k in _SUM_USAGE_SKIP or isinstance(v, bool):
                    continue
                if isinstance(v, int | float):
                    usage[k] = usage.get(k, 0) + v
        out["llm_usage"] = usage
    out["llm_calls"] = [c for s in stats for c in s.get("llm_calls", [])]

    timings = [s["timing"] for s in stats if isinstance(s.get("timing"), dict)]
    if timings:
        timing: dict[str, Any] = {}
        for t in timings:
            for k, v in t.items():
                if k in ("spans", "concurrency", "total_sec", "other_sec") or isinstance(v, bool):
                    continue
                if isinstance(v, int | float):
                    timing[k] = round(timing.get(k, 0) + v, 4)
                elif isinstance(v, dict):  # per-tool static times
                    slot = timing.setdefault(k, {})
                    for tool, sec in v.items():
                        slot[tool] = round(slot.get(tool, 0) + sec, 4)
                elif isinstance(v, list) and k == "failed_stages":
                    timing[k] = sorted({*timing.get(k, []), *v})
        total = wall_clock_s if wall_clock_s is not None else max(t["total_sec"] for t in timings)
        timing["total_sec"] = round(total, 4)
        parts = ("static_analysis_sec", "rag_index_sec", "rag_retrieval_sec", "llm_inference_sec",
                 "validation_sec", "ingestion_parsing_sec")  # fmt: skip
        timing["other_sec"] = round(max(0.0, total - sum(timing.get(k, 0) for k in parts)), 4)
        timing["concurrency"] = len(timings)
        out["timing"] = timing
    return out


def _make_aggregate_node(
    recorder: WorkflowRecorder | None,
) -> Callable[[OrchestratorState], dict[str, Any]]:
    def node(state: OrchestratorState) -> dict[str, Any]:
        if recorder is not None:
            recorder.emit("aggregate", "running")
        try:
            out = _aggregate(state, recorder)
        except Exception as exc:
            if recorder is not None:
                recorder.emit("aggregate", "failed", error=f"{type(exc).__name__}: {exc}")
            raise
        if recorder is not None:
            summary = out["result"].stats["aggregation"]
            recorder.emit("aggregate", "completed", **summary)
        return out

    return node


def _aggregate_node(state: OrchestratorState) -> dict[str, Any]:
    """Kept for callers that build their own graph; no events."""
    return _aggregate(state, None)


def _aggregate(state: OrchestratorState, recorder: WorkflowRecorder | None) -> dict[str, Any]:
    results: dict[str, ReviewResult] = {
        n: state[f"{n}_result"]  # type: ignore[literal-required]
        for n in AGENT_NODES
        if f"{n}_result" in state
    }
    failures = {
        n: state[f"{n}_error"]  # type: ignore[literal-required]
        for n in AGENT_NODES
        if f"{n}_error" in state
    }
    if not results:
        raise OrchestrationError(
            "both agents failed: " + "; ".join(f"{n}: {e}" for n, e in failures.items())
        )
    agg = aggregate({n: r.findings for n, r in results.items()})
    findings = []
    for item in agg.findings:
        note = f"raised by: {', '.join(item.raised_by)}"
        findings.append(item.finding.model_copy(update={"notes": [*item.finding.notes, note]}))
    first = next(iter(results.values()))
    meta = first.metadata
    stats: dict[str, Any] = {
        "aggregation": agg.summary.model_dump(),
        "aggregation_trace": _trace(results, agg),
        "raised_by": {f.id: item.raised_by for f, item in zip(findings, agg.findings, strict=True)},
        "agents": {n: r.stats for n, r in results.items()},
        "agent_status": {
            **{n: "completed" for n in results},
            **{n: "failed" for n in failures},
        },
        "agent_errors": failures,
        # A partial or failed agent makes the whole result partial; it never looks complete.
        "review_status": (
            "partial"
            if failures or any(r.stats.get("review_status") == "partial" for r in results.values())
            else "complete"
        ),
        "units_failed": sum(int(r.stats.get("units_failed", 0) or 0) for r in results.values()),
        "units_not_attempted": sum(
            int(r.stats.get("units_not_attempted", 0) or 0) for r in results.values()
        ),
    }
    quota = next((q for r in results.values() if (q := r.stats.get("quota"))), None)
    if quota:
        stats["quota"] = quota
    wall_clock: float | None = None
    if recorder is not None:
        intervals = node_intervals(recorder.events)
        stats["workflow"] = {
            "nodes": intervals,
            "agents_overlap_s": overlap_s(
                intervals.get("code_review", {}), intervals.get("bug_detection", {})
            ),
        }
        spans = [v for k, v in intervals.items() if k in AGENT_NODES and "end_s" in v]
        if spans:  # first agent start -> last agent end, measured on the graph's clock
            wall_clock = max(v["end_s"] for v in spans) - min(v["start_s"] for v in spans)
    stats.update(combine_agent_stats({n: r.stats for n, r in results.items()}, wall_clock))
    result = ReviewResult(
        agent="orchestrator",
        findings=findings,
        rejected_findings=sum(r.rejected_findings for r in results.values()),
        errors=[
            *(f"[{n}] {e}" for n, r in results.items() for e in r.errors),
            *(f"[{n}] agent failed: {e}" for n, e in failures.items()),
        ],
        metadata=RunMetadata(
            agent="orchestrator",
            provider=meta.provider,
            model=meta.model,
            temperature=meta.temperature,
            prompt_versions={
                f"{n}.{k}": v
                for n, r in results.items()
                for k, v in r.metadata.prompt_versions.items()
            },
            rag_enabled=meta.rag_enabled,
            started_at=min(r.metadata.started_at for r in results.values()),
            finished_at=datetime.now(UTC),
        ),
        files_analyzed=max(r.files_analyzed for r in results.values()),
        lines_analyzed=max(r.lines_analyzed for r in results.values()),
        stats=stats,
    )
    if "bug_detection" in results and "localization" in results["bug_detection"].artifacts:
        result.artifacts["localization"] = results["bug_detection"].artifacts["localization"]
    return {"result": result}


def build_graph(
    code_review: CodeReviewAgent,
    bug_detection: BugDetectionAgent,
    recorder: WorkflowRecorder | None = None,
) -> Any:
    """Compiled LangGraph graph; `graph.invoke({"request": request})["result"]`."""
    from langgraph.graph import END, START, StateGraph

    graph: Any = StateGraph(OrchestratorState)  # node functions take plain dict states
    graph.add_node(
        "code_review",
        _observed("code_review", code_review, make_code_review_node(code_review), recorder),
    )
    graph.add_node(
        "bug_detection",
        _observed("bug_detection", bug_detection, make_bug_detection_node(bug_detection), recorder),
    )
    graph.add_node("aggregate", _make_aggregate_node(recorder))
    graph.add_edge(START, "code_review")
    graph.add_edge(START, "bug_detection")
    graph.add_edge(["code_review", "bug_detection"], "aggregate")  # waits for both
    graph.add_edge("aggregate", END)
    return graph.compile()


def run_orchestrated(
    code_review: CodeReviewAgent,
    bug_detection: BugDetectionAgent,
    request: AgentRequest,
    recorder: WorkflowRecorder | None = None,
) -> ReviewResult:
    if recorder is not None:
        recorder.emit("graph", "running", nodes=["code_review", "bug_detection", "aggregate"])
    try:
        result: ReviewResult = build_graph(code_review, bug_detection, recorder).invoke(
            {"request": request}
        )["result"]
    except Exception as exc:
        if recorder is not None:
            recorder.emit("graph", "failed", error=f"{type(exc).__name__}: {exc}")
        raise
    if recorder is not None:
        recorder.emit("graph", "completed")
    return result


class Orchestrator:
    """Runs both agents through the graph; quacks like an agent for the job runner."""

    name = "orchestrator"

    def __init__(
        self,
        code_review: CodeReviewAgent,
        bug_detection: BugDetectionAgent,
        recorder: WorkflowRecorder | None = None,
    ) -> None:
        self.code_review = code_review
        self.bug_detection = bug_detection
        self.recorder = recorder

    def run(self, request: AgentRequest) -> ReviewResult:
        return run_orchestrated(self.code_review, self.bug_detection, request, self.recorder)

    def partial_stats(self) -> dict[str, Any]:
        """Timing of the Code Review branch (the job runner's failure record needs one run)."""
        return self.code_review.partial_stats()
