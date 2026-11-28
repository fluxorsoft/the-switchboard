"""Chapter 24: the bird's-eye view. A little traffic from all three teams, then the numbers the Grafana dashboard
"Fernhollow: bird's-eye view" shows, read from the same sources (PostgreSQL and Prometheus).

  make lab CH=24 GW=litellm   (the dashboard reads LiteLLM's records; MLflow's and APISIX's panels fill in when
                              their labs have run, because the records stay in PostgreSQL and Prometheus)

Open http://localhost:3000 (admin, GRAFANA_ADMIN_PASSWORD from .env), folder The Switchboard. About 25 small calls.
"""
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import PROMPTS, chat, embed, gateway, header, need_gateway, prometheus, sql, stamp  # noqa: E402

name = need_gateway(sys.argv, allowed=("litellm",))
gw = gateway(name)
random.seed(28)
stamp()
header("1. Traffic: Ask Fern's customers, the cards assistant and the mortgage helper")
plan = ([("ask-fern", PROMPTS[k]) for k in ("clean", "howto", "advice", "offtopic", "clean", "howto", "account",
                                             "card", "injection", "clean")] +
        [("cards-assistant", t) for t in ("Draft a polite reply to a customer whose card payment was declined.",
                                          "Customer disputes a payment of 20 pounds. Draft a two-line reply.",
                                          "Card 4111 1111 1111 1111 was declined, why?")] +
        [("mortgage-helper", "Summarise in one line: a two-year fixed rate then the standard variable rate.")] * 2)
counts = {}
for app, text in plan:
    extra = {"guardrails": ["fern-armor"]} if "Ignore" in text else None
    r = chat(gw, text, app=app, max_tokens=80, extra=extra)
    counts[(app, r.status)] = counts.get((app, r.status), 0) + 1
    time.sleep(random.uniform(0.5, 2.0))
for _ in range(3):
    embed(gw, "How do I report a lost card?", app="mortgage-helper")
r = chat(gw, PROMPTS["clean"], model="fern-broken")
counts[("ask-fern (fern-broken)", r.status)] = 1
for (app, status), n in sorted(counts.items()):
    print(f"  {app:<24} HTTP {status}: {n}")

header("2. The bird's-eye numbers (today, from LiteLLM_SpendLogs), as the dashboard shows them")
time.sleep(65)   # LiteLLM writes spend rows in batches
q = ("select coalesce(team_id,'(none)'), count(*), sum((status='failure')::int), "
     "sum((metadata->'guardrail_information' @> '[{\"guardrail_status\": \"guardrail_intervened\"}]')::int), "
     "round(sum(spend)::numeric, 6), round(percentile_cont(0.95) within group (order by request_duration_ms) "
     "filter (where status='success')) from \"LiteLLM_SpendLogs\" where \"startTime\" >= current_date "
     "group by 1 order by 2 desc")
print(f"  {'team':<14} {'calls':>5} {'failed':>6} {'guardrail blocks':>17} {'USD':>10} {'p95 ms':>7}")
for t, n, f, g, usd, p95 in sql("litellm", q):
    print(f"  {t:<14} {n:>5} {f:>6} {g:>17} {usd:>10} {p95 or '-':>7}")
fb = sql("litellm", "select count(*) from \"LiteLLM_SpendLogs\" where \"startTime\" >= current_date and "
                    "(metadata->>'attempted_fallbacks')::int > 0")[0][0]
print(f"  calls answered by a fallback today: {fb}")
for res in prometheus("sum(litellm_deployment_cooled_down_total)"):
    print(f"  model deployments cooled down since the gateway started (Prometheus): {res['value'][1]}")
