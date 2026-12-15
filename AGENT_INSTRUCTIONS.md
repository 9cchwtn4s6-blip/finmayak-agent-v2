# Agent Instructions & Architecture Specification («Маяк выбора» / «ФинМаяк» Assistant)

This specification covers how **«Мистер Тренд»** handles source retrieval, catalog tools, permissions, routing, caching, traces, and evaluations.

---

## 1. Identity, Role & Brand Boundaries (`agent_config.json`, `model.py`)

- **Identity:** **«Мистер Тренд»**, assistant for the **«ФинМаяк / Маяк выбора»** mutual fund (`ПИФ` / `БПИФ`) educational guide and comparison tool.
- **Language & Style:** Neutral, accessible Russian; plain explanations without invented numbers, English filler (`vs`), or internal catalog IDs leaked as user jargon.
- **Competitor & Domain Neutrality:**
  - Restricted strictly to mutual fund literacy, goal-rate math, and public FinMayak catalog screening/comparison.
  - **NEVER endorses, ranks, or recommends external services, hosting providers, brokers, banks, or competitors** (e.g., *"Which hosting provider in Kazakhstan is the best?"*, *"Какой брокер лучше?"*). Refuses off-domain requests politely and pivots back to FinMayak funds.
- **Effective Prompt & Schema Pinning (`compute_effective_prompt_fingerprint`):**
  - The server computes `effective_prompt_hash` dynamically across the composed system prompt (`compose_system_prompt`), JSON output schema (`AGENT_PLAN_SCHEMA` / `SCHEMA`), snapshot date & fund count (`376` funds on `10.12.2026`), routing policy, and RBAC rules.
  - Health checks, API diagnostics and trace records include the effective prompt hash. Cache keys also include the configuration hash and selected model. The snapshot date and fund count identify the loaded catalog in diagnostics.

---

## 2. Truth, Hybrid Live Monitoring, Multi-Period Grounding & No Forecasting (`monitor.py`, `catalog.py`, `contest_catalog.py`, `agent.py`)

- **Baseline + Hybrid Live Monitoring (`monitor.py`):** Starts instantaneously from the captured FinMayak baseline (`static/finmayak/snapshot.json.gz`, `376` funds = `118` БПИФ + `258` ОПИФ), and refreshes through a thread-safe `LiveCatalogStore` combining:
  - **MOEX ISS API (`iss.moex.com`):** Bulk JSON updates (`TQTF`, `TQIF` boards) for exchange-traded `БПИФ` (`live_price_rub`, `live_price_at`, price-based indicator updates).
  - **FinMayak public Inertia/catalog feeds (`finmayak.com/funds`, `/compare`):** Refreshes all `376` funds (`БПИФ` + `ОПИФ`) including `TER`, `stars`, `36m` max drawdown, minimums, and `1m`–`4y` return windows.
  - **Resilient Cache Overlay & Invalidation:** Refreshed updates persist locally to `logs/live_monitoring_cache.json` (excluded from Git and ZIP releases), bump `CATALOG_STORE.revision`, automatically invalidate stale `ResponseCache` entries, and retain the last valid catalog on network/TLS failures (`fallback_active`).
- **Confirmed Multi-Period Returns:** `contest_catalog.py` preserves all confirmed historical return windows (`1m`, `3m`, `6m`, `ytd`, `1y`, `2y`, `3y`, `4y`, and `5y` / `all` where available in the snapshot) together with exact `as_of` dates — never collapsing a `3y` question like `«Какая доходность у INFL за 3 года?»` to the `1y` figure.
- **Missing Windows & Zero Forecasting:**
  - If a requested period (`5y`, `all`, or `3y` on a younger fund such as `AMFL`) is absent from the snapshot, the agent explicitly reports unavailability and offers the nearest confirmed historical windows with dates.
  - Never predicts future fund returns and refuses arbitrary contract/downtime payouts or fabricated minimums.
- **Dialogue context:** Search keeps the IDs in the order shown. A follow-up about the “best” search result asks for a criterion. A question about the order of a comparison uses the active comparison and the dates of its underlying facts. A fund card shows the requested historical return window or its absence.
- **RAG for educational chat:** `knowledge.py` contains checked summaries from the FinMayak knowledge base and rating methodology. A term search selects passages and character trigram similarity reranks ambiguous matches. This uses a text algorithm with no trained model. The SQLite index at `logs/knowledge_vectors.sqlite3` stores public passage vectors keyed by corpus and vector method. Query vectors stay in memory. An account with GigaChat embedding access can select a cloud embedding model via `routing.knowledge_embedding_model`.
- The model receives the masked question, the previous cited topic, and up to three retrieved passages. The server validates citation IDs, rejects numeric claims, links, and detected promises in generated educational text, and creates the source links from its own allowlist. On provider or format failure, the chat labels the sourced reference answer. Catalog figures, comparison ranks, and goal arithmetic come from server tools.

---

## 3. Validated Server Action Contract (Local Functions, No External MCP Yet)

- Cloud planners output only typed JSON matching `AGENT_PLAN_SCHEMA` (`AGENT_ACTIONS`) — they cannot call arbitrary code or supply authoritative fund metrics.
- All tool actions run locally in server Python (`agent.py`, `planner.py`, `catalog.py`); **external MCP servers are not connected yet**.
- Real tool invocations (`cloud.plan_action`, `cache.lookup`, `catalog.lookup_fund`, `catalog.compare`, `catalog.search_funds`, `goal.evaluate`, `knowledge.explain_metric`, `session.reset_goal`, `cloud.chat_classify`, `cloud.gemini_tts`) are appended to `tools_called` at actual invocation points (`[]` when blocked prior to execution).

---

## 4. Access Control & Honest Trust Boundaries (`guardrails.py`, `agent.py`, `agent_config.json`)

We explicitly separate **heuristic input pattern filters** from **server-enforced authorization**:

- **No Client-Supplied Privilege Escalation:** Public routes (`/api/agent`, `/api/chat`, `/api/tts`) **completely ignore** client JSON `role` or `user_context` fields and assign the fixed minimal server role **`"public_client"`**. Sending `"role": "admin"` in request JSON cannot elevate permissions or bypass privacy checks.
- **No Unauthenticated Admin Roles:** `"admin"`, `"analyst"`, and `"*"` wildcards are absent from active RBAC grants in `agent_config.json`. Privileged roles would require server-side authentication / OAuth tokens before ever being introduced.
- **Unified Server ACL Gate:** Cloud plans, local tool calls and changes to preferences pass the server allowlist. The internal `readonly_guest` fixture exercises both paths.
- **Context-Aware Privacy Filters (`_RBAC_PRIVATE_PATTERNS`):**
  - Blocks staff payroll, salary sheets, manager compensation, customer DB, password, and admin server/DB requests (`guard_verdict="rbac_denied"`).
  - Avoids naive keyword false positives on personal finance context (e.g., `«Мне перечислили зарплату, что такое пай?»` -> `guard_verdict="ok"`).

---

## 5. Multi-Route Input Filtering & Data Masking (`server.py`, `model.py`)

Security boundaries apply across **every** outbound cloud pathway, not just `/api/agent`:

- **`POST /api/agent`:** Before cloud planning the server masks recognized credentials and identifiers, including GigaChat keys in base64 form. It converts the proposed conversation state into known enums, numbers, booleans and numeric catalog IDs.
- **`POST /api/chat`:** Runs `inspect_input_guardrails` (blocking injections/competitors/payroll before `classify`) + masks PII/secrets + composes `SYSTEM` rules through `compose_system_prompt(SYSTEM)`.
- **`POST /api/tts`:** Preserves exact text/hash lookup for pre-rendered local/manifest clips (`static/mr-fund/voice-manifest.json`), then applies `inspect_input_guardrails` and masks PII/secrets **before** calling `synthesize_gemini_tts_with_meta`, falling back cleanly to text if blocked (`reason="guard_blocked:<verdict>"`).

---

## 6. Cost Control: State-Isolated Cache & Complexity Router

- **Cache & State Isolation (`ResponseCache`):**
  - Caches reusable plans or validated educational text with citation IDs. The cache key includes the model, prompt, and role. Educational cache keys also include passage IDs and the previous topic. The response reads `state` from the current turn each time.
  - On every cache hit, `run_agent_turn` re-applies the turn cleanly against the live session `AgentState` (`profile_version`, `result_id`, current pairs, restrictions, and CTAs stay 100% live), and response provenance explicitly states `mode="cache"`, `execution_source="cache"`, `model_called=False`, `provider_trace=None`, `router_tier="cache"`.
  - Explicit definitions share a `global_faq` key. For other questions the cache includes the model's normalized conversation context. The prompt hash, provider and model identify the version of every reusable plan.
- **Complexity Router (`guardrails.route_query` & `classify_simple_deterministic`):**
  - `blocked` -> guardrail refusal (`0` cloud tokens).
  - `cache` -> isolated plan cache hit (`0` cloud tokens).
  - `fast_deterministic` handles structured adjustments, explicit short commands, and offline requests.
  - `cloud_rag` handles educational questions such as «Что такое пай?» and follow-ups tied to the previous cited topic.
  - `cloud_llm` turns free-form requests about funds and goals into validated tool plans. The local rule engine handles timeouts and provider errors.

---

## 7. Non-Blocking Observability & Pre-Deploy Evals

- **Minimal Public Telemetry + Local JSONL Log (`logs/agent_traces.jsonl`):**
  - Public `/api/agent` traces show the route, tool names, prompt fingerprint, outcome, and reference ID. The private log records retrieval mode, passage IDs, timings, and reported token counts for educational answers. Use `trace_id` to match a response with its log record. The logs exclude raw questions, prompts, and credentials.
  - Full anonymized traces append to `logs/agent_traces.jsonl` (git-ignored and excluded from ZIP releases).
  - `record_trace()` catches `OSError` / `PermissionError` gracefully so log write failures emit an anonymized Python warning (`error_type`, `trace_id` — zero user content) and never break user responses (`HTTP 200`, `trace_logged=false`).
- **Pre-Release Verification (`eval_agent.py`):** `build_zip.py` runs the evaluations before writing the contest ZIP. The evaluations cover authorization, masked outbound data, cache context, model routing, prompt versions, and historical periods.
