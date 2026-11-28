"""Chapter 19: observability from zero. What each gateway records out of the box, checked live.

  make lab CH=19 GW=litellm   one row per call in PostgreSQL (LiteLLM_SpendLogs) and Prometheus metrics
  make lab CH=19 GW=mlflow    one trace per call in the experiment gateway/<endpoint>
  make lab CH=19 GW=apisix    one JSON line per call (file-logger) and Prometheus metrics

Each run sends one clean call and one call the guardrail blocks, then shows what was kept, and what was not:
whether the prompt text (with its fake card number) was stored. About 3 small calls.
"""
import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PROMPTS, chat, gateway, header, line, need_gateway, prometheus, sql, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
run = uuid.uuid4().hex[:8]
stamp()

header("Two calls: one clean, one carrying a fake card number")
ok = chat(gw, PROMPTS["clean"], headers={"x-litellm-call-id": f"fern-{run}-clean", "x-request-id": f"fern-{run}-clean"})
print(line("clean", ok))
bad = chat(gw, PROMPTS["card"], headers={"x-litellm-call-id": f"fern-{run}-card", "x-request-id": f"fern-{run}-card"})
print(line("card number", bad))

if name == "litellm":
    header("What LiteLLM wrote to PostgreSQL (LiteLLM_SpendLogs), once its batch writer ran")
    q = ("select litellm_call_id, status, metadata->>'user_api_key_alias', team_id, model_group, model, "
         "prompt_tokens, completion_tokens, round(spend::numeric, 8), request_duration_ms, "
         "messages::text, response::text, metadata->'error_information'->>'error_code', "
         "jsonb_path_query_array(metadata->'guardrail_information', '$[*].guardrail_name')::text, "
         "jsonb_path_query_array(metadata->'guardrail_information', '$[*].guardrail_status')::text "
         f"from \"LiteLLM_SpendLogs\" where litellm_call_id like 'fern-{run}-%' order by \"startTime\"")
    rows = []
    for _ in range(18):
        rows = sql("litellm", q)
        if len(rows) == 2:
            break
        time.sleep(5)
    for r in rows:
        print(f"  {r[0]}: status {r[1]}, key {r[2]}, team {r[3]}, alias {r[4]} -> {r[5]}, tokens {r[6]}/{r[7]}, "
              f"${r[8]}, {r[9]} ms, error code {r[12] or '-'}")
        print(f"      prompt text stored: {r[10]}  answer stored: {r[11]}  guardrails {r[13]} -> {r[14]}")
    print("  store_prompts_in_spend_logs is false in compose/litellm/config.yaml (the default): no prompt or answer"
          " text is kept, so the fake card number is not in the log")
    header("Prometheus: the LiteLLM metrics it scrapes every 15 s (names, and two values)")
    names = requests.get(f"http://127.0.0.1:{ENV.get('PROMETHEUS_PORT', '9090')}/api/v1/label/__name__/values",
                         timeout=30).json()["data"]
    lite = [n for n in names if n.startswith("litellm_")]
    print(f"  {len(lite)} litellm_ metrics, for example: {', '.join(n for n in lite if 'total' in n)[:400]}")
    for res in prometheus("sum by (team) (litellm_spend_metric_total)"):
        print(f"  spend so far, team {res['metric'].get('team', '?')}: ${float(res['value'][1]):.6f}")

elif name == "mlflow":
    header("What MLflow kept: a trace per call, in the experiment gateway/fern-fast")
    admin = ("admin", ENV["MLFLOW_ADMIN_PASSWORD"])
    exp = requests.get(gw.base + "/api/2.0/mlflow/experiments/get-by-name", auth=admin, timeout=30,
                       params={"experiment_name": "gateway/fern-fast"}).json()["experiment"]["experiment_id"]
    time.sleep(3)
    t = requests.post(gw.base + "/api/3.0/mlflow/traces/search", auth=admin, timeout=30,
                      json={"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": exp}}],
                            "max_results": 3, "order_by": ["timestamp_ms DESC"]}).json()
    for tr in t.get("traces", [])[:2]:
        meta = tr.get("trace_metadata") or {}
        print(f"  trace {tr['trace_id'][:14]}...: state {tr.get('state')}, {tr.get('execution_duration')} ")
        print(f"      tokens {meta.get('mlflow.trace.tokenUsage')}, cost {meta.get('mlflow.trace.cost')}")
        print(f"      request preview: {str(tr.get('request_preview'))[:110]}")
    print("  MLflow keeps the request and the answer in the trace (its preview and its spans): the prompt text is"
          " stored. A bank must decide who may read the experiment, and how long traces are kept")

else:
    header("What APISIX wrote: one JSON line per call in logs/fern-audit.log (file-logger)")
    import subprocess
    time.sleep(1)
    out = subprocess.run(["docker", "exec", "switchboard-apisix", "tail", "-n", "2", "logs/fern-audit.log"],
                         capture_output=True, text=True, timeout=30).stdout
    for row in out.splitlines():
        print("  " + json.dumps(json.loads(row)))
    print("  the log format names its fields, so no prompt text is written; the ai-proxy token counts are there")
    header("Prometheus: the APISIX LLM metrics")
    for res in prometheus("sum by (route_id, consumer) (apisix_llm_prompt_tokens)"):
        print(f"  prompt tokens so far, route {res['metric'].get('route_id')}, consumer "
              f"{res['metric'].get('consumer')}: {res['value'][1]}")
