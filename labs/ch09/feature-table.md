# Chapter 9: the three gateways side by side, every cell checked

LiteLLM v1.111.0 (open source, no licence key), MLflow 3.18.0 AI Gateway, Apache APISIX 3.21.0, all calling Gemini on
Vertex AI, run live on 28 November 2026. **L** = run live in these labs (the file named is the evidence), **S** = read
in the pinned release's own code, **D** = the project's documentation.

| Feature | LiteLLM v1.111.0 | MLflow 3.18.0 AI Gateway | Apache APISIX 3.21.0 |
|---|---|---|---|
| OpenAI-compatible chat | yes (L: `ch09/litellm.out.txt`) | yes, `/gateway/mlflow/v1/chat/completions` with model = endpoint name (L: `ch09/mlflow.out.txt`) | yes, the alias in `model` picks the route through `post_arg.model` (L: `ch09/apisix.out.txt`) |
| Embeddings | yes, tokens and cost recorded (L: `ch06`) | yes, on `/gateway/fern-embed/mlflow/invocations`; tokens reported as null and no cost (L: `ch07`, `ch09`); the OpenAI-style embeddings route answered 400 | yes; `options.model` must be left out (copied into the Vertex body), so a Lua function rewrites the alias (L: `ch08`) |
| Streaming with a usage chunk | yes (L: `ch09`) | yes (L: `ch09`) | yes (L: `ch09`) |
| Caller keys | virtual key per app, model list per key and team; 401, 403 (L: `ch14`) | MLflow users with `--app-name basic-auth` and USE permission per endpoint; 401, 403 (L: `ch07`, `ch14`) | key-auth consumers in consumer groups, consumer-restriction per route; 401, 403 (L: `ch14`) |
| Key rotation | `/key/regenerate` is **Enterprise only** (HTTP 500 says so); new key + delete old works (L: `ch14`) | update-password (L: `ch14`) | change the key, re-render the file (D, and `make token`) |
| Expiring keys | `duration: 5s`: 401 "Expired Key" 7 s later (L: `ch14`) | no (S) | no (key-auth has no expiry; D) |
| Request limits | rpm per key: 429 on the 4th of 3 a minute, with `x-ratelimit-*` headers (L: `ch15`) | **none** (S, D; `ch15/mlflow.out.txt`) | limit-count per consumer group: 429 with `X-RateLimit-*` (L: `ch15`) |
| Token limits | tpm per team: 429 at 2,000 a minute (L: `ch15`) | none | ai-rate-limiting: 429 on the 4th call at 300 tokens a minute (L: `ch15`); not enforced after a fallback (spike) |
| Budgets in USD | per key or team, `max_budget` + `budget_duration`: 422 once spent (L: `ch21`) | budget policy per endpoint or user, alert or reject 429, calendar day in UTC (L: `ch21`) | none (tokens only) |
| Cost tracking | per call in `LiteLLM_SpendLogs`, header `x-litellm-response-cost` (L: `ch06`, `ch21`) | per call on the provider span (`spans.total_cost`); missing for embeddings and for some streamed calls (L: `ch17`, `ch21`) | tokens only; cost = tokens x your price list (L: `ch21/apisix.out.txt`) |
| Fallback on a 404 | yes, `x-litellm-attempted-fallbacks: 1` (L: `ch10`) | yes, `fallback_config` SEQUENTIAL; two provider spans in the trace (L: `ch10`) | yes, only with `fallback_http_statuses: [404]`; error-log line "falling back to backup" (L: `ch10`) |
| Weighted load balancing | yes, 9:3 on weights 3:1 (L: `ch10`) | yes, weights on one endpoint (D; not set up here) | yes, 8:4 on weights 3:1 (L: `ch10`) |
| Timeouts | per model: 408 after 0.2 s, then fallback (L: `ch11`) | not configurable per endpoint (S) | one timeout for the whole plugin: 502 after 0.5 s, no fallback possible (L: `ch11`) |
| Retries | per request; a 404 is not retried, a timeout is, with a pause (3 tries of 0.2 s took 5.7 s) (L: `ch11`) | via fallback attempts only (S) | `max_retries` across instances (S) |
| Response cache | in memory or Redis, per request; second call $0 (L: `ch12`) | **none** (S: `ch03/lab.out.txt`) | ai-cache with Redis, `X-AI-Cache-Status: HIT` (L: `ch12`) |
| Guardrails, managed | Model Armor in and out (L: `ch16`) | none built in | AWS and Aliyun moderation, Lakera (S); not run |
| Guardrails, your own code | Python CustomGuardrail in, out and in streams (L: `ch17`) | **no code**: an LLM judge only; one extra model call (about $0.00023) per request; missed an account number in an earlier message (L: `ch17/mlflow.out.txt`) | Lua serverless function, before the model only (L: `ch17`); ai-prompt-guard regex (L: `ch16`) |
| Guardrail verdict in the log | every call: `guardrail_information` with status (L: `ch20`) | judge rationale in the error; judge calls traced (L: `ch17`) | a 400 line in the audit log (L: `ch19`) |
| Logs: prompt text kept? | no, by default (`store_prompts_in_spend_logs`) (L: `ch19`, S) | **yes**: the trace keeps the request and answer, card number included (L: `ch19/mlflow.out.txt`) | no: file-logger writes only the fields you name (L: `ch19`) |
| One id through a fallback | yes: the app's `x-litellm-call-id` is the row's id (L: `ch20`) | no: the app's id is not in the trace (L: `ch20`) | yes, with the request-id plugin: `X-Request-Id` kept and logged (L: `ch20`) |
| Metrics | Prometheus `/metrics` (needs a key), 93 metric names (L: `ch19`) | usage page in the UI (L: screenshots) | Prometheus LLM token and latency metrics per route, consumer, model (L: `ch19`) |
| Admin UI | yes, `/ui` (screenshots) | yes, the MLflow UI's AI Gateway pages (screenshots) | none in the open-source image; Grafana instead |
| Prompt management | yes, Prompts page and `/prompts`, no licence (L: `docs/live-test-2026-11-28.md`) | prompt registry (D; not run) | ai-prompt-template plugin (S; not run) |
| Google credentials | ADC file (L) | ADC through `default_chain`, nothing stored (L: `ch07`) | no ADC: a one-hour token in the route file (`make token`) (L: `ch08`) |
| Memory on a laptop | about 1.1 GiB with one worker (L) | about 450 MiB with jobs off (L) | about 70 MiB, plus Redis 6 MiB (L) |
| Licence | MIT, except `litellm/enterprise/` (BerriAI Enterprise licence; `ch03/lab.out.txt`) | Apache 2.0 (D) | Apache 2.0 (D) |

Why this differs from vendor tables: MLflow's own comparison lists "Rate limiting: yes" (it has budgets, not rate
limits) and "Guardrails: Enterprise only" for LiteLLM (its open-source build ran Model Armor and a custom Python
guardrail here with no licence).
