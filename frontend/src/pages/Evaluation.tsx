import Markdown from "react-markdown";
import { Link, useParams } from "react-router-dom";
import remarkGfm from "remark-gfm";
import { api } from "../api/client";
import { ConfigFlags } from "../components/ComparisonTable";
import { FinalResultsView } from "../components/FinalResults";
import { Card, Chip, ErrorBanner, Spinner } from "../components/ui";
import { dateTime } from "../lib/format";
import { useApi } from "../lib/hooks";

/** Only the reported results (paper and presentation), read from their saved runs. */
export function EvaluationList() {
  const final = useApi(() => api.evaluationFinal(), []);
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-ink">Evaluation</h1>
        <p className="mt-1 max-w-3xl text-sm text-ink-2">
          The final results of the Code Review and Bug Detection agents, as reported in the paper and presentation. Each
          number is read from its saved run; open “Source runs” under a section to check it.
        </p>
      </div>
      {final.error && <ErrorBanner title="Could not load the results" message={final.error} />}
      {final.loading && !final.data && (
        <div className="flex items-center gap-2 text-sm text-ink-2">
          <Spinner /> Loading results…
        </div>
      )}
      {final.data && <FinalResultsView data={final.data} />}
    </div>
  );
}

export function EvaluationDetail() {
  const { name = "" } = useParams();
  const { data, error, loading } = useApi(() => api.getExperiment(name), [name]);
  if (loading && !data) {
    return (
      <div className="flex items-center gap-2 text-sm text-ink-2">
        <Spinner /> Loading…
      </div>
    );
  }
  if (error || !data) return <ErrorBanner title="Run not found" message={error ?? name} />;
  const meta = data.meta as Record<string, unknown>;
  const exp = (meta.experiment ?? null) as Record<string, unknown> | null;
  return (
    <div className="space-y-4">
      <p className="text-xs text-ink-3">
        <Link to="/evaluation" className="hover:underline">
          Evaluation
        </Link>{" "}
        / {data.name}
      </p>
      <div className="flex flex-wrap gap-1.5">
        {typeof meta.llm_model === "string" && <Chip>{meta.llm_model}</Chip>}
        {typeof meta.git_commit === "string" && <Chip>commit {meta.git_commit.slice(0, 12)}</Chip>}
        {typeof meta.started_at === "string" && <Chip>{dateTime(meta.started_at)}</Chip>}
        {typeof meta.errors === "number" && <Chip>{meta.errors} failed samples</Chip>}
      </div>
      {exp && <ExperimentCard exp={exp} />}
      <Card>
        <div className="markdown text-sm text-ink [&_code]:font-mono [&_h1]:mb-3 [&_h1]:text-lg [&_h1]:font-semibold [&_h2]:mb-2 [&_h2]:mt-5 [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_p]:my-2 [&_p]:text-ink-2 [&_table]:my-3 [&_table]:w-full [&_td]:border-b [&_td]:border-line [&_td]:px-2 [&_td]:py-1.5 [&_td]:tabular-nums [&_th]:border-b [&_th]:border-line [&_th]:px-2 [&_th]:py-1.5 [&_th]:text-left [&_th]:text-xs [&_th]:font-medium [&_th]:text-ink-3">
          <Markdown remarkPlugins={[remarkGfm]}>{data.summary_md || "_No summary saved for this run._"}</Markdown>
        </div>
      </Card>
      <details className="rounded-xl border border-line bg-surface p-4 text-sm">
        <summary className="cursor-pointer text-ink-2">Raw metrics.json</summary>
        <pre className="mt-3 max-h-[480px] overflow-auto rounded-lg bg-code p-3 font-mono text-xs text-ink-2">
          {JSON.stringify(data.metrics, null, 2)}
        </pre>
      </details>
    </div>
  );
}

function ExperimentCard({ exp }: { exp: Record<string, unknown> }) {
  const c = exp.configuration as
    | { label: string; static: boolean; llm: boolean; rag: boolean; key: string; letter: string | null; mode: string }
    | undefined;
  const llm = exp.llm as Record<string, unknown> | null;
  const rag = exp.rag as Record<string, unknown> | null;
  const items: [string, unknown][] = [
    ["Benchmark", exp.benchmark],
    ["Dataset", exp.dataset],
    ["Split", exp.split],
    ["Samples", exp.sample_count],
    ["Evaluated", exp.n_evaluated],
    ["Failed", exp.n_failed],
    ["Sampling seed", exp.sampling_seed],
    ["Model", llm ? `${llm.provider} / ${llm.model}` : "no LLM"],
    ["Temperature", llm?.temperature],
    ["LLM seed", llm?.seed],
    ["Confidence threshold", exp.confidence_threshold],
    ["RAG top-k", rag ? `${rag.top_k} code + ${rag.guideline_k} guideline chunks (${rag.embedding_model})` : "RAG off"],
    ["Repeat", exp.repeat ? `${exp.repeat} of ${exp.repeats}` : null],
    ["Ablation group", exp.group_id],
  ];
  return (
    <Card title="Experiment configuration">
      {c && (
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <span className="text-sm font-medium text-ink">
            {c.letter ? `${c.letter}. ` : ""}
            {c.label}
          </span>
          <ConfigFlags c={{ ...c, letter: c.letter ?? null }} />
        </div>
      )}
      <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
        {items
          .filter(([, v]) => v !== null && v !== undefined && v !== "")
          .map(([k, v]) => (
            <div key={k} className="flex gap-2">
              <dt className="shrink-0 text-ink-3">{k}:</dt>
              <dd className="text-ink">{String(v)}</dd>
            </div>
          ))}
      </dl>
    </Card>
  );
}
