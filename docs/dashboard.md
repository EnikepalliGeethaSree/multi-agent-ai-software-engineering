# Dashboard

A web UI for the Code Review Agent: FastAPI backend (`src/marl_agents/api/`) + React, TypeScript and
Tailwind frontend (`frontend/`). The backend also serves the built frontend, so one process runs both.

## Start it

```powershell
# One command (creates the venv / builds the frontend if missing):
powershell -ExecutionPolicy Bypass -File scripts\start-dashboard.ps1
# -> open http://127.0.0.1:8000

# Or step by step:
cd frontend; npm install; npm run build; cd ..
python -m marl_agents.cli serve                    # add --port 9000, --host 0.0.0.0, --config configs\gemini.yaml
```

LLM settings come from `.env` (`LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL`), see
[llm-gemini.md](llm-gemini.md). Without a key the dashboard still works in **Static only** mode.

The **Performance** page shows each review's stage times, tokens and review units, the active provider
(and today's quota use where the provider tracks it), and file size against execution time for the
reviews run on the dashboard. It shows only measured values: a value a run did not measure is left
out, not shown as zero or "Unavailable". Benchmark history and the original-vs-improved comparison
are no longer shown. A partial review has a **Resume review** button on its page.

Frontend development with hot reload (API calls are proxied to :8000):

```powershell
python -m marl_agents.cli serve        # terminal 1
cd frontend; npm run dev               # terminal 2 -> http://localhost:5173
```

## Pages

| Page | What it does |
|---|---|
| **New review** (`/`) | Upload a `.zip` repository or a `.py` file, or paste code, or **review a change**: a local git repository (uncommitted work, staged changes, or two branches/commits) or two ZIP versions. Choose the agent (Code review or Bug detection), the LLM provider for this review (server default, Gemini, or Ollama running locally; its readiness is checked first), mode (Static + LLM, Static only, LLM only), model, RAG and call-graph context, test files, minimum confidence, and whether to suggest fixes (extra LLM calls). "Test connection" makes one tiny LLM call. |
| **Review** (`/reviews/:id`) | Live progress log while running. When done: stat tiles (findings, security, bugs, error handling, maintainability, testing gaps, files, issue density), charts (severity, category, most affected files), filterable/sortable findings (also by evidence basis) with the code snippet, evidence basis (static rule, LLM + retrieved context, LLM only), cited context, root cause and fix explanation for bugs, fix, test, CWE and validation audit trail, related locations and suggested-fix diffs (verified / review before applying); for a change review also "What changed" (narrative, impacted files), "Breaks outside the diff", the changed-functions table and risk-ranked hunks with diffs; a "partial review" warning when the LLM could not review some parts (quota, request too large); "How this review was produced" (LLM calls, tokens, hallucinations rejected, triage, timings); JSON / Markdown / PDF / SARIF downloads; delete. |
| **Review, both agents** (agent "Both agents (LangGraph)") | Whole-repository reviews only (change reviews run one agent). **LangGraph execution monitor**: request, LangGraph run, the two agent nodes side by side with their own stages (ingestion + AST, static analysis, RAG index, LLM review with per-unit retrieval, validation, suggested fixes, fault localisation when a failing test is given), Result Aggregator and report, each Pending / Running / Completed / Failed with its measured time, plus a node timeline that shows the measured overlap and the two worker threads. When done: one result panel per agent (status, time, findings by severity and category, fault localisation) and the **Result Aggregator** panel (findings in per agent, total before aggregation, duplicate groups, findings merged, final unique findings, severity distribution, then expandable lists of the final findings with "reported by", merge members, location, description and evidence, and of each agent's findings before aggregation with the final finding each became). All of it comes from `job.workflow` events and `result.stats` (`aggregation`, `aggregation_trace`, `workflow`, `agent_status`); nothing is simulated (D42). |
| **History** (`/reviews`) | All reviews with status, mode, model, findings, critical/high, duration. Auto-refreshes while something runs. |
| **Evaluation** (`/evaluation`) | Only the reported results (paper Tables IV-IX, presentation slides 22-26), from `GET /api/evaluation/final` (`evaluation/final_results.py`): CodeReviewer n = 150 (BLEU-4, ROUGE-L, chrF, coverage, paired bootstrap) and planted recall; BugsInPy localisation and detection (dev and test); the Ochiai baseline; the retrieval comparison; evidence, fix and integrated-run validation. Every value is read from its named saved run ("Source runs" links open each run); a missing source is named, never filled in. The older full comparison (`/api/evaluation/summary`) stays in the API but is no longer shown. |

Header: LLM status (provider/model ready, or why not), theme (system/light/dark).

## API

`http://127.0.0.1:8000/docs` has the interactive OpenAPI docs.

| Method | Path | |
|---|---|---|
| GET | `/api/health` | server status, job counts |
| GET | `/api/llm/status[?probe=true][&provider=gemini\|ollama]` | provider, model, rate limits, ready/error (never the key); probe = one tiny call; `provider` checks another provider (Ollama: is the server up and the model pulled) |
| GET | `/api/llm/models[?provider=...]` | models available to the key or the Ollama server (cached 10 min per provider) |
| GET | `/api/reviews` | history |
| POST | `/api/reviews` | multipart: `file` (.zip/.py) **or** `snippet` + `snippet_name`; `options` JSON |
| GET | `/api/reviews/{id}` | job (status, progress, summary) + full result when done |
| GET | `/api/reviews/{id}/report/{json,md,pdf,sarif}` | download |
| POST | `/api/changes` | change review, multipart: `before` + `after` (.zip) **or** `repo_path` + optional `base`, `head`, `staged`; `options` JSON |
| DELETE | `/api/reviews/{id}` | delete a finished review |
| GET | `/api/experiments`, `/api/experiments/{name}` | evaluation runs |
| GET | `/api/evaluation/summary` | baseline comparison built from saved runs (configurations A-D, baselines, definitions) |

## Design notes

- Reviews run in a background thread pool (2 at a time) and are persisted to `data/jobs/<id>/`
  (`job.json`, `result.json`, reports). History survives restarts; a review interrupted by a restart is
  marked failed. Uploaded code is deleted as soon as its review finishes.
- One LLM provider per model is shared by all jobs, so the Groq rate limiter covers concurrent reviews;
  token usage is counted per review.
- A local git repository (`repo_path`) is read only for requests from this machine: loopback client,
  loopback `Host` (blocks DNS rebinding) and the `X-Marl-Client` header that the dashboard sends (a
  custom header forces a CORS preflight, so other websites cannot trigger it). Disable it with
  `create_app(allow_local_git=False)`; `/api/health` reports `local_git`.
- Uploads: `.zip` up to 100 MB (then safe extraction limits apply), `.py` up to 2 MB, file names
  sanitized, IDs validated; code is parsed, never executed.
- Charts follow the dataviz rules: severity uses an ordinal single-hue ramp validated for light and dark
  (`validate_palette.js --ordinal`), status colors appear only on badges with icon + label, every chart
  has a hover/focus tooltip and a table view, text never uses the data color.

## Tests

`pytest tests/integration/test_api.py tests/integration/test_api_changes.py` (API: every route, rejections, persistence, SPA hosting) and
`cd frontend; npm test` (components and pages with a mocked API). `npm run typecheck` checks types.

## Evaluation page layout

`/evaluation` is the summary: overview tiles, the status card, then seven numbered sections. Each card
keeps its table, status badges, warnings and a failed-or-missing line on screen. Fairness checks, source
runs, reproduction commands and failure details open from panels below it, and historical Groq timing
and the metric definitions open on request. The LLM judge is last, labelled supplementary.

`/evaluation/runs` is the complete history of saved runs, including runs that stopped before saving
metrics. A run that scored no samples shows Unavailable, and ROC-AUC is not shown below 30 samples. The
saved numbers stay in each run. "Unavailable" means not measured, and "N/A" means not applicable.

## Reading the Evaluation page

The status card at the top is worked out from the saved runs each time the page loads, so a new run
changes it without editing anything. A benchmark counts as complete only from its own `results.csv`.

- **Planted issues:** *Found* counts labelled issues of every category. *Correct* counts defect-class
  findings only. They are separate counts, so 17 found beside 14 correct is expected.
- **Paired comparisons:** below 30 paired samples a comparison is labelled preliminary and ROC-AUC is
  not reported. Saved scores stay in each run's `predictions.jsonl`.
- **Efficiency:** Gemini, static-only and historical Groq results are separate sections. Times use
  complete runs only.
- **Stopped runs:** runs that never saved metrics cannot appear in the tables, so they are listed at the
  bottom of the status card.

