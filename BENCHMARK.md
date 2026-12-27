# Contextiva Benchmark — honest numbers (22 Dec 2026)

Reproduce: `python3 bench/benchmark.py` (dataset + harness in `bench/benchmark.py`,
raw output `bench/results.json`). $0, local, no LLM judge.

## What this measures — and what it does not
- **Retrieval only**: is the correct ("gold") memory ranked #1 / in top-5?
  Dataset: 30 handcrafted memories + 20 distractors, 30 queries
  (exact 8, paraphrase 10, Bangla 3, cross-lingual 3, AI-tools 2, no-answer 4).
- **Not comparable** to competitor LongMemEval/LoCoMo scores: those measure
  an LLM's *answers* over ~115k-token conversation histories, judged by
  another LLM, with a chosen answer model. Different test, different number.
  Anyone quoting our 90% against their 94% (or vice versa) is faking it.
- Latency is local single-machine (shared CPU, so runs vary — ranges given),
  no network. Competitor latency claims are hosted-API numbers.

## Results: before fixes → after fixes (same dataset, same day)
| Metric | Before | After |
|---|---|---|
| Top-1 accuracy (30 queries) | 21/30 (70%) | **27/30 (90%)** |
| Top-5 accuracy | 26/30 (87%) | **30/30 (100%)** |
| Exact | 8/8 | 8/8 |
| Paraphrase (few/no shared words) | 7/10 | 9/10 |
| Bangla | 3/3 | 3/3 |
| Cross-lingual (EN↔BN↔roman) | 1/3 | 1/3 (top-5 3/3) — still weak |
| No-answer queries (must return []) | **0/4** (returned junk) | **4/4** |
| Portability: save in one AI client, recall in 11 others* | 0/11 top-1 | **11/11 top-1** |
| Ingest 1,000 memories | 22.4s | 0.6–0.9s |
| Ingest 10,000 memories | did not finish in 120s | 11–20s |
| Add p95 @10k | — (quadratic) | 1.3–2.2ms |
| Search p50 @100 / @1k / @10k | 13ms / 128ms / — | 0.2ms / 1.3–2.1ms / 8.8–16.6ms |
| Search p95 @10k | — | 72–205ms (spikes; shared CPU + WAL commits) |
| Unit tests | 15/15 | 15/15 |

\* Simulated clients (ChatGPT, Gemini, Claude, Grok, DeepSeek, Copilot,
Perplexity, Cursor, LangChain, Codex, OpenCode) via export/import into a
namespace per client, verified both in-process and over HTTP
(save in `chatgpt`, recall #1 in gemini/claude/grok/deepseek/copilot/
perplexity/cursor/langchain at ~1–1.6ms per HTTP search on a tiny DB).
**No live third-party AI API was used** — real integrations need accounts/keys
and Shamima's yes per service. Landing stack row lists these names as
integration targets, not customers.

Remaining failures (gold in top-5, not #1): "mom cheap buy" → roman-Bangla
mother memory outranks English one; "mother red saree" and "মা সস্তা জামা"
cross-lingual ranking. Concept-vector semantics is the ceiling here.

## Faults found by benchmarking and fixed
1. **No-answer queries returned junk** — question words ("what is…") matched
   everything. Fix: stopwords (EN+BN+roman, negation kept) + relevance gate
   (hit must cover >⅓ of query terms by token/concept, or sem ≥ 0.5).
2. **Quadratic ingest** — every add scanned + retokenized all memories for
   contradiction check (1k = 22.4s, 10k > 120s). Fix: in-memory index
   (tokens/embeddings/postings/concepts, DB-validated), contradiction
   candidates only (same subject / stance-sharing), WAL, batch single-commit,
   SQLite indexes. Single-writer assumption documented in code.
3. **Search re-embedded every doc per query** (128ms p50 @1k). Fix: cached
   embeddings/tf/concepts, posting-list candidates, two-stage scoring
   (cosine only for top-300 by lexical+coverage).
4. **Recall inflated importance +0.02/search** — ranking was order-dependent
   and flipped close results (broke portability top-1). Fix: recall only
   refreshes decay clock.
5. **No stemming/normalization** — favourite≠favorite, customers≠customer,
   loves→lov bug caught by tests. Fix: light stemmer + spelling normalization.
6. **Thin concept bridge** — spouse/child/income/allergy/diet/contact/
   breathing/AI-names etc. missing. Fix: expanded EN+BN+roman concepts,
   concept weight 1.6→2.2, coverage bonus in hybrid score.
7. **Silent 10k truncation** in search/export/usage/graph — raised to 100k.
8. Profile top-terms stopwords and graph nonsense entities ("Her", "The")
   fixed via stopwords + entity stoplist.

## Competitor claims (self-reported unless noted — treat as claims)
Checked 22 Dec 2026 via web search; vendor pages move fast, re-verify
before quoting publicly.
- **Supermemory**: claims #1 LongMemEval/LoCoMo/ConvoMem; research page
  numbers seen in search results include LongMemEval-S ~85–94% depending on
  run/answer model, search/traversal sub-300ms p50, ~50ms profiles.
  Independent evals found in search results were lower/mixed (e.g. HaluMem
  extract F1 ~57–66%). Sources: https://supermemory.ai/research/ and
  third-party write-ups found in search (not independently reproduced here).
- **Mem0**: claims LoCoMo 92.5, LongMemEval 94.4, ~7k tokens/query,
  p50 latency 0.88–1.09s — managed platform, proprietary optimizations,
  top-200 retrieval; a third-party rerun reported far lower (~61–64 LoCoMo).
- **Zep**: paper (arXiv:2501.13956) DMR 94.8%, LongMemEval-S 71.2% with
  GPT-4o, median latency 2.58s incl. answer generation, 1.6k context tokens.
- Takeaway: headline accuracy depends on answer model + judge + retrieval
  budget; latency claims mix search-only vs search+answer. Our honest edge
  today is **cost/transparency/portability** ($0 self-host, no meters,
  export/import, instant visibility, Bangla+roman), **not** proven accuracy
  superiority. Do not claim we beat them on performance until we run a
  public benchmark (LongMemEval/LoCoMo) with a stated answer/judge model.

## Next to actually compete on performance
1. Real neural embeddings (local model, $0) behind the existing swap-in point.
2. Run LongMemEval-S harness with a declared answer/judge model; publish
   per-question results like Mem0 does.
3. Cross-lingual ranking: multilingual embedding fixes what concepts can't.
4. Hosted infra (auth, API keys, billing) before any "hire us" claim —
   login/signup are still demo UI.
