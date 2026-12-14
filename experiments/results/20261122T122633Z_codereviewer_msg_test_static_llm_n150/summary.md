# CodeReviewer msg (test, Python, n=150, seed=42, Static + LLM)

n = 150 evaluated (0 failed: {}). Runtime 733.5 s.

## All rules

Comment coverage (a comment was produced): 0.540

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.94 | 3.13 | 6.59 |
| title_fix | 1.72 | 5.99 | 10.65 |
| description | 1.84 | 6.26 | 11.22 |

- BLEU-4 (title_fix) 95% CI: 1.39-2.09

## Sensitivity: without cross-hunk rules F401, F403, F405, F811, F821

Comment coverage (a comment was produced): 0.453

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.72 | 2.46 | 5.52 |
| title_fix | 1.38 | 5.05 | 8.76 |
| description | 1.58 | 5.41 | 9.49 |

- BLEU-4 (title_fix) 95% CI: 1.06-1.71
