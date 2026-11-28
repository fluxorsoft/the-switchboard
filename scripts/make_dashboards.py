"""Writes the two Grafana dashboards in compose/grafana/dashboards/ (Chapters 8, 19 and 24). Run it after a change:

  python scripts/make_dashboards.py

  - apisix.json:     APISIX's LLM metrics from Prometheus (APISIX has no UI of its own)
  - birds-eye.json:  Fernhollow's bird's-eye view: every AI call, from all three gateways' records, on one page

Every panel reads a real source: LiteLLM_SpendLogs and MLflow's trace tables in PostgreSQL (read-only role
grafana_reader), and Prometheus. Nothing is invented.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "compose" / "grafana" / "dashboards"
PROM = {"type": "prometheus", "uid": "prometheus"}
LPG = {"type": "grafana-postgresql-datasource", "uid": "litellm-pg"}
MPG = {"type": "grafana-postgresql-datasource", "uid": "mlflow-pg"}
_id = 0


def panel(title, kind, ds, targets, x, y, w, h, unit=None, desc="", extra=None):
    global _id
    _id += 1
    p = {"id": _id, "title": title, "type": kind, "datasource": ds, "description": desc,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
         "fieldConfig": {"defaults": {"unit": unit} if unit else {}, "overrides": []}, "options": {}}
    if kind == "stat":
        p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "value", "graphMode": "none",
                        "textMode": "value"}
        p["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": "#2563EB"}
    if kind == "barchart":
        p["options"] = {"orientation": "horizontal", "showValue": "always", "legend": {"showLegend": False}}
    if kind == "timeseries":
        p["fieldConfig"]["defaults"]["custom"] = {"drawStyle": "bars", "fillOpacity": 60, "stacking": {"mode": "normal"}}
    if extra:
        p.update(extra)
    return p


def sqlt(ds, q, fmt="table", ref="A"):
    return {"refId": ref, "datasource": ds, "rawSql": q, "format": fmt, "editorMode": "code", "rawQuery": True}


def promt(expr, legend="", ref="A", instant=False):
    return {"refId": ref, "datasource": PROM, "expr": expr, "legendFormat": legend, "instant": instant,
            "range": not instant}


def text(x, y, w, h, content):
    global _id
    _id += 1
    return {"id": _id, "type": "text", "title": "", "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "options": {"mode": "markdown", "content": content}}


def dashboard(uid, title, panels, desc):
    return {"uid": uid, "title": title, "description": desc, "tags": ["switchboard"], "timezone": "utc",
            "schemaVersion": 41, "time": {"from": "now-6h", "to": "now"}, "refresh": "1m", "panels": panels}


SPEND = '"LiteLLM_SpendLogs"'
TF = '$__timeFilter("startTime")'

# ---- The bird's-eye view ------------------------------------------------------------------------------------------
_id = 0
b = [text(0, 0, 24, 2, "### Fernhollow Bank: every AI call on one page\nLiteLLM's records (PostgreSQL), MLflow's "
                       "traces (PostgreSQL) and APISIX's metrics (Prometheus). Lab data: Fernhollow is invented.")]
stats = [
    ("Calls", f"select count(*) as \"Calls\" from {SPEND} where {TF}", None),
    ("Spend (USD)", f"select sum(spend) as \"Spend\" from {SPEND} where {TF}", "currencyUSD"),
    ("Refused by a guardrail", f"select count(*) as \"Refused\" from {SPEND} where {TF} and metadata->"
                               "'guardrail_information' @> '[{\"guardrail_status\": \"guardrail_intervened\"}]'", None),
    ("Answered by a fallback", f"select count(*) as \"Fallbacks\" from {SPEND} where {TF} and "
                               "(metadata->>'attempted_fallbacks')::int > 0", None),
    ("Failed calls", f"select count(*) as \"Failed\" from {SPEND} where {TF} and status = 'failure'", None),
    ("p95 latency (ms)", f"select percentile_cont(0.95) within group (order by request_duration_ms) as \"p95\" "
                         f"from {SPEND} where {TF} and status = 'success'", "ms"),
]
for k, (t, q, unit) in enumerate(stats):
    b.append(panel(t, "stat", LPG, [sqlt(LPG, q)], k * 4, 2, 4, 4, unit))
b.append(panel("Spend by team (USD), FinOps", "barchart", LPG, [sqlt(LPG,
               f"select coalesce(team_id, '(no team)') as team, sum(spend) as usd from {SPEND} where {TF} "
               "group by 1 order by 2 desc")], 0, 6, 8, 8, "currencyUSD"))
b.append(panel("Calls by app and outcome, platform team", "table", LPG, [sqlt(LPG,
               f"select coalesce(metadata->>'user_api_key_alias', '(no key)') as app, coalesce(team_id, '-') as team, "
               f"count(*) filter (where status = 'success') as ok, count(*) filter (where status = 'failure') as failed, "
               f"round(avg(request_duration_ms) filter (where status = 'success')) as avg_ms, "
               f"round(sum(spend)::numeric, 6) as usd from {SPEND} where {TF} group by 1, 2 order by 3 desc")],
               8, 6, 16, 8))
b.append(panel("Calls every 10 minutes, by outcome", "timeseries", LPG, [sqlt(LPG,
               f"select $__timeGroupAlias(\"startTime\", '10m'), status as metric, count(*) as value from {SPEND} "
               f"where {TF} group by 1, 2 order by 1", fmt="time_series")], 0, 14, 12, 8, extra={"fieldConfig": {
                   "defaults": {"custom": {"drawStyle": "bars", "fillOpacity": 70, "stacking": {"mode": "normal"}}},
                   "overrides": [{"matcher": {"id": "byName", "options": n}, "properties": [
                       {"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
                       for n, c in (("success", "#06B6D4"), ("failure", "#DC2626"))]}}))
b.append(panel("Refusals by team and reason, risk team", "table", LPG, [sqlt(LPG,
               f"select coalesce(team_id, '-') as team, coalesce(g->>'guardrail_name', 'key or limit') as stopped_by, "
               f"metadata->'error_information'->>'error_code' as http, count(*) as calls from {SPEND} "
               f"left join lateral jsonb_array_elements(case when jsonb_typeof(metadata->'guardrail_information') = "
               f"'array' then metadata->'guardrail_information' else '[]'::jsonb end) g on g->>'guardrail_status' = "
               f"'guardrail_intervened' where {TF} and status = 'failure' group by 1, 2, 3 order by 4 desc")],
               12, 14, 12, 8))
b.append(panel("Models: calls, tokens, cost", "table", LPG, [sqlt(LPG,
               f"select model_group as alias, model, count(*) as calls, sum(prompt_tokens) as tokens_in, "
               f"sum(completion_tokens) as tokens_out, round(sum(spend)::numeric, 6) as usd from {SPEND} "
               f"where {TF} and status = 'success' group by 1, 2 order by 3 desc")], 0, 22, 12, 7))
b.append(panel("MLflow AI Gateway: traces and cost by endpoint", "table", MPG, [sqlt(MPG,
               "select e.name as experiment, count(distinct t.request_id) as traces, "
               "round(sum(s.total_cost)::numeric, 6) as usd from trace_info t "
               "join experiments e on e.experiment_id = t.experiment_id left join spans s on "
               "s.trace_id = t.request_id and s.name like 'provider/%' where e.name like 'gateway/%' and "
               "t.timestamp_ms between $__unixEpochFrom()::bigint * 1000 and $__unixEpochTo()::bigint * 1000 group by 1 order by 2 desc")], 12, 22, 12, 7))
b.append(panel("APISIX: tokens by consumer (Prometheus)", "barchart", PROM, [promt(
               "sum by (consumer) (max_over_time(apisix_llm_prompt_tokens[$__range]) + "
               "max_over_time(apisix_llm_completion_tokens[$__range]))", "{{consumer}}", instant=True)],
               0, 29, 12, 7, extra={"transformations": [{"id": "reduce", "options": {"reducers": ["lastNotNull"]}}]}))
b.append(panel("LiteLLM: requests per minute (Prometheus)", "timeseries", PROM, [promt(
               "sum by (requested_model) (rate(litellm_proxy_total_requests_metric_total[5m])) * 60",
               "{{requested_model}}")], 12, 29, 12, 7))

# ---- APISIX's LLM metrics -----------------------------------------------------------------------------------------
_id = 0
a = [text(0, 0, 24, 2, "### Apache APISIX: LLM traffic\nFrom the prometheus plugin on each AI route "
                       "(tokens, latency, by route, consumer and model instance).")]
a.append(panel("Prompt tokens by consumer", "timeseries", PROM, [promt(
    "sum by (consumer) (increase(apisix_llm_prompt_tokens[5m]))", "{{consumer}}")], 0, 2, 12, 8))
a.append(panel("Completion tokens by route", "timeseries", PROM, [promt(
    "sum by (route_id) (increase(apisix_llm_completion_tokens[5m]))", "{{route_id}}")], 12, 2, 12, 8))
a.append(panel("LLM latency, 95th percentile (ms), by model", "timeseries", PROM, [promt(
    "histogram_quantile(0.95, sum by (le, llm_model) (rate(apisix_llm_latency_bucket[5m])))", "{{llm_model}}")],
    0, 10, 12, 8, "ms", extra={"fieldConfig": {"defaults": {"unit": "ms", "custom": {"drawStyle": "line"}},
                                                "overrides": []}}))
a.append(panel("HTTP status codes from APISIX", "timeseries", PROM, [promt(
    "sum by (code) (increase(apisix_http_status[5m]))", "{{code}}")], 12, 10, 12, 8))
a.append(panel("Tokens so far, by consumer and model", "table", PROM, [promt(
    "sum by (consumer, llm_model) (apisix_llm_prompt_tokens)", "", "A", True), promt(
    "sum by (consumer, llm_model) (apisix_llm_completion_tokens)", "", "B", True)], 0, 18, 24, 7,
    extra={"transformations": [{"id": "merge", "options": {}}]}))

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "birds-eye.json").write_text(json.dumps(dashboard(
    "fern-birds-eye", "Fernhollow: bird's-eye view", b, "Every AI call at Fernhollow Bank, from the gateway records"),
    indent=1))
(OUT / "apisix.json").write_text(json.dumps(dashboard(
    "fern-apisix", "APISIX: LLM metrics", a, "Apache APISIX's AI routes, from Prometheus"), indent=1))
print("wrote", ", ".join(p.name for p in sorted(OUT.glob("*.json"))))
