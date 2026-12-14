"""Live workflow events of the LangGraph orchestrator: real concurrency, join, merge, failures."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

import pytest

from marl_agents.core.schemas import (
    AgentRequest,
    Category,
    Finding,
    FindingSource,
    ReviewResult,
    RunMetadata,
    Severity,
)
from marl_agents.orchestration.events import WorkflowRecorder, node_intervals, overlap_s

pytest.importorskip("langgraph")

from marl_agents.orchestration.graph import (
    OrchestrationError,
    run_orchestrated,
)


def _finding(
    fid: str, start: int, end: int, sev: Severity, cat: Category = Category.BUG
) -> Finding:
    return Finding(id=fid, file="app/calc.py", start_line=start, end_line=end, category=cat,
                   severity=sev, title=f"t-{fid}", description="d", evidence=[f"ev-{fid}"],
                   confidence=0.6, sources=[FindingSource.AST])  # fmt: skip


def _result(agent: str, findings: list[Finding]) -> ReviewResult:
    now = datetime.now(UTC)
    return ReviewResult(
        agent=agent,
        findings=findings,
        metadata=RunMetadata(agent=agent, provider="none", started_at=now, finished_at=now),
        stats={"review_status": "complete"},
    )


class FakeAgent:
    """Stands in for an agent: optional barrier to prove both run at the same time."""

    def __init__(self, name: str, findings: list[Finding], barrier: threading.Barrier | None = None,
                 fail: bool = False) -> None:  # fmt: skip
        self.name, self.findings, self.barrier, self.fail = name, findings, barrier, fail
        self.on_stage: Any = None

    def run(self, request: AgentRequest) -> ReviewResult:
        if self.on_stage:
            self.on_stage("static_analysis", "running")
        if self.barrier is not None:
            # Both agents must reach this point before either continues. If LangGraph ran the
            # nodes one after the other, the first would wait alone and the barrier would break.
            self.barrier.wait()
        if self.fail:
            raise RuntimeError(f"{self.name} crashed")
        if self.on_stage:
            self.on_stage("static_analysis", "completed")
        return _result(self.name, self.findings)


REQ = AgentRequest(snippet="x = 1\n")


def _run(cr: FakeAgent, bd: FakeAgent) -> tuple[ReviewResult, WorkflowRecorder]:
    rec = WorkflowRecorder()
    return run_orchestrated(cr, bd, REQ, rec), rec  # type: ignore[arg-type]


def test_both_agents_run_concurrently_and_aggregator_waits() -> None:
    barrier = threading.Barrier(2, timeout=10)
    cr = FakeAgent("code_review", [_finding("CR-001", 3, 3, Severity.MEDIUM)], barrier)
    bd = FakeAgent("bug_detection", [_finding("BD-001", 3, 4, Severity.HIGH)], barrier)
    result, rec = _run(cr, bd)
    nodes = node_intervals(rec.events)
    assert nodes["code_review"]["status"] == nodes["bug_detection"]["status"] == "completed"
    assert nodes["code_review"]["thread"] != nodes["bug_detection"]["thread"]
    assert overlap_s(nodes["code_review"], nodes["bug_detection"]) > 0
    # The aggregator starts only after both agents have finished.
    agg_start = nodes["aggregate"]["start_s"]
    assert (
        agg_start >= nodes["code_review"]["end_s"] and agg_start >= nodes["bug_detection"]["end_s"]
    )
    assert result.stats["workflow"]["agents_overlap_s"] > 0


def test_merge_keeps_source_agents_and_before_after_trace() -> None:
    cr = FakeAgent("code_review", [_finding("CR-001", 3, 3, Severity.MEDIUM),
                                   _finding("CR-002", 9, 9, Severity.LOW, Category.QUALITY)])  # fmt: skip
    bd = FakeAgent("bug_detection", [_finding("BD-001", 3, 4, Severity.HIGH)])
    result, _ = _run(cr, bd)
    agg, trace = result.stats["aggregation"], result.stats["aggregation_trace"]
    assert agg["findings_in"] == {"code_review": 2, "bug_detection": 1}
    assert (agg["merged"], agg["shared"], agg["total"]) == (1, 1, 2)
    assert len(trace["before"]) == 3 and len(trace["after"]) == 2
    merged = next(a for a in trace["after"] if a["status"] == "merged")
    assert sorted(merged["raised_by"]) == ["bug_detection", "code_review"]
    assert {(m["agent"], m["id"]) for m in merged["members"]} == {
        ("code_review", "CR-001"), ("bug_detection", "BD-001")}  # fmt: skip
    final = next(f for f in result.findings if f.id == merged["id"])
    assert final.severity is Severity.HIGH  # higher severity kept
    assert set(final.evidence) == {"ev-CR-001", "ev-BD-001"}  # evidence combined
    # every input points at the final finding it became
    by_id = {b["id"]: b["final_id"] for b in trace["before"]}
    assert by_id["CR-001"] == by_id["BD-001"] == merged["id"] != by_id["CR-002"]


def test_one_agent_failing_gives_a_partial_result() -> None:
    cr = FakeAgent("code_review", [_finding("CR-001", 3, 3, Severity.MEDIUM)])
    bd = FakeAgent("bug_detection", [], fail=True)
    result, rec = _run(cr, bd)
    assert result.stats["review_status"] == "partial"
    assert result.stats["agent_status"] == {"code_review": "completed", "bug_detection": "failed"}
    assert "bug_detection crashed" in result.stats["agent_errors"]["bug_detection"]
    assert len(result.findings) == 1
    assert node_intervals(rec.events)["bug_detection"]["status"] == "failed"
    assert any("agent failed" in e for e in result.errors)


def test_both_agents_failing_fails_the_run() -> None:
    rec = WorkflowRecorder()
    with pytest.raises(OrchestrationError):
        run_orchestrated(FakeAgent("code_review", [], fail=True),  # type: ignore[arg-type]
                         FakeAgent("bug_detection", [], fail=True), REQ, rec)  # type: ignore[arg-type]  # fmt: skip
    assert [e.status for e in rec.events if e.node == "graph"] == ["running", "failed"]


def test_real_agents_emit_their_stages(settings, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from marl_agents.agents.bug_detection import BugDetectionAgent
    from marl_agents.agents.code_review import CodeReviewAgent
    from marl_agents.llm import MockLLMProvider

    settings.review.mode = "full"
    llm = MockLLMProvider()
    request = AgentRequest(snippet="def ratio(v):\n    return sum(v) / len(v)\n",
                           snippet_filename="calc.py")  # fmt: skip
    rec = WorkflowRecorder()
    result = run_orchestrated(CodeReviewAgent(llm, settings=settings),
                              BugDetectionAgent(llm, settings=settings), request, rec)  # fmt: skip
    assert result.stats["agent_status"] == {
        "code_review": "completed",
        "bug_detection": "completed",
    }
    for node in ("code_review", "bug_detection"):
        stages = [(e.stage, e.status) for e in rec.events if e.node == node and e.stage]
        for stage in ("ingestion", "static_analysis", "llm_review", "validation"):
            assert (stage, "running") in stages and (stage, "completed") in stages, (node, stage)
    assert [e.node for e in rec.events if e.stage is None][-2:] == ["aggregate", "graph"]


def test_combined_stats_feed_the_performance_record(settings) -> None:  # type: ignore[no-untyped-def]
    from marl_agents.agents.bug_detection import BugDetectionAgent
    from marl_agents.agents.code_review import CodeReviewAgent
    from marl_agents.core.performance import from_result
    from marl_agents.core.timing import TimingBreakdown
    from marl_agents.llm import MockLLMProvider

    settings.review.mode = "full"
    llm = MockLLMProvider()
    request = AgentRequest(snippet="def ratio(v):\n    return sum(v) / len(v)\n",
                           snippet_filename="calc.py")  # fmt: skip
    result = run_orchestrated(CodeReviewAgent(llm, settings=settings),
                              BugDetectionAgent(llm, settings=settings), request,
                              WorkflowRecorder())  # fmt: skip
    st, agents = result.stats, result.stats["agents"]
    timing = TimingBreakdown.model_validate(st["timing"])  # reports can add their own time
    assert timing.concurrency == 2
    # wall clock: at least the slower agent, never more than both agents back to back
    totals = [a["timing"]["total_sec"] for a in agents.values()]
    assert max(totals) - 0.05 <= timing.total_sec <= sum(totals) + 0.05
    assert timing.llm_calls == sum(a["timing"]["llm_calls"] for a in agents.values())
    assert st["llm_usage"]["calls"] == sum(a["llm_usage"]["calls"] for a in agents.values())
    assert st["lines_reviewed"] == agents["code_review"]["lines_reviewed"]
    record = from_result(result, "id", "calc.py")
    assert record.total_sec is not None and record.lines_of_code == 2
    assert record.static_analysis_sec is not None and record.llm_calls is not None
