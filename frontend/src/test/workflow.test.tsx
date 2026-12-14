import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ReviewResult, WorkflowEvent } from "../api/types";
import { AgentPanels, AggregatorPanel, WorkflowMonitor, buildSteps } from "../components/WorkflowPanels";
import { finding } from "./fixtures";

let seq = 0;
const ev = (node: string, status: WorkflowEvent["status"], elapsed: number, stage: string | null = null, thread = "t1"): WorkflowEvent => ({
  seq: seq++,
  at: new Date(1_700_000_000_000 + elapsed * 1000).toISOString(),
  elapsed_s: elapsed,
  node,
  stage,
  status,
  thread,
  detail: {},
});

// A finished static-only run: no RAG / LLM stages ever ran.
const DONE: WorkflowEvent[] = [
  ev("request", "completed", 0),
  ev("graph", "running", 0.1),
  ev("code_review", "running", 0.2, null, "w1"),
  ev("bug_detection", "running", 0.2, null, "w2"),
  ev("code_review", "running", 0.2, "ingestion", "w1"),
  ev("code_review", "completed", 0.5, "ingestion", "w1"),
  ev("code_review", "running", 0.5, "static_analysis", "w1"),
  ev("bug_detection", "running", 0.3, "static_analysis", "w2"),
  ev("bug_detection", "completed", 1.5, "static_analysis", "w2"),
  ev("code_review", "completed", 1.8, "static_analysis", "w1"),
  ev("bug_detection", "completed", 1.6, null, "w2"),
  ev("code_review", "completed", 2.0, null, "w1"),
  ev("aggregate", "running", 2.1),
  ev("aggregate", "completed", 2.2),
  ev("graph", "completed", 2.2),
  ev("report", "running", 2.3),
  ev("report", "completed", 2.6),
];

describe("buildSteps", () => {
  it("derives statuses and durations from events only", () => {
    const s = buildSteps(DONE, "done");
    expect(s.request.state).toBe("completed");
    const [cr, bd] = s.agents;
    expect(cr.head.state).toBe("completed");
    expect(cr.head.durationS).toBeCloseTo(1.8);
    expect(bd.head.thread).toBe("w2");
    expect(cr.stages.find((x) => x.key.endsWith("static_analysis"))!.durationS).toBeCloseTo(1.3);
    // stages without an event after the agent finished were not run in this mode
    expect(cr.stages.find((x) => x.key.endsWith("llm_review"))!.state).toBe("not_run");
    expect(s.report.state).toBe("completed");
  });

  it("shows pending and running before events arrive, interrupted after a failed job", () => {
    const live = DONE.slice(0, 7);
    const s = buildSteps(live, "running");
    expect(s.agents[0].head.state).toBe("running");
    expect(s.aggregate.state).toBe("pending");
    expect(s.agents[1].stages.find((x) => x.key.endsWith("llm_review"))!.state).toBe("pending");
    const failed = buildSteps([...live, ev("bug_detection", "failed", 1.0, null, "w2")], "failed");
    expect(failed.agents[1].head.state).toBe("failed");
    expect(failed.agents[1].stages.find((x) => x.key.endsWith("llm_review"))!.state).toBe("not_reached");
    expect(failed.agents[0].head.state).toBe("interrupted");
  });
});

describe("WorkflowMonitor", () => {
  it("renders the timeline overlap measured from the node events", () => {
    render(<WorkflowMonitor events={DONE} status="done" now={Date.now()} />);
    expect(screen.getByText("LangGraph execution monitor")).toBeInTheDocument();
    expect(screen.getByTestId("overlap")).toHaveTextContent("Agents overlapped for 1.40s on threads w1 and w2");
  });
});

const RESULT: ReviewResult = {
  agent: "orchestrator",
  findings: [
    finding({ id: "AG-001", title: "Possible None dereference", severity: "high", evidence: ["x.y", "x.y()"] }),
    finding({ id: "AG-002", title: "Long function", severity: "low", category: "quality" }),
  ],
  rejected_findings: 0,
  errors: [],
  metadata: { agent: "orchestrator", provider: "none", model: null, temperature: null, prompt_versions: {}, rag_enabled: false, started_at: "", finished_at: null },
  files_analyzed: 1,
  lines_analyzed: 10,
  stats: {
    aggregation: { agents: ["code_review", "bug_detection"], findings_in: { code_review: 2, bug_detection: 1 }, unique: { code_review: 1, bug_detection: 0 }, shared: 1, merged: 1, total: 2 },
    aggregation_trace: {
      before: [
        { agent: "code_review", id: "CR-001", file: "a.py", start_line: 3, end_line: 3, category: "bug", severity: "medium", confidence: 0.6, title: "None use", final_id: "AG-001" },
        { agent: "code_review", id: "CR-002", file: "a.py", start_line: 9, end_line: 20, category: "quality", severity: "low", confidence: 0.6, title: "Long function", final_id: "AG-002" },
        { agent: "bug_detection", id: "BD-001", file: "a.py", start_line: 3, end_line: 4, category: "bug", severity: "high", confidence: 0.7, title: "Possible None dereference", final_id: "AG-001" },
      ],
      after: [
        { id: "AG-001", raised_by: ["bug_detection", "code_review"], members: [{ agent: "bug_detection", id: "BD-001" }, { agent: "code_review", id: "CR-001" }], status: "merged" },
        { id: "AG-002", raised_by: ["code_review"], members: [{ agent: "code_review", id: "CR-002" }], status: "unique" },
      ],
    },
    agent_status: { code_review: "completed", bug_detection: "failed" },
    agent_errors: { bug_detection: "RuntimeError: boom" },
    workflow: { nodes: { code_review: { duration_s: 1.8 } }, agents_overlap_s: 1.4 },
  },
};

describe("AggregatorPanel", () => {
  it("shows the counts and which agents reported each merged finding", () => {
    render(<AggregatorPanel result={RESULT} />);
    expect(screen.getByText("Total before aggregation").nextSibling).toHaveTextContent("3");
    expect(screen.getByText("Findings merged away").nextSibling).toHaveTextContent("1");
    expect(screen.getByText("Final unique findings").nextSibling).toHaveTextContent("2");
    const merged = screen.getAllByTestId("agg-finding")[0];
    expect(within(merged).getByText("Merged")).toBeInTheDocument();
    expect(within(merged).getByText("Bug Detection Agent + Code Review Agent")).toBeInTheDocument();
    expect(within(merged).getByText("BD-001 (Bug Detection Agent), CR-001 (Code Review Agent)")).toBeInTheDocument();
  });
});

describe("AgentPanels", () => {
  it("shows per-agent counts, time and a failed agent's error", () => {
    render(<AgentPanels result={RESULT} />);
    expect(screen.getByText("1.80s")).toBeInTheDocument();
    expect(screen.getByText("Agent failed: RuntimeError: boom")).toBeInTheDocument();
  });
});
