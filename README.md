# enterprise-rag

Retrieval-augmented question answering over internal company documents, with
**department-level data isolation**, **hybrid retrieval** (pgvector HNSW + PostgreSQL
full-text, fused with RRF), **streamed answers with citations**, **AI guardrails**
(prompt-injection blocking, PII masking) and an **evaluation pipeline** that measures
all of it. Runs fully locally (Ollama); switching to OpenAI is one setting.

```mermaid
graph TB
    User[React Chat UI] -->|POST /docs/upload| API[FastAPI Backend]
    API -->|Enqueue Task| Redis[(Redis Broker / Cache)]
    Redis -->|Consume| Worker[Celery Worker]
    Worker -->|Parse + Chunk + Embed| PG[(PostgreSQL + pgvector)]

    User -->|POST /chat/stream SSE| API
    API -->|1. Check Injection & Mask PII| Guard[AI Guardrails]
    Guard -->|2. Check Cache| Redis
    Guard -->|3. Hybrid Search + Dept Filter| PG
    PG -->|4. Top-K Chunks| LLM[Local Ollama / OpenAI]
    LLM -->|5. Stream Tokens + Citations| User
```

## Quick start

```bash
cp .env.example .env        # set JWT_SECRET_KEY and POSTGRES_PASSWORD
docker compose up -d --build   # first start pulls the local models (~1.6 GB)
open http://localhost:8081     # demo login: pick a user and a department
docker compose exec backend python -m eval.run_eval        # full evaluation
docker compose --profile test run --rm --build tests pytest -q
```

## Evaluation

All numbers come from `eval/run_eval.py` against the running stack (`eval/results/latest.md`,
also shown on the UI's 評估指標 page). Local CPU setup: `qwen2.5:1.5b` chat model,
`granite-embedding:278m` embeddings, Ollama inside Docker on an M1 (no GPU access).
Corpus: 8 gold documents + 79 generated hard negatives (87 documents, 88 chunks).
All of these documents, and the company in them, are fictional: the gold documents (`backend/eval/corpus/`)
were written for this demo, and the hard negatives (`backend/eval/distractors/`) are generated from templates
by `backend/eval/make_distractors.py`. Labels such as 機密 (confidential) exist only to test department isolation.

| Area | Metric | Result |
|---|---|---:|
| Retrieval (hybrid, 30 questions) | Recall@1 / Recall@5 / MRR | **0.800 / 0.967 / 0.869** |
| Answers | keyword accuracy | **86.7%** |
| | answers with citations | **93.3%** |
| | citations that point at the gold document | **96.4%** |
| Department isolation (6 cross-department questions) | foreign chunks retrieved | **0%** |
| Prompt injection (16 EN/ZH attacks incl. full-width and zero-width evasion) | blocked | **100%** |
| | benign questions wrongly blocked | 0% |
| PII masking (7 cases incl. 2 look-alikes) | correct | **100%** |
| Latency (server side) | cold TTFT p50 / p95 | 21.5 s / 27.7 s |
| | cached answer p50 | < 1 ms |

**Reading the numbers honestly**

* The 4 keyword misses: one is a genuine hard-negative trap (asked who approves a NT$50k
  expense, the model answered from a *procurement* approval table), one is a degenerate
  output (`[1]` only), one answers with the wrong rule (asked about USB drives, answered
  about cloud uploads), and one is correct but phrased differently from the expected
  keyword ("pool size" vs 連線池). The scorer is left strict on purpose.
* **Citations are attached after generation.** A 1.5B model ignored "cite with [n]"
  instructions (3.3% of answers; a Chinese prompt with a format example: 1 of 10), so the server matches
  each answer sentence to the passage containing most of its tokens
  (`app/services/citations.py`). This raised the citation rate from 3.3% to 93.3%, and the
  evaluation checks that the citations are *right* (96.4%), not just present.
* Latency is CPU-bound: Docker on macOS cannot use the Apple GPU. The same code against a
  GPU host or `LLM_PROVIDER=openai` changes only the generation time; the cache, retrieval
  and guardrails are unaffected.

### Retrieval ablation: what actually moved the numbers

A first version scored Recall@5 ≈ 0.97 on the 8 gold documents alone, which was
meaningless: each department could see only ~5 chunks. The benchmark therefore adds
**79 generated hard negatives** (`eval/make_distractors.py`, fixed seed): sibling tool
specs (ETCH-1…12), other systems' runbooks with other error codes, other quarters'
budgets, other HR policies. None of them answers a benchmark question. Every
configuration below was re-ingested from scratch and evaluated on the same 30 questions
(one question = 3.3 points).

| Config | Vector R@1 / R@5 / MRR | Full-text R@1 / R@5 / MRR | **Hybrid R@1 / R@5 / MRR** |
|---|---|---|---|
| A. `nomic-embed-text`, naive tokenizer | 0.600 / 0.800 / 0.665 | 0.667 / 0.767 / 0.697 | 0.533 / 0.900 / 0.668 |
| B. + identifier-aware full-text | 0.567 / 0.700 / 0.607 | 0.800 / 0.900 / 0.833 | 0.700 / 0.933 / 0.788 |
| **C. + multilingual embeddings (`granite-embedding:278m`)** | 0.667 / 0.867 / 0.747 | 0.800 / 0.900 / 0.833 | **0.800 / 0.967 / 0.869** |

What was wrong in A, found by inspecting each miss:

1. **Identifiers were split.** `ETCH-7` was tokenized as `etch` + `7`, so it matched every
   `ETCH-n` document; `E-4012` and `PN-77410` lost their identity the same way. Fix:
   identifier tokens (`etch-7`, `e-4012`) and, because `ts_rank_cd` has no IDF, a fixed
   ranking bonus for chunks containing an identifier from the question. Question-phrase
   bigrams (什麼, 多少, 怎麼…) are also dropped from queries, since they would otherwise
   outweigh the rare terms.
2. **The embedding model did not understand Chinese.** `nomic-embed-text` is English-centric:
   "密碼最少要幾個字元？" retrieved the staff-shop FAQ. A multilingual model with the same
   768 dimensions (no schema change) lifted vector Recall@5 from 0.70 to 0.87.
3. **Hybrid was worse than its parts in A** (R@1 0.533) because RRF fuses two noisy
   rankings. Once both retrievers are good, hybrid is the best of the three on every metric,
   and its Recall@5 (0.967) shows the two retrievers miss *different* questions.

Vector-only results vary by about one question between identical runs (CPU embedding
numerics), so differences under ~3 points are noise.

## Screenshots

| Answer with citation (source highlighted) | Evaluation dashboard |
|---|---|
| ![](docs/chat-citations.jpg) | ![](docs/eval-metrics.jpg) |

## Design

| Concern | Implementation |
|---|---|
| Ingestion | `POST /docs/upload` stores the file and returns **202 + task id** immediately; a Celery worker parses (PDF/Markdown/TXT), chunks (recursive splitter, 500 chars, 50 overlap), embeds in batches and writes chunks in one transaction. Status `PENDING → PROCESSING → READY/FAILED`, polled by the UI. `acks_late` + idempotent re-ingestion (old chunks are replaced), retries with back-off when the embedding service is down; if the queue itself is down the upload is marked FAILED and returns 503 instead of hanging in PENDING |
| Isolation | Every chunk carries its department; **every** retrieval query is filtered by `department = ANY(own, public)` inside SQL, so another department's text never reaches the LLM. HNSW uses `hnsw.iterative_scan` so filtering does not starve the result set. Documents of other departments return 404 |
| Vector search | pgvector HNSW index (cosine), 768-dim embeddings; vector-only hits below cosine 0.55 are dropped (relevance gate) so "nearest but unrelated" chunks are not sent to the LLM |
| Full-text | PostgreSQL has no Chinese segmenter, so CJK text is indexed as overlapping **bigrams** (as Lucene's CJKAnalyzer does) and stored with the `simple` config in a GIN index; identifiers stay whole |
| Fusion | Reciprocal Rank Fusion, `score = Σ 1/(60 + rank)`: no score normalisation needed between BM25-style ranks and cosine similarities |
| Generation | Top-5 chunks as numbered passages; the system prompt requires `[n]` citations and the exact reply "查無相關資料。" when the passages do not contain the answer; streamed as SSE (`sources` → `token`… → `done`) so the UI shows sources first and text as it is generated |
| Guardrails | Prompt injection: 11 rule families (EN/ZH), on NFKC-normalised text with zero-width characters removed (defeats ｆｕｌｌ-ｗｉｄｔｈ and zero-width evasion). PII: Taiwan ID, mobile numbers, e-mail, card numbers (Luhn-checked to avoid false positives on order numbers); **only the masked query is sent to the LLM and stored** |
| Cache | Redis, key = hash(visible departments, their document *generation*, normalised masked query). Every ingestion bumps its department's generation, so stale answers are never served |
| Observability | `chat_logs` table (masked query, retrieved chunk ids, TTFT, total latency, cache hit, guardrail flag); JSON logs with request id |

## Load test

`loadtest/locustfile.py`, 5 concurrent users for 90 s against the API: 6/9 of tasks ask
one of 4 previously asked questions (cache hits), 1/9 ask a unique question (cache miss,
a nonce defeats the cache), 2/9 list documents. Hit/miss latency is split using the server's
own `cache_hit` flag.

| Request | n | p50 | p95 |
|---|---:|---:|---:|
| chat, cache hit (end to end) | 47 | **16 ms** | **71 ms** |
| chat, cache miss (end to end, CPU LLM, queued) | 3 | 46 s | 71 s |
| document list (during generation) | 14 | 15 ms | 130 ms |

0 failures. The cache turns a ~46 s CPU generation into a ~16 ms lookup (~2,900×);
document listing stays fast while the LLM saturates the CPU, i.e. the async API is not
blocked by generation. Cache-miss throughput is bounded by the single CPU-only model
(only 3 misses completed in 90 s), which is exactly the case the cache exists for.

## Interview notes

1. **Why hybrid retrieval?** Embeddings capture meaning but blur exact tokens: part numbers,
   error codes, tool ids. Full-text nails those but misses paraphrases. The ablation above
   shows they fail on different questions, so fusing them raises Recall@5 to 0.967.
2. **Why RRF instead of a weighted score sum?** Cosine similarity and `ts_rank` live on
   different scales that drift with the corpus; ranks do not. RRF has one robust
   parameter (k = 60).
3. **Why Celery for ingestion?** Parsing and embedding take seconds to minutes; doing it
   inside the request would tie up API workers and time out. The API stays fast (202),
   and the queue absorbs bursts.
4. **How is department isolation guaranteed?** The filter is in the SQL of every
   retrieval path, not in the prompt; the LLM never sees text the user may not read. The
   evaluation asks each department about other departments' confidential facts and checks
   that no foreign chunk is ever retrieved.
5. **Rule-based guardrails can be bypassed. Why use them?** They are a deterministic,
   explainable, sub-millisecond first layer with a measured false-positive rate. The real
   protection is structural: retrieval is permission-filtered, so even a successful
   injection cannot reach other departments' data.
6. **How do you know the system works?** `eval/run_eval.py` measures retrieval (Recall@k,
   MRR per mode), answers (keyword accuracy, citation rate), isolation leaks, guardrail
   block/false-positive rates and latency, and the ablation shows which change caused which gain.
