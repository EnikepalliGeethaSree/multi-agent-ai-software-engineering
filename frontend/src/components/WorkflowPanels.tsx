import type {
  AggregationSummary,
  Finding,
  JobStatus,
  LocalizationResult,
  NodeInterval,
  ReviewResult,
  Severity,
  TraceInput,
  TraceOutput,
  WorkflowEvent,
  WorkflowStatus,
} from "../api/types";
import { SEVERITIES } from "../api/types";
import { CATEGORY_LABEL, SEVERITY_LABEL, location } from "../lib/format";
import { SuspectsPanel } from "./SuspectsPanel";
import { Card, Expandable, SeverityBadge, Spinner, StatusIcon } from "./ui";

// Everything on this page is derived from real backend events and the saved result.
// A stage without an event is shown as pending (or "not run" once its agent has finished).

export const AGENT_LABEL: Record<string, string> = {
  code_review: "Code Review Agent",
  bug_detection: "Bug Detection Agent",
};

const STAGE_LABEL: Record<string, string> = {
  ingestion: "Repository ingestion + AST parsing",
  fault_localization: "Fault localisation (failing test)",
  static_analysis: "Static analysis",
  rag_index: "RAG index (chunk, embed, store)",
  llm_review: "LLM review (RAG retrieval per unit)",
  validation: "Validation, dedup, severity, confidence",
  fixes: "Suggested fixes (re-analysed)",
};
const STAGE_ORDER = ["ingestion", "fault_localization", "static_analysis", "rag_index", "llm_review", "validation", "fixes"];

export type StepState = "pending" | WorkflowStatus | "not_run" | "not_reached" | "interrupted";

export interface Step {
  key: string;
  label: string;
  state: StepState;
  startAt: string | null;
  durationS: number | null;
  thread: string | null;
  detail: Record<string, unknown>;
}

function stepOf(events: WorkflowEvent[], node: string, stage: string | null, label: string, jobDone: boolean): Step {
  const mine = events.filter((e) => e.node === node && e.stage === stage);
  const start = mine.find((e) => e.status === "running");
  const end = [...mine].reverse().find((e) => e.status !== "running");
  let state: StepState = end?.status ?? (start ? "running" : "pending");
  if (state === "running" && jobDone) state = "interrupted";
  const durationS = start && end ? Math.max(0, end.elapsed_s - start.elapsed_s) : null;
  return {
    key: `${node}:${stage ?? ""}`,
    label,
    state,
    startAt: start?.at ?? end?.at ?? null,
    durationS,
    thread: start?.thread ?? end?.thread ?? null,
    detail: { ...(start?.detail ?? {}), ...(end?.detail ?? {}) },
  };
}

/** The workflow as steps: top-level nodes plus each agent's own stages. Pure, for testing. */
export function buildSteps(events: WorkflowEvent[], jobStatus: JobStatus) {
  const jobDone = jobStatus === "done" || jobStatus === "failed";
  const top = (node: string, label: string) => stepOf(events, node, null, label, jobDone);
  const agent = (node: string) => {
    const head = top(node, AGENT_LABEL[node]);
    const seen = new Set(events.filter((e) => e.node === node && e.stage).map((e) => e.stage as string));
    const stages = STAGE_ORDER.filter((s) => s !== "fault_localization" || seen.has(s)).map((s) => {
      const st = stepOf(events, node, s, STAGE_LABEL[s], jobDone);
      // The agent finished without this stage: the mode skipped it (e.g. no RAG in static-only).
      if (st.state === "pending" && head.state === "completed") st.state = "not_run";
      // The agent crashed before this stage: it was never reached.
      if (st.state === "pending" && (head.state === "failed" || head.state === "interrupted")) st.state = "not_reached";
      return st;
    });
    return { head, stages };
  };
  return {
    request: top("request", "Request received"),
    graph: top("graph", "LangGraph execution"),
    agents: [agent("code_review"), agent("bug_detection")],
    aggregate: top("aggregate", "Result Aggregator"),
    report: top("report", "Final report generated"),
  };
}

const STATE_TEXT: Record<StepState, string> = {
  pending: "Pending",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  skipped: "Skipped",
  not_run: "Not run in this mode",
  not_reached: "Not reached (agent failed)",
  interrupted: "Interrupted",
};

export function StateBadge({ state }: { state: StepState }) {
  const icon =
    state === "completed" ? "good" : state === "failed" || state === "interrupted" ? "critical" : "info";
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-medium text-ink">
      {state === "running" ? <Spinner className="size-3.5 text-accent" /> : <StatusIcon kind={icon} />}
      <span className={state === "pending" || state === "not_run" || state === "not_reached" ? "text-ink-3" : ""}>{STATE_TEXT[state]}</span>
    </span>
  );
}

function secs(step: Step, now: number): string {
  if (step.durationS != null) return `${step.durationS.toFixed(2)}s`;
  if (step.state === "running" && step.startAt) return `${Math.max(0, (now - new Date(step.startAt).getTime()) / 1000).toFixed(0)}s…`;
  return "–";
}

function StepRow({ step, now, indent = false, n }: { step: Step; now: number; indent?: boolean; n?: number }) {
  return (
    <li className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-1.5 ${indent ? "pl-6" : ""}`}>
      <span className={`min-w-0 text-sm ${indent ? "text-ink-2" : "font-medium text-ink"}`}>
        {n != null && <span className="tabular mr-2 text-ink-3">{n}</span>}
        {step.label}
      </span>
      <span className="flex items-center gap-4">
        <span className="tabular w-16 text-right text-xs text-ink-3">{secs(step, now)}</span>
        <span className="w-36">
          <StateBadge state={step.state} />
        </span>
      </span>
    </li>
  );
}

/** Node timeline on one time axis: overlapping bars = the agents really ran at the same time. */
function Timeline({ events }: { events: WorkflowEvent[] }) {
  const nodes = ["code_review", "bug_detection", "aggregate"];
  const spans = nodes.map((node) => {
    const s = events.find((e) => e.node === node && !e.stage && e.status === "running");
    const e = [...events].reverse().find((x) => x.node === node && !x.stage && x.status !== "running");
    return { node, start: s?.elapsed_s, end: e?.elapsed_s, status: e?.status, thread: s?.thread };
  });
  const last = Math.max(0.001, ...events.map((e) => e.elapsed_s));
  const first = Math.min(...spans.filter((s) => s.start != null).map((s) => s.start as number), last);
  const range = Math.max(0.001, last - first);
  const cr = spans[0];
  const bd = spans[1];
  const overlap =
    cr.start != null && cr.end != null && bd.start != null && bd.end != null
      ? Math.max(0, Math.min(cr.end, bd.end) - Math.max(cr.start, bd.start))
      : null;
  return (
    <div className="mt-4">
      <p className="mb-2 text-xs font-medium text-ink-2">Node timeline (measured start and end of each LangGraph node)</p>
      <div className="space-y-1.5">
        {spans.map((s) => {
          const left = s.start == null ? 0 : ((s.start - first) / range) * 100;
          const right = s.end ?? last;
          const width = s.start == null ? 0 : Math.max(0.8, ((right - s.start) / range) * 100);
          return (
            <div key={s.node} className="grid grid-cols-[9rem_1fr] items-center gap-2 text-xs">
              <span className="truncate text-ink-2">{AGENT_LABEL[s.node] ?? "Result Aggregator"}</span>
              <div className="relative h-4 rounded bg-surface-2" title={s.thread ? `thread ${s.thread}` : undefined}>
                {s.start != null && (
                  <div
                    className={`absolute top-0 h-4 rounded ${s.status === "failed" ? "bg-[var(--status-critical)]" : "bg-accent"} ${s.end == null ? "opacity-60" : ""}`}
                    style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }}
                  />
                )}
              </div>
            </div>
          );
        })}
      </div>
      {overlap != null && (
        <p className="mt-2 text-xs text-ink-3" data-testid="overlap">
          Agents overlapped for {overlap.toFixed(2)}s on threads {cr.thread ?? "?"} and {bd.thread ?? "?"}.
        </p>
      )}
    </div>
  );
}

export function WorkflowMonitor({ events, status, now }: { events: WorkflowEvent[]; status: JobStatus; now: number }) {
  const s = buildSteps(events, status);
  return (
    <Card title="LangGraph execution monitor">
      <ol className="divide-y divide-line">
        <StepRow step={s.request} now={now} n={1} />
        <StepRow step={s.graph} now={now} n={2} />
        <li className="py-1.5">
          <p className="text-xs text-ink-3">
            3 · Parallel branch: both agent nodes start from the same LangGraph step. Ingestion, static analysis and RAG
            run inside each agent node (each agent has its own pipeline).
          </p>
          <div className="mt-1 grid gap-x-6 lg:grid-cols-2">
            {s.agents.map((a) => (
              <ol key={a.head.key} className="divide-y divide-line">
                <StepRow step={a.head} now={now} />
                {a.stages.map((st) => (
                  <StepRow key={st.key} step={st} now={now} indent />
                ))}
              </ol>
            ))}
          </div>
        </li>
        <StepRow step={s.aggregate} now={now} n={4} />
        <StepRow step={s.report} now={now} n={5} />
      </ol>
      <Timeline events={events} />
    </Card>
  );
}

// ---- agent result panels ------------------------------------------------------------------------

function countBy<T extends string>(items: { [k: string]: unknown }[], key: string): Record<T, number> {
  const out = {} as Record<T, number>;
  for (const it of items) out[it[key] as T] = (out[it[key] as T] ?? 0) + 1;
  return out;
}

function SeverityRow({ counts }: { counts: Partial<Record<Severity, number>> }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      {SEVERITIES.map((sev) => (
        <span key={sev} className="inline-flex items-center gap-1.5 text-xs">
          <SeverityBadge severity={sev} />
          <span className="tabular text-ink">{counts[sev] ?? 0}</span>
        </span>
      ))}
    </div>
  );
}

export function AgentPanels({ result }: { result: ReviewResult }) {
  const st = result.stats as Record<string, any>;
  const before = (st.aggregation_trace?.before ?? []) as TraceInput[];
  const nodes = (st.workflow?.nodes ?? {}) as Record<string, NodeInterval>;
  const status = (st.agent_status ?? {}) as Record<string, string>;
  const errors = (st.agent_errors ?? {}) as Record<string, string>;
  const loc = result.artifacts?.localization as LocalizationResult | undefined;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {["code_review", "bug_detection"].map((agent) => {
        const mine = before.filter((b) => b.agent === agent);
        const cats = Object.entries(countBy<string>(mine as never, "category")).sort((a, b) => b[1] - a[1]);
        const failed = status[agent] === "failed";
        return (
          <Card key={agent} title={AGENT_LABEL[agent]} action={<StateBadge state={failed ? "failed" : (status[agent] as StepState) ?? "pending"} />}>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-ink-3">Execution time</dt>
              <dd className="tabular text-ink">{nodes[agent]?.duration_s != null ? `${nodes[agent].duration_s!.toFixed(2)}s` : "–"}</dd>
              <dt className="text-ink-3">{agent === "bug_detection" ? "Bugs detected" : "Findings"}</dt>
              <dd className="tabular text-ink">{failed ? "–" : mine.length}</dd>
              <dt className="text-ink-3">By severity</dt>
              <dd>{failed ? "–" : <SeverityRow counts={countBy<Severity>(mine as never, "severity")} />}</dd>
              <dt className="text-ink-3">Categories</dt>
              <dd className="text-ink">
                {cats.length ? cats.map(([c, n]) => `${CATEGORY_LABEL[c as keyof typeof CATEGORY_LABEL] ?? c} ${n}`).join(" · ") : "–"}
              </dd>
            </dl>
            {failed && <p className="mt-3 text-sm text-critical">Agent failed: {errors[agent]}</p>}
            {agent === "bug_detection" && !failed && (
              <p className="mt-3 text-xs text-ink-3">
                {loc ? "Fault localisation results are shown below." : "Fault localisation: no failing test was given, so none was run."}
              </p>
            )}
          </Card>
        );
      })}
      {loc && (
        <div className="lg:col-span-2">
          <SuspectsPanel found={loc} />
        </div>
      )}
    </div>
  );
}

// ---- aggregator ---------------------------------------------------------------------------------

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-lg border border-line p-3">
      <p className="text-xs text-ink-3">{label}</p>
      <p className="tabular mt-1 text-lg font-semibold text-ink">{value}</p>
    </div>
  );
}

export function AggregatorPanel({ result }: { result: ReviewResult }) {
  const st = result.stats as Record<string, any>;
  const agg = st.aggregation as AggregationSummary | undefined;
  const trace = st.aggregation_trace as { before: TraceInput[]; after: TraceOutput[] } | undefined;
  if (!agg || !trace) return null;
  const totalIn = Object.values(agg.findings_in).reduce((a, b) => a + b, 0);
  const groups = trace.after.filter((a) => a.status === "merged").length;
  const byId = new Map<string, Finding>(result.findings.map((f) => [f.id, f]));
  const sevCounts = countBy<Severity>(result.findings as never, "severity");
  return (
    <Card title="Result Aggregator">
      <p className="mb-3 text-xs text-ink-3">
        Rule: two findings are the same issue when they are in the same file, their line ranges overlap and they have
        the same category. The merged finding keeps the higher severity and confidence and combines evidence and source
        agents.
      </p>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label="Code Review findings" value={agg.findings_in.code_review ?? "–"} />
        <Stat label="Bug Detection findings" value={agg.findings_in.bug_detection ?? "–"} />
        <Stat label="Total before aggregation" value={totalIn} />
        <Stat label="Duplicate groups found" value={groups} />
        <Stat label="Findings merged away" value={agg.merged} />
        <Stat label="Final unique findings" value={agg.total} />
      </div>
      <p className="mt-2 text-xs text-ink-3">
        Reported by both agents: {agg.shared} · only Code Review: {agg.unique.code_review ?? 0} · only Bug Detection:{" "}
        {agg.unique.bug_detection ?? 0}
      </p>
      <div className="mt-3">
        <p className="mb-1 text-xs font-medium text-ink-2">Final severity distribution</p>
        <SeverityRow counts={sevCounts} />
      </div>

      <div className="mt-4 space-y-2">
        <Expandable title="Final findings after aggregation" count={trace.after.length}>
          <ul className="divide-y divide-line">
            {trace.after.map((a) => {
              const f = byId.get(a.id);
              if (!f) return null;
              return (
                <li key={a.id} className="py-2" data-testid="agg-finding">
                  <details>
                    <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="tabular text-ink-3">{a.id}</span>
                      <span className="font-medium text-ink">{f.title}</span>
                      <SeverityBadge severity={f.severity} />
                      <span className={`rounded px-1.5 py-0.5 ${a.status === "merged" ? "bg-accent-wash text-accent-ink" : "bg-surface-2 text-ink-2"}`}>
                        {a.status === "merged" ? "Merged" : "Unique"}
                      </span>
                    </summary>
                    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                      <dt className="text-ink-3">Reported by</dt>
                      <dd className="text-ink">{a.raised_by.map((r) => AGENT_LABEL[r] ?? r).join(" + ")}</dd>
                      <dt className="text-ink-3">Location</dt>
                      <dd className="font-mono text-ink">{location(f.file, f.start_line, f.end_line)}</dd>
                      <dt className="text-ink-3">Category</dt>
                      <dd className="text-ink">{CATEGORY_LABEL[f.category] ?? f.category}</dd>
                      <dt className="text-ink-3">Merged from</dt>
                      <dd className="text-ink">{a.members.map((m) => `${m.id} (${AGENT_LABEL[m.agent] ?? m.agent})`).join(", ")}</dd>
                      <dt className="text-ink-3">Description</dt>
                      <dd className="text-ink-2">{f.description}</dd>
                      <dt className="text-ink-3">Evidence</dt>
                      <dd>
                        {f.evidence.map((ev, i) => (
                          <pre key={i} className="mb-1 overflow-x-auto rounded bg-code p-1.5 font-mono text-ink-2">
                            {ev}
                          </pre>
                        ))}
                      </dd>
                    </dl>
                  </details>
                </li>
              );
            })}
          </ul>
        </Expandable>
        <Expandable title="Findings before aggregation (each agent's own output)" count={trace.before.length}>
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead className="text-ink-3">
                <tr>
                  <th className="py-1 pr-3 font-medium">Agent</th>
                  <th className="py-1 pr-3 font-medium">ID</th>
                  <th className="py-1 pr-3 font-medium">Finding</th>
                  <th className="py-1 pr-3 font-medium">Location</th>
                  <th className="py-1 pr-3 font-medium">Category</th>
                  <th className="py-1 pr-3 font-medium">Severity</th>
                  <th className="py-1 font-medium">Became</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {trace.before.map((b) => {
                  const merged = trace.after.find((a) => a.id === b.final_id)?.status === "merged";
                  return (
                    <tr key={`${b.agent}:${b.id}`}>
                      <td className="py-1 pr-3 text-ink-2">{AGENT_LABEL[b.agent] ?? b.agent}</td>
                      <td className="tabular py-1 pr-3 text-ink-3">{b.id}</td>
                      <td className="py-1 pr-3 text-ink">{b.title}</td>
                      <td className="py-1 pr-3 font-mono text-ink-2">{location(b.file, b.start_line, b.end_line)}</td>
                      <td className="py-1 pr-3 text-ink-2">{CATEGORY_LABEL[b.category] ?? b.category}</td>
                      <td className="py-1 pr-3">{SEVERITY_LABEL[b.severity]}</td>
                      <td className="tabular py-1 text-ink">
                        {b.final_id ?? "–"}
                        {merged && <span className="ml-1 text-accent-ink">(merged)</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Expandable>
      </div>
    </Card>
  );
}
