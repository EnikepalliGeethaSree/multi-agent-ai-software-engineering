import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { DETAIL, LLM_MISSING, LLM_READY, job, mockFetch } from "./fixtures";

const FINAL = {
  model: "Groq openai/gpt-oss-120b, temperature 0",
  configs: { A: "Static only", B: "LLM only", C: "Static + LLM", D: "Static + LLM + RAG" },
  sections: [
    {
      id: "codereviewer", available: true, title: "Code Review Agent: CodeReviewer comment generation (n = 150)",
      rows: [
        { config: "A", label: "Static only", bleu4: 1.33, rouge_l: 3.42, chrf: 5.36, coverage: 0.287 },
        { config: "B", label: "LLM only", bleu4: 1.96, rouge_l: 7.01, chrf: 12.32, coverage: 0.62 },
      ],
      n: 150, bootstrap: [{ pair: "D minus C", chrf: "chrF +0.33 (95% CI -1.11 to +1.67, bootstrap p = 0.632, n = 150)" }],
      planted: [{ config: "D", label: "Static + LLM + RAG", recall_mean: 1, issues_found_per_run: [17, 17, 17] }],
      planted_issues: 17, sources: ["run_cr_ablation"],
    },
    { id: "ochiai", available: false, missing: "experiments/results/run_ochiai/metrics.json" },
    {
      id: "retrieval", available: true, title: "RAG retrieval comparison", chunks: 1282, queries: 729, relevance: "callees",
      rows: [{ method: "Hashing (used)", recall10: 0.378, precision10: 0.094, mrr: 0.298, ndcg10: 0.261 }], sources: ["run_retrieval"],
    },
  ],
};

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/*" element={<App />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("layout", () => {
  it("shows the LLM status and navigation", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/llm/models": { models: [], default: null } }).fn);
    renderAt("/");
    expect(await screen.findByText("groq · openai/gpt-oss-120b")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "History" })).toHaveAttribute("href", "/reviews");
  });

  it("reports an offline server", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("network down");
    });
    renderAt("/reviews");
    expect(await screen.findByText("Server offline")).toBeInTheDocument();
    expect(await screen.findByText(/Cannot reach the server/)).toBeInTheDocument();
  });

  it("renders a not-found page", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY }).fn);
    renderAt("/nope");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });
});

describe("new review", () => {
  it("forces static mode and explains why when no LLM is configured", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_MISSING }).fn);
    renderAt("/");
    await waitFor(() => expect(screen.getByRole("radio", { name: /Static only/ })).toBeChecked());
    expect(screen.getByRole("radio", { name: /Static \+ LLM/ })).toBeDisabled();
    expect(screen.getByText(/Add GEMINI_API_KEY to .env/)).toBeInTheDocument();
  });

  it("validates input before submitting", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/llm/models": { models: [], default: null } }).fn);
    renderAt("/");
    await userEvent.click(await screen.findByRole("button", { name: "Start review" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a .zip or .py file");
    await userEvent.click(screen.getByRole("tab", { name: "Paste code" }));
    await userEvent.click(screen.getByRole("button", { name: "Start review" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Paste some Python code");
  });

  it("rejects an unsupported file type on upload", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/llm/models": { models: [], default: null } }).fn);
    renderAt("/");
    const input = await screen.findByLabelText("Choose file to review");
    await userEvent.upload(input, new File(["hello"], "notes.txt"), { applyAccept: false });
    expect(screen.getByRole("alert")).toHaveTextContent(".zip archive");
  });

  it("submits pasted code with the chosen options and opens the review", async () => {
    const mock = mockFetch({
      "GET /api/llm/status": LLM_READY,
      "GET /api/llm/models": { models: ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"], default: "openai/gpt-oss-120b" },
      "POST /api/reviews": job({ id: "fedcba654321", status: "queued", summary: null }),
      "GET /api/reviews/fedcba654321": { job: job({ id: "fedcba654321", status: "running", summary: null, progress: ["19:00:01 review started"] }), result: null },
    });
    vi.stubGlobal("fetch", mock.fn);
    renderAt("/");
    await userEvent.click(await screen.findByRole("tab", { name: "Paste code" }));
    await userEvent.type(screen.getByLabelText("Python code"), "x = 1");
    await userEvent.selectOptions(await screen.findByLabelText("Model"), "qwen/qwen3.8-27b");
    await userEvent.click(screen.getByRole("switch", { name: /Project context/ }));
    await userEvent.click(screen.getByRole("button", { name: "Start review" }));

    expect(await screen.findByText(/Reviewing/)).toBeInTheDocument();
    const post = mock.calls.find((c) => c.method === "POST")!;
    const form = post.body as FormData;
    expect(form.get("snippet")).toBe("x = 1");
    expect(form.get("snippet_name")).toBe("snippet.py");
    const options = JSON.parse(String(form.get("options")));
    expect(options).toMatchObject({ mode: "full", rag_enabled: false, model: "qwen/qwen3.8-27b", min_confidence: 0.3, suggest_fixes: true });
  });

  it("sends the chosen agent and failing test", async () => {
    const mock = mockFetch({
      "GET /api/llm/status": LLM_READY,
      "GET /api/llm/models": { models: [], default: null },
      "POST /api/reviews": job({ id: "fedcba654321", status: "queued", summary: null }),
      "GET /api/reviews/fedcba654321": { job: job({ id: "fedcba654321", status: "running", summary: null }), result: null },
    });
    vi.stubGlobal("fetch", mock.fn);
    renderAt("/");
    await userEvent.click(await screen.findByRole("tab", { name: "Paste code" }));
    await userEvent.type(screen.getByLabelText("Python code"), "x = 1");
    expect(screen.queryByLabelText(/Failing test/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: /Bug detection/ }));
    await userEvent.type(screen.getByLabelText(/Failing test/), "tests/test_x.py::test_y");
    await userEvent.click(screen.getByRole("button", { name: "Start review" }));

    await screen.findByText(/Reviewing/);
    const post = mock.calls.find((c) => c.method === "POST")!;
    const options = JSON.parse(String((post.body as FormData).get("options")));
    expect(options).toMatchObject({ agent: "bug_detection", failing_test: "tests/test_x.py::test_y" });
  });

  it("runs a review on local Ollama when chosen, and checks Ollama first", async () => {
    const ollama = { ...LLM_READY, provider: "ollama", model: "qwen2.5-coder:7b", local: true, tokens_per_minute: null, requests_per_minute: null };
    const mock = mockFetch({
      // listed first: the mock matches the first route whose path prefixes the URL
      "GET /api/llm/status?provider=ollama": ollama,
      "GET /api/llm/models?provider=ollama": { models: ["qwen2.5-coder:7b"], default: "qwen2.5-coder:7b" },
      "GET /api/llm/status": { ...LLM_READY, provider: "gemini", model: "gemini-3.6-flash", selectable_providers: ["gemini", "groq", "ollama"] },
      "GET /api/llm/models": { models: [], default: null },
      "POST /api/reviews": job({ id: "fedcba654321", status: "queued", summary: null }),
      "GET /api/reviews/fedcba654321": { job: job({ id: "fedcba654321", status: "running", summary: null }), result: null },
    });
    vi.stubGlobal("fetch", mock.fn);
    renderAt("/");
    await userEvent.click(await screen.findByRole("tab", { name: "Paste code" }));
    await userEvent.type(screen.getByLabelText("Python code"), "x = 1");
    await userEvent.selectOptions(await screen.findByLabelText("Provider"), "ollama");
    expect(await screen.findByText(/no code leaves it/)).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: "Default (qwen2.5-coder:7b)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Start review" }));

    await screen.findByText(/Reviewing/);
    expect(mock.calls.some((c) => c.url === "/api/llm/status?provider=ollama")).toBe(true);
    const post = mock.calls.find((c) => c.method === "POST")!;
    const options = JSON.parse(String((post.body as FormData).get("options")));
    expect(options).toMatchObject({ provider: "ollama", model: null, mode: "full" });
  });

  it("explains how to fix an unavailable Ollama and falls back to static mode", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "GET /api/llm/status?provider=ollama": { ...LLM_MISSING, provider: "ollama", error: "Cannot reach Ollama at http://localhost:11434." },
        "GET /api/llm/status": LLM_READY,
        "GET /api/llm/models": { models: [], default: null },
      }).fn,
    );
    renderAt("/");
    await userEvent.selectOptions(await screen.findByLabelText("Provider"), "ollama");
    expect(await screen.findByText(/Start Ollama and pull the model/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("radio", { name: /Static only/ })).toBeChecked());
  });

  it("shows server-side rejections", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "GET /api/llm/status": LLM_READY,
        "GET /api/llm/models": { models: [], default: null },
        "POST /api/reviews": new Response(JSON.stringify({ detail: "File is larger than the 100 MB limit." }), { status: 413 }),
      }).fn,
    );
    renderAt("/");
    await userEvent.click(await screen.findByRole("tab", { name: "Paste code" }));
    await userEvent.type(screen.getByLabelText("Python code"), "x = 1");
    await userEvent.click(screen.getByRole("button", { name: "Start review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("100 MB limit");
  });
});

describe("review detail", () => {
  it("renders the full dashboard for a finished review", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/reviews/abc123def456": DETAIL }).fn);
    renderAt("/reviews/abc123def456");
    expect(await screen.findByRole("heading", { name: /planted.zip/ })).toBeInTheDocument();
    expect(screen.queryByText(/Quality index/i)).not.toBeInTheDocument();
    expect(screen.getByText("Security issues").nextSibling).toHaveTextContent("1");
    for (const title of ["Findings by severity", "Findings by category", "Most affected files"]) {
      expect(screen.getByRole("heading", { name: title })).toBeInTheDocument();
    }
    expect(screen.getByLabelText("shop/db.py: 5.5")).toBeInTheDocument();
    expect(screen.getByText("Showing 3 of 3 findings")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PDF" })).toHaveAttribute("href", "/api/reviews/abc123def456/report/pdf");
    expect(screen.getByText("How this review was produced")).toBeInTheDocument();
    expect(screen.getByText("10 proposed, 9 verified")).toBeInTheDocument();
    expect(screen.getByText(/10\.0% \(evidence not found 1\)/)).toBeInTheDocument();
    expect(screen.getByText("8,305 + 6,934")).toBeInTheDocument();
  });

  it("polls while running and shows the live log", async () => {
    let n = 0;
    const running = { job: job({ status: "running", summary: null, progress: ["19:00:01 review started", "19:00:05 reviewed unit 1/4"] }), result: null };
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "GET /api/llm/status": LLM_READY,
        "GET /api/reviews/abc123def456": () => (++n < 2 ? running : DETAIL),
      }).fn,
    );
    renderAt("/reviews/abc123def456");
    expect(await screen.findByText(/reviewed unit 1\/4/)).toBeInTheDocument();
    expect(await screen.findByText("Showing 3 of 3 findings", {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it("shows the error and log of a failed review", async () => {
    const failed = { job: job({ status: "failed", summary: null, error: "LLM error: Invalid API Key" }), result: null };
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/reviews/abc123def456": failed }).fn);
    renderAt("/reviews/abc123def456");
    expect(await screen.findByText("The review failed")).toBeInTheDocument();
    expect(screen.getByText("LLM error: Invalid API Key")).toBeInTheDocument();
  });

  it("handles an unknown review id", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY }).fn);
    renderAt("/reviews/000000000000");
    expect(await screen.findByText("Review not available")).toBeInTheDocument();
  });
});

describe("history and evaluation", () => {
  it("lists reviews with their summary numbers", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/reviews": [job()] }).fn);
    renderAt("/reviews");
    const row = (await screen.findByText("planted.zip")).closest("tr")!;
    expect(within(row).getByText("3")).toBeInTheDocument(); // total findings
    expect(screen.queryByRole("columnheader", { name: "Quality index" })).not.toBeInTheDocument();
    expect(within(row).getByText("0 / 1")).toBeInTheDocument();
    expect(within(row).getByText("Static + LLM")).toBeInTheDocument();
  });

  it("shows an empty history", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/llm/status": LLM_READY, "GET /api/reviews": [] }).fn);
    renderAt("/reviews");
    expect(await screen.findByText("No reviews yet")).toBeInTheDocument();
  });

  it("shows only the reported results, read from the final-results API, and opens a source run", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "GET /api/llm/status": LLM_READY,
        "GET /api/evaluation/final": FINAL,
        "GET /api/experiments/run_cr_ablation": {
          name: "run_cr_ablation",
          metrics: {},
          meta: { llm_model: "openai/gpt-oss-120b", git_commit: "abc", errors: 0 },
          summary_md: "# Ablation\n\n| Metric | Value |\n|---|---:|\n| chrF | 12.32 |\n",
        },
      }).fn,
    );
    renderAt("/evaluation");
    expect(await screen.findByText(/CodeReviewer comment generation/)).toBeInTheDocument();
    expect(screen.getAllByText("12.32").length).toBeGreaterThan(0);
    expect(screen.getByText(/chrF \+0\.33 \(95% CI/)).toBeInTheDocument();
    expect(screen.getByText("Hashing (used)")).toBeInTheDocument();
    // no old comparison clutter
    expect(screen.queryByText("N/A")).not.toBeInTheDocument();
    expect(screen.queryByText("Saved runs")).not.toBeInTheDocument();
    // a section whose source is missing is named, not filled in
    expect(screen.getByText(/Not shown \(source run not on this machine\): ochiai/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByText(/Source runs/)[0]);
    await userEvent.click(screen.getByRole("link", { name: "run_cr_ablation" }));
    expect(await screen.findByRole("heading", { name: "Ablation" })).toBeInTheDocument();
  });
});
