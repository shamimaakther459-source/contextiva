# Contextiva — Change AI, keep your memory

> Renamed Dec 24, 2026 (formerly Evermind) after finding an existing
> same-field EverMind AI company. GitHub repo renamed to contextiva;
> Facebook Page rename submitted, in review.

Portable, user-controlled memory for AI assistants and agents. Save
preferences, decisions and context once; recall them in any model — with
contradiction checks and JSON export instead of lock-in.
**Early prototype, building in public. Self-host in 30 seconds, $0.
No hosted billing yet.**

The portable memory layer for AI apps and agents, worldwide. Save what your AI
learns about each user once; recall it in any tool or model — no re-explaining,
no lock-in. English-first, multilingual (incl. Bangla/code-mixed), self-hostable.

Original $0 local prototype. Python stdlib + SQLite.

## Run
Needs Python 3.10+ only — no installs, no API key, no account.
```sh
cd supermemory-copy        # this folder (working name)
python3 app.py            # then open http://127.0.0.1:8765  (Ctrl+C to stop)
python3 examples/demo.py  # in another terminal: add + search + profile
python3 -m unittest discover -s tests -v
```
Optional auth: `CONTEXTIVA_API_KEY=secret python3 app.py` then send
`Authorization: Bearer secret`. DB path: `CONTEXTIVA_DB=/path/file.db`.

## Mobile app (PWA)
Open `http://127.0.0.1:8765/app.html` on a phone (same Wi-Fi/hosted HTTPS for
install): **Install app** button on Android/Chrome, Share → Add to Home Screen
on iPhone. Installable, offline shell, on-phone memory that survives reload,
add/search/delete/export, Bangla included. No app-store fee, no password.

## API
- `GET /health`
- `POST /v1/namespaces/{ns}/memories`  `{"content":"...","metadata":{},"custom_id":"optional"}`
- `GET /v1/namespaces/{ns}/memories`
- `DELETE /v1/namespaces/{ns}/memories/{id}`
- `POST /v1/namespaces/{ns}/search`  `{"query":"...","limit":5,"mode":"hybrid|lexical|semantic"}`
- `GET /v1/namespaces/{ns}/profile`

Namespaces isolate users/agents/projects. Early prototype — no hosted
billing yet; planned free tier first.

## Extra top features (v0.2)
- **Decay + importance**: auto importance (or pass `importance` 0–1); effective
  importance decays exponentially — trivial notes fade in days, important facts
  last ~a year; recall strengthens memory. `GET .../decay`,
  `POST .../prune {"threshold":0.05,"dry_run":true}`.
- **Contradiction detection**: add response includes `contradictions[]`
  (same subject/different value, negation flip, opposite preference);
  `GET .../contradictions` scans the namespace.
- **Time-travel query**: every version is kept; `POST .../search
  {"query":"...","as_of":<unix_ts>}` answers as memory stood then.
- **Portable export/import**: `GET .../export` → `contextiva.portable.v1` JSON
  (memories + version history); `POST .../import {"data":{...},"mode":"merge|replace"}`
  moves memory between tools/hosts with history intact — no lock-in.

## v0.3 — semantic, MCP, SDKs, connectors
- **Local semantic search ($0, offline)**: `embeddings.py` concept-vector
  embedder (English+Bangla+romanized synonyms, char trigrams, cosine).
  Honest limit: not a neural model — swap-in point documented. Hybrid is
  default; hits carry `lexical_score` + `semantic_score`.
- **MCP server**: `python3 mcp_server.py` (stdio JSON-RPC, 8 tools:
  add/search/context/profile/contradictions/graph/export/delete).
- **SDKs**: `sdk/python/contextiva.py` (stdlib), `sdk/js/contextiva.js`
  (zero-dep fetch, Node 18+/browser). Not published anywhere yet.
- **Connectors prep**: `connectors/` — Web/GitHub/Notion/Drive/Gmail
  normalizers + chunk/dedupe/ingest pipeline, tested offline.
  No account connected yet.

## Benchmark
Honest local retrieval benchmark (accuracy/latency/portability, before/after
fixes, competitor claims with caveats): see `BENCHMARK.md`, run
`python3 bench/benchmark.py`. Not comparable to LongMemEval/LoCoMo answer
scores — different test.

## Credits
- **Wakthi Anam Sakin** — UI/UX design, frontend, backend, coder.

## Roadmap
- [x] Local memory API + semantic/hybrid search, contradiction check, export/import
- [x] MCP server (8 tools), Python/JS SDKs, PWA app
- [ ] Hosted free tier (no card), API keys
- [ ] Live connectors (Drive/Gmail/Notion/GitHub), framework examples

## Licence
AGPL-3.0 — see [LICENSE](LICENSE). Contributions welcome, see
[CONTRIBUTING.md](CONTRIBUTING.md).
