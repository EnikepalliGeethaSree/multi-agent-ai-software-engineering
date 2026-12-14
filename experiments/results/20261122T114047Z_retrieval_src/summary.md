# RAG retrieval (call-graph relevance)

Repository `src`: 1282 code chunks, 729 queries. Relevance = chunks containing the query function's repo-defined callees (AST call graph).

| Method | recall@1 | recall@3 | recall@5 | recall@10 | hit@1 | hit@3 | hit@5 | hit@10 | precision@1 | precision@3 | precision@5 | precision@10 | mrr | ndcg@10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| random_baseline | 0.000 | 0.001 | 0.002 | 0.006 | 0.003 | 0.005 | 0.008 | 0.015 | 0.003 | 0.002 | 0.002 | 0.002 | 0.012 | 0.003 |
| bm25 | 0.059 | 0.179 | 0.251 | 0.349 | 0.132 | 0.325 | 0.427 | 0.557 | 0.132 | 0.132 | 0.115 | 0.088 | 0.271 | 0.237 |
| hashing | 0.085 | 0.183 | 0.253 | 0.378 | 0.165 | 0.340 | 0.436 | 0.598 | 0.165 | 0.134 | 0.117 | 0.094 | 0.298 | 0.261 |
| sentence-transformers/all-MiniLM-L6-v2 | 0.076 | 0.174 | 0.231 | 0.320 | 0.155 | 0.311 | 0.396 | 0.509 | 0.155 | 0.121 | 0.101 | 0.075 | 0.268 | 0.224 |
| flax-sentence-embeddings/st-codesearch-distilroberta-base | 0.088 | 0.181 | 0.232 | 0.321 | 0.166 | 0.314 | 0.399 | 0.534 | 0.166 | 0.122 | 0.098 | 0.073 | 0.280 | 0.233 |

Hit@10 with Wilson 95% intervals (share of the 729 queries):
- random_baseline: 0.015 (11/729; 95% CI 0.008-0.027)
- bm25: 0.557 (406/729; 95% CI 0.521-0.593)
- hashing: 0.598 (436/729; 95% CI 0.562-0.633)
- sentence-transformers/all-MiniLM-L6-v2: 0.509 (371/729; 95% CI 0.473-0.545)
- flax-sentence-embeddings/st-codesearch-distilroberta-base: 0.534 (389/729; 95% CI 0.497-0.570)

Relevance labelling: automatic, no human labels: for every function with at least one callee defined in the repository, the query is the function's own chunk and the relevant set is the chunks that contain those callees (the query chunk itself is excluded); classes are skipped.
