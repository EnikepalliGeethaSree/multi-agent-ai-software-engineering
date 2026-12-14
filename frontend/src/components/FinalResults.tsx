import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { FinalResults, FinalSection } from "../api/types";
import { HBarChart } from "./HBarChart";
import { Card } from "./ui";

// Only the reported results (paper Tables IV-IX, presentation slides 22-26). Every value comes from
// GET /api/evaluation/final, which reads the named saved runs. Nothing here is typed in.

const AGENT_LABEL: Record<string, string> = {
  code_review: "Code Review Agent",
  bug_detection: "Bug Detection Agent",
  orchestrated: "Both (LangGraph + aggregator)",
};

const f2 = (x: unknown) => (typeof x === "number" ? x.toFixed(2) : "–");
const f3 = (x: unknown) => (typeof x === "number" ? x.toFixed(3) : "–");
const pc = (x: unknown) => (typeof x === "number" ? `${(x * 100).toFixed(1)}%` : "–");

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-ink-3">
          <tr>
            {head.map((h, i) => (
              <th key={h} className={`py-1.5 pr-4 font-medium ${i ? "text-right" : ""}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j} className={`py-1.5 pr-4 ${j ? "tabular text-right text-ink" : "text-ink-2"}`}>
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Sources({ runs }: { runs?: string[] }) {
  if (!runs?.length) return null;
  const unique = [...new Set(runs)];
  return (
    <details className="mt-3 text-xs text-ink-3">
      <summary className="cursor-pointer">Source runs ({unique.length})</summary>
      <ul className="mt-1 space-y-0.5 font-mono">
        {unique.map((r) => (
          <li key={r}>
            <Link to={`/evaluation/${encodeURIComponent(r)}`} className="hover:underline">
              {r}
            </Link>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Takeaway({ children }: { children: ReactNode }) {
  return <p className="mt-3 rounded-lg bg-accent-wash px-3 py-2 text-sm text-ink">{children}</p>;
}

type Row = Record<string, any>;

function CodeReviewer({ s }: { s: FinalSection }) {
  const rows = s.rows as Row[];
  const label = (r: Row) => `${r.config} · ${r.label}`;
  return (
    <Card title={`1. ${s.title}`}>
      <div className="grid gap-3 lg:grid-cols-2">
        <HBarChart
          title="Comment chrF (higher is better)"
          data={rows.map((r) => ({ key: r.config, label: label(r), value: r.chrf }))}
          valueLabel="chrF"
          format={(v) => v.toFixed(2)}
          labelWidth={150}
        />
        <HBarChart
          title="Coverage (share of samples with a comment)"
          data={rows.map((r) => ({ key: r.config, label: label(r), value: r.coverage }))}
          valueLabel="Coverage"
          format={(v) => v.toFixed(3)}
          labelWidth={150}
        />
      </div>
      <div className="mt-3">
        <Table
          head={["Configuration", "BLEU-4", "ROUGE-L", "chrF", "Coverage"]}
          rows={rows.map((r) => [label(r), f2(r.bleu4), f2(r.rouge_l), f2(r.chrf), f3(r.coverage)])}
        />
      </div>
      <p className="mt-3 text-xs font-medium text-ink-2">Paired bootstrap, 1,000 resamples, seed 42 (chrF)</p>
      <ul className="mt-1 space-y-0.5 text-xs text-ink-2">
        {(s.bootstrap as Row[]).map((b) => (
          <li key={b.pair}>
            <span className="text-ink">{b.pair}:</span> {b.chrf}
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs font-medium text-ink-2">Planted repository ({String(s.planted_issues)} issues, 3 runs each): issue recall</p>
      <p className="tabular mt-1 text-sm text-ink">
        {(s.planted as Row[]).map((p) => `${p.config} ${f3(p.recall_mean)}`).join(" · ")}
      </p>
      <Takeaway>
        Every LLM configuration beats static rules (B, C and D minus A above). Adding RAG gave no significant gain: D vs
        C and D vs B are not significant, and B (LLM only) scored highest.
      </Takeaway>
      <Sources runs={s.sources} />
    </Card>
  );
}

function BugsInPy({ s }: { s: FinalSection }) {
  const splits = s.splits as Record<string, Row[]>;
  return (
    <Card title={`2. ${s.title}`}>
      {(["dev", "test"] as const).map((split) => (
        <div key={split} className="mb-4">
          <p className="mb-1 text-xs font-medium text-ink-2">{split === "dev" ? "Development split" : "Test split (run once)"}</p>
          <Table
            head={["Configuration", "Top-1", "Top-3", "Top-5", "MRR", "Detection P", "R", "F1", "Told apart", "FP / bug"]}
            rows={(splits[split] ?? []).map((r) => [
              `${r.config} · ${r.label}`,
              f2(r.top_1),
              f2(r.top_3),
              f2(r.top_5),
              f3(r.mrr),
              f3(r.precision),
              f3(r.recall),
              f3(r.f1),
              `${r.told_apart}/${r.bugs}`,
              f2(r.false_positives_per_bug),
            ])}
          />
        </div>
      ))}
      <Takeaway>
        The LLM raises localisation Top-1 and detection F1 over rules. With 20 bugs per split the gaps between B, C and D
        are small and not statistically significant.
      </Takeaway>
      <Sources runs={s.sources} />
    </Card>
  );
}

function Ochiai({ s }: { s: FinalSection }) {
  const splits = s.splits as Record<string, { bugs: number; of: number; rows: Row[] }>;
  return (
    <Card title={`3. ${s.title}`}>
      <div className="grid gap-4 lg:grid-cols-2">
        {(["dev", "test"] as const).map((split) => (
          <div key={split}>
            <p className="mb-1 text-xs font-medium text-ink-2">
              {split === "dev" ? "Development" : "Test"}: {splits[split].bugs} of {splits[split].of} bugs reproducible
            </p>
            <Table
              head={["Method", "Top-1", "Top-5", "MRR", "McNemar p (Top-1)"]}
              rows={splits[split].rows.map((r) => [
                r.label ? `${r.method} · ${r.label}` : r.method,
                f2(r.top1),
                f2(r.top5),
                f3(r.mrr),
                r.p_vs_ochiai == null ? "–" : f3(r.p_vs_ochiai),
              ])}
            />
          </div>
        ))}
      </div>
      <Takeaway>
        No Top-1 difference is significant. Ochiai is stronger on Top-5 and MRR: it executes passing and failing tests,
        while the agent only reads the failing test. The two are complementary.
      </Takeaway>
      <Sources runs={s.sources} />
    </Card>
  );
}

function Retrieval({ s }: { s: FinalSection }) {
  const rows = s.rows as Row[];
  return (
    <Card title={`4. ${s.title}`}>
      <p className="mb-2 text-xs text-ink-3">
        {String(s.queries)} queries over {String(s.chunks)} chunks. Relevant = {String(s.relevance)}.
      </p>
      <Table
        head={["Retriever", "Recall@10", "Precision@10", "MRR", "nDCG@10"]}
        rows={rows.map((r) => [r.method, f3(r.recall10), f3(r.precision10), f3(r.mrr), f3(r.ndcg10)])}
      />
      <Takeaway>The hashing embedder used by the system ranks best on every metric; all retrievers far exceed random.</Takeaway>
      <Sources runs={s.sources} />
    </Card>
  );
}

function Validation({ evidence, fixes, integrated }: { evidence?: FinalSection; fixes?: FinalSection; integrated?: FinalSection }) {
  const fx = fixes?.available ? (fixes.by_source as Record<string, Record<string, number>>) : null;
  const agg = integrated?.available ? (integrated.aggregation as Row | null) : null;
  return (
    <Card title="5. Evidence, fix and integrated-run validation">
      <div className="grid gap-4 lg:grid-cols-3">
        {evidence?.available && (
          <div>
            <p className="mb-1 text-xs font-medium text-ink-2">LLM findings rejected as unsupported</p>
            <Table
              head={["Config", "Rejected", "Rate"]}
              rows={(evidence.rows as Row[]).map((r) => [r.config, `${r.evidence_rejected}/${r.raw}`, pc(r.rate)])}
            />
          </div>
        )}
        {fx && (
          <div>
            <p className="mb-1 text-xs font-medium text-ink-2">{String(fixes!.total)} fixes tested with each repo's own tests</p>
            <Table
              head={["Fix source", "Regression", "No regression", "Inconclusive"]}
              rows={Object.entries(fx).map(([k, v]) => [k === "ruff" ? "Ruff autofix" : "LLM patch", v.regression, v.no_regression, v.inconclusive])}
            />
            <p className="mt-1 text-xs text-ink-3">
              Inconclusive: {(fixes!.repos as Row[]).filter((r) => !r.baseline_valid).map((r) => r.repo).join(", ")} (its test
              suite could not run before any fix).
            </p>
          </div>
        )}
        {integrated?.available && (
          <div>
            <p className="mb-1 text-xs font-medium text-ink-2">Planted repository, configuration D</p>
            <Table
              head={["Run", "Recall", "Precision", "Seconds"]}
              rows={(integrated.rows as Row[])
                .filter((r) => r.config === "D")
                .map((r) => [AGENT_LABEL[r.agent] ?? r.agent, f3(r.recall), f3(r.precision), f2(r.seconds)])}
            />
            {agg && (
              <p className="mt-1 text-xs text-ink-3">
                Aggregator: {agg.findings_in.code_review} + {agg.findings_in.bug_detection} findings in, {agg.shared} shared,{" "}
                {agg.total} out.
              </p>
            )}
          </div>
        )}
      </div>
      <Takeaway>
        Evidence checks remove few claims, but “safe” static autofixes still need test-based verification
        {fx ? `: ${fx.ruff?.regression ?? 0} Ruff fixes caused a regression.` : "."}
      </Takeaway>
      <Sources runs={[...(evidence?.sources ?? []), ...(fixes?.sources ?? []), ...(integrated?.sources ?? [])]} />
    </Card>
  );
}

export function FinalResultsView({ data }: { data: FinalResults }) {
  const by = Object.fromEntries(data.sections.map((s) => [s.id, s]));
  const missing = data.sections.filter((s) => !s.available);
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink-2">
        {data.model}. Configurations:{" "}
        {Object.entries(data.configs)
          .map(([k, v]) => `${k} = ${v}`)
          .join(", ")}
        .
      </p>
      {missing.length > 0 && (
        <p className="rounded-lg border border-line px-3 py-2 text-xs text-ink-3">
          Not shown (source run not on this machine): {missing.map((s) => `${s.id} (${s.missing})`).join("; ")}
        </p>
      )}
      {by.codereviewer?.available && <CodeReviewer s={by.codereviewer} />}
      {by.bugsinpy?.available && <BugsInPy s={by.bugsinpy} />}
      {by.ochiai?.available && <Ochiai s={by.ochiai} />}
      {by.retrieval?.available && <Retrieval s={by.retrieval} />}
      {(by.evidence?.available || by.fixes?.available || by.integrated?.available) && (
        <Validation evidence={by.evidence} fixes={by.fixes} integrated={by.integrated} />
      )}
    </div>
  );
}
