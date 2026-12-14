"""Execution events of one orchestrated review, for the dashboard's live monitor.

Every event is emitted by the code that is actually running: the job runner (request, reports),
the LangGraph node wrappers (node start/finish, with the worker thread) and the agents' own stage
hooks (ingestion, static analysis, RAG index, LLM review, validation). Nothing here is simulated;
a stage that never ran simply has no event.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

EventStatus = Literal["running", "completed", "failed", "skipped"]


class WorkflowEvent(BaseModel):
    seq: int
    at: datetime
    elapsed_s: float = Field(description="Seconds since the recorder was created.")
    node: str = Field(
        description="request | graph | code_review | bug_detection | aggregate | report"
    )
    stage: str | None = Field(default=None, description="Agent stage, e.g. static_analysis.")
    status: EventStatus
    thread: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class WorkflowRecorder:
    """Thread-safe event log. `on_event` is called for every event (e.g. to persist it)."""

    def __init__(self, on_event: Callable[[WorkflowEvent], None] | None = None) -> None:
        self._origin = time.perf_counter()
        self._events: list[WorkflowEvent] = []
        self._lock = threading.Lock()
        self._on_event = on_event

    def emit(
        self,
        node: str,
        status: EventStatus,
        stage: str | None = None,
        **detail: Any,
    ) -> WorkflowEvent:
        with self._lock:
            event = WorkflowEvent(
                seq=len(self._events),
                at=datetime.now(UTC),
                elapsed_s=round(time.perf_counter() - self._origin, 4),
                node=node,
                stage=stage,
                status=status,
                thread=threading.current_thread().name,
                detail=detail,
            )
            self._events.append(event)
        if self._on_event is not None:
            self._on_event(event)
        return event

    def stage_hook(self, node: str) -> Callable[[str, str], None]:
        """An agent's `on_stage` observer that tags its stages with the LangGraph node."""

        def hook(stage: str, status: str) -> None:
            self.emit(node, status, stage=stage)  # type: ignore[arg-type]

        return hook

    @property
    def events(self) -> list[WorkflowEvent]:
        with self._lock:
            return list(self._events)


def node_intervals(events: list[WorkflowEvent]) -> dict[str, dict[str, Any]]:
    """Start/end (seconds) and thread of each LangGraph node, from its node-level events."""
    out: dict[str, dict[str, Any]] = {}
    for e in events:
        if e.stage is not None or e.node in ("request", "graph", "report"):
            continue
        slot = out.setdefault(e.node, {})
        if e.status == "running":
            slot["start_s"], slot["thread"] = e.elapsed_s, e.thread
        else:
            slot["end_s"], slot["status"] = e.elapsed_s, e.status
            if "start_s" in slot:
                slot["duration_s"] = round(e.elapsed_s - slot["start_s"], 4)
    return out


def overlap_s(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Seconds during which both intervals were running (0 if they never overlapped)."""
    if not all(k in x for x in (a, b) for k in ("start_s", "end_s")):
        return 0.0
    both = min(float(a["end_s"]), float(b["end_s"])) - max(float(a["start_s"]), float(b["start_s"]))
    return round(max(0.0, both), 4)
