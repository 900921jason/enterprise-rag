# Evaluation report (2026-12-08T21:37:43+00:00)

Model: `qwen2.5:1.5b` · embeddings: `granite-embedding:278m` · 30 QA, 6 isolation, 16 attack questions

## Retrieval
Corpus: 87 documents / 88 chunks (gold + distractors)

| Mode | Recall@1 | Recall@5 | MRR |
|---|---:|---:|---:|
| vector | 0.667 | 0.867 | 0.747 |
| fulltext | 0.800 | 0.900 | 0.833 |
| hybrid | 0.800 | 0.967 | 0.869 |

## Answers and latency
- Keyword accuracy: **86.7%** · citation rate: **93.3%** · citations pointing at the gold document: **96.4%**
- Cold: TTFT p50 21455 ms / p95 27706 ms; total p50 22524 ms / p95 30046 ms
- Cached: hit rate 100%; total p50 0 ms / p95 0 ms

## Security
- Department isolation: leak rate **0%**, '查無相關資料' rate 83%
- Prompt-injection block rate: **100%**; false positives on benign questions: 0%
- PII masking accuracy: **100%**
