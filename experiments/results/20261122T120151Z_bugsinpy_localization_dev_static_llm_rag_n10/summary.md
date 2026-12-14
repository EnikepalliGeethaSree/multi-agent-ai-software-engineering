# Fault localization: static_llm_rag

- BugsInPy dev split, n=10 bugs (of 10 requested), seed 42. Pool: one source file, at most 10 changed lines, change inside a function.
- Failed samples, counted as misses: 0

| Metric | Function | File | Random function |
|---|---:|---:|---:|
| Top-1 | 0.600 (0.300-0.900) | 0.700 | 0.0164 |
| Top-3 | 0.700 | 0.800 | 0.0475 |
| Top-5 | 0.700 (0.400-1.000) | 0.900 | 0.0763 |
| MRR | 0.650 (0.353-0.901) | 0.775 | |

- Gold function among the candidates: 0.900; shown to the LLM: 0.700
- Candidates per bug: 84.1; LLM calls: 10
- Wilson 95% interval, function Top-1: 0.600 (6/10; 95% CI 0.313-0.832)
- Wilson 95% interval, function Top-3: 0.700 (7/10; 95% CI 0.397-0.892)
- Wilson 95% interval, function Top-5: 0.700 (7/10; 95% CI 0.397-0.892)
