# CodeReviewer msg (test, Python, n=150, seed=42, Static Only)

n = 150 evaluated (0 failed: {}). Runtime 35.0 s.

## All rules

Comment coverage (a comment was produced): 0.287

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.80 | 2.38 | 3.67 |
| title_fix | 1.33 | 3.42 | 5.36 |
| description | 0.95 | 2.81 | 3.88 |

- BLEU-4 (title_fix) 95% CI: 0.95-1.74

## Sensitivity: without cross-hunk rules F401, F403, F405, F811, F821

Comment coverage (a comment was produced): 0.200

| Comment variant | BLEU-4 (smoothed) | ROUGE-L | chrF |
|---|---:|---:|---:|
| title | 0.54 | 1.52 | 2.56 |
| title_fix | 1.00 | 2.33 | 3.67 |
| description | 0.74 | 2.00 | 2.80 |

- BLEU-4 (title_fix) 95% CI: 0.66-1.37
