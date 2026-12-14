# Baseline comparison (codereviewer_msg, group abl-20261122T121352Z)

### CodeReviewer: review comment generation

Status: Complete | Official: Groq (openai/gpt-oss-120b)

Paired comparison: every row is scored on the same samples.

- **dataset:** CodeReviewer, test split, Python only
- **paired samples:** 150 of 150 requested
- **evaluated per configuration:** A 150/150, B 150/150, C 150/150, D 150/150
- **requested samples:** 150
- **samples in every row:** 150
- **sampling seed:** 42
- **limit:** 150
- **comment:** top finding's title + recommendation
- **scale:** BLEU-4, ROUGE-L, chrF: 0-100; coverage: 0-1

| Configuration | Static | LLM | RAG | BLEU-4 | ROUGE-L | chrF | Coverage | n | failed | runs | model |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Static Only | ✓ | ✗ | ✗ | 1.33 | 3.42 | 5.36 | 0.287 | 150 | 0 | 1 | - |
| LLM Only | ✗ | ✓ | ✗ | 1.96 | 7.01 | 12.32 | 0.620 | 150 | 0 | 1 | openai/gpt-oss-120b |
| Static + LLM | ✓ | ✓ | ✗ | 1.72 | 5.99 | 10.65 | 0.540 | 150 | 0 | 1 | openai/gpt-oss-120b |
| Static + LLM + RAG | ✓ | ✓ | ✓ | 1.76 | 6.13 | 10.97 | 0.580 | 150 | 0 | 1 | openai/gpt-oss-120b |

Fairness checks:
- ✓ Same samples: 150 samples evaluated by every configuration (150 requested; reference run 20261122T123959Z_codereviewer_msg_test_static_llm_rag_n150)
- ✓ Same LLM model: openai/gpt-oss-120b
- ✓ Same temperature: 0.0
- ✓ Same prompt versions: {'system': '1.0', 'review': '1.1'}
- ✓ Fresh LLM calls: every LLM run called the model
- ✓ Same confidence threshold: 0.3
- ✓ Same evaluation rules: {'comment': 'top-ranked finding: title + recommendation (variant title_fix)', 'text_metric_scale': 'BLEU-4, ROUGE-L, chrF in 0-100; coverage in 0-1'}
- ✓ Run together (one ablation group): abl-20261122T121352Z

Observations (computed from the numbers above):
- Static + LLM has a higher chrF than Static Only (10.65 vs 5.36).
- Static + LLM + RAG has a higher chrF than Static + LLM (10.97 vs 10.65).
- LLM Only has a higher chrF than Static Only (12.32 vs 5.36).
- Static + LLM has a higher coverage than Static Only (0.540 vs 0.287).
- Static + LLM + RAG has a higher coverage than Static + LLM (0.580 vs 0.540).
- LLM Only has a higher coverage than Static Only (0.620 vs 0.287).

Statistics (Wilson 95% intervals, exact McNemar, paired bootstrap):
- A: coverage 43/150 = 0.287 (43/150; 95% CI 0.220-0.364)
- B: coverage 93/150 = 0.620 (93/150; 95% CI 0.540-0.694)
- C: coverage 81/150 = 0.540 (81/150; 95% CI 0.460-0.618)
- D: coverage 87/150 = 0.580 (87/150; 95% CI 0.500-0.656)
- B minus A (paired bootstrap, 1,000 resamples, seed 42): BLEU-4 +0.63 (95% CI +0.16 to +1.12, bootstrap p = 0.010, n = 150); ROUGE-L +3.59 (95% CI +2.23 to +5.00, bootstrap p = 0.000, n = 150); chrF +6.96 (95% CI +5.00 to +8.91, bootstrap p = 0.000, n = 150); coverage +0.33 (95% CI +0.23 to +0.43, bootstrap p = 0.000, n = 150)
- C minus A (paired bootstrap, 1,000 resamples, seed 42): BLEU-4 +0.39 (95% CI +0.01 to +0.74, bootstrap p = 0.034, n = 150); ROUGE-L +2.57 (95% CI +1.57 to +3.57, bootstrap p = 0.000, n = 150); chrF +5.29 (95% CI +3.81 to +6.79, bootstrap p = 0.000, n = 150); coverage +0.25 (95% CI +0.19 to +0.32, bootstrap p = 0.000, n = 150)
- D minus A (paired bootstrap, 1,000 resamples, seed 42): BLEU-4 +0.43 (95% CI +0.07 to +0.77, bootstrap p = 0.020, n = 150); ROUGE-L +2.71 (95% CI +1.69 to +3.69, bootstrap p = 0.000, n = 150); chrF +5.62 (95% CI +4.24 to +7.05, bootstrap p = 0.000, n = 150); coverage +0.29 (95% CI +0.23 to +0.37, bootstrap p = 0.000, n = 150)
- D minus C (paired bootstrap, 1,000 resamples, seed 42): BLEU-4 +0.04 (95% CI -0.30 to +0.36, bootstrap p = 0.854, n = 150); ROUGE-L +0.14 (95% CI -0.79 to +0.96, bootstrap p = 0.786, n = 150); chrF +0.33 (95% CI -1.11 to +1.67, bootstrap p = 0.632, n = 150); coverage +0.04 (95% CI -0.03 to +0.11, bootstrap p = 0.260, n = 150)
- D minus B (paired bootstrap, 1,000 resamples, seed 42): BLEU-4 -0.20 (95% CI -0.66 to +0.27, bootstrap p = 0.392, n = 150); ROUGE-L -0.88 (95% CI -2.21 to +0.46, bootstrap p = 0.198, n = 150); chrF -1.35 (95% CI -3.40 to +0.53, bootstrap p = 0.194, n = 150); coverage -0.04 (95% CI -0.13 to +0.05, bootstrap p = 0.476, n = 150)
- Coverage: the share of samples for which the configuration produced a comment (its top-ranked in-scope finding was not empty). Empty comments score 0 on BLEU-4, ROUGE-L and chrF. With several runs, each sample's scores are averaged over the runs before the paired bootstrap.

- Run all four on one sample set: python -m marl_agents.cli eval ablation --benchmark codereviewer --task msg --limit 150 --seed 42 --configurations static_only,llm_only,static_llm,static_llm_rag --config configs/groq.yaml
- Gemini: set GEMINI_MODEL=gemini-3.6-flash first. Three LLM configurations on 150 samples need at least 450 requests, and the free tier allows 20 per day per model. Add --reuse-llm-cache and repeat the command each day: cached replies carry it forward, and the run that finishes is complete.

Source runs: `20261122T121352Z_codereviewer_msg_test_static_only_n150`, `20261122T121502Z_codereviewer_msg_test_llm_only_n150`, `20261122T122633Z_codereviewer_msg_test_static_llm_n150`, `20261122T123959Z_codereviewer_msg_test_static_llm_rag_n150`

### CodeReviewer: review comment generation: external reference (published, all languages)

Published result of the original CodeReviewer paper on the full multi-language benchmark. Our tables above use the Python subset.

| Method | BLEU-4 | ROUGE-L | chrF | Coverage |
|---|---|---|---|---|
| External reference: original CodeReviewer paper (published, all languages) | N/A | N/A | N/A | N/A |

N/A:
- External reference: original CodeReviewer paper (published, all languages) / all metrics: TBD: fill in from the paper (experiments/external_reference/)

- TBD until filled in from the paper: experiments/external_reference/codereviewer_paper.json.
