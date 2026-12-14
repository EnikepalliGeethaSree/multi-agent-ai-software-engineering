# CodeReviewer msg (test, Python, n=40, seed=42, Static + LLM + RAG)

n = 40 evaluated (0 failed: {}). Runtime 240.9 s.

## All rules

Comment coverage (a comment was produced): 0.650

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.84 | 2.66 | 8.26 |
| title_fix | 1.56 | 5.33 | 11.94 |
| description | 2.17 | 6.36 | 12.16 |

- BLEU-4 (title_fix) 95% CI: 1.06-2.07

## Sensitivity: without cross-hunk rules F401, F403, F405, F811, F821

Comment coverage (a comment was produced): 0.500

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.42 | 1.58 | 6.06 |
| title_fix | 1.20 | 3.13 | 8.63 |
| description | 1.61 | 4.23 | 8.63 |

- BLEU-4 (title_fix) 95% CI: 0.68-1.74
