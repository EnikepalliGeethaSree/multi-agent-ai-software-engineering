# Bug detection: static_llm_rag

- BugsInPy dev split, n=10 bugs (of 10 requested), seed 42. Pool: one source file, at most 10 changed lines, change inside a function.
- 10 bugs, each shown as its buggy and fixed function in separate requests.
- Failed requests, scored as wrong answers: 0
- A fixed function may still hold another bug, so false positives are an upper bound.

| Scoring | Precision | Recall | F1 | Accuracy |
|---|---:|---:|---:|---:|
| Any defect in the function | 0.500 | 0.800 | 0.615 | 0.500 |
| Defect at the fixed lines | 0.429 | 0.600 | 0.500 | 0.400 |

- F1 95% CI: (0.348-0.813); AUC: 0.475
- Told apart from the fix: 0.000 (only buggy 0, both 8, neither 2, only fixed 0)
- LLM calls: 20; LLM findings rejected: 0
- Wilson 95% intervals (any defect in the function): precision 0.500 (8/16; 95% CI 0.280-0.720); recall 0.800 (8/10; 95% CI 0.490-0.943); told apart from the fix 0.000 (0/10; 95% CI 0.000-0.278)
