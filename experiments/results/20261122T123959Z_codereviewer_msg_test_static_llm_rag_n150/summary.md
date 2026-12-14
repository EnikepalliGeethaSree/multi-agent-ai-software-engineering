# CodeReviewer msg (test, Python, n=150, seed=42, Static + LLM + RAG)

n = 150 evaluated (0 failed: {}). Runtime 763.5 s.

## All rules

Comment coverage (a comment was produced): 0.580

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.94 | 3.35 | 7.36 |
| title_fix | 1.76 | 6.13 | 10.97 |
| description | 1.94 | 6.33 | 11.30 |

- BLEU-4 (title_fix) 95% CI: 1.41-2.16

## Sensitivity: without cross-hunk rules F401, F403, F405, F811, F821

Comment coverage (a comment was produced): 0.493

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.71 | 2.53 | 6.37 |
| title_fix | 1.41 | 5.01 | 9.13 |
| description | 1.69 | 5.53 | 9.94 |

- BLEU-4 (title_fix) 95% CI: 1.10-1.79
