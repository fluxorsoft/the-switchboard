"""Chapter 20: logs, traces and audit. Who asked what, which model answered, how long it took, what it cost.

  make lab CH=20 GW=litellm   per app and team from LiteLLM_SpendLogs; one id through a fallback and a retry; the
                              guardrail verdict on every call; the records survive the gateway being rebuilt
  make lab CH=20 GW=mlflow    the same questions answered from MLflow's traces
  make lab CH=20 GW=apisix    the same from the file-logger lines (request id and consumer on every line)

About 4 small calls; the LiteLLM run also removes and recreates the LiteLLM container (about a minute).
"""
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PROMPTS, ROOT, chat, gateway, header, line, need_gateway, sql, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
run = uuid.uuid4().hex[:8]
stamp()


def wait_rows(q, n):
    for _ in range(18):
        rows = sql("litellm", q)
        if len(rows) >= n:
            return rows
        time.sleep(5)
    return rows


header("1. One id from the app, through a fallback")
rid = f"fern-{run}-fallback"
r = chat(gw, PROMPTS["clean"], model="fern-broken", headers={"x-litellm-call-id": rid, "x-request-id": rid})
print(line("fern-broken", r, f"id back: {r.headers.get('x-litellm-call-id') or r.headers.get('X-Request-Id')} "))

if name == "litellm":
    rows = wait_rows(f"select litellm_call_id, status, metadata->>'original_model_group', model_group, "
                     f"metadata->>'attempted_fallbacks', model from \"LiteLLM_SpendLogs\" where litellm_call_id = '{rid}'", 1)
    for x in rows:
        print(f"  log rows with that id: {len(rows)}; status {x[1]}, asked for {x[2]}, answered by {x[3]} ({x[5]}), "
              f"fallbacks {x[4]}")
    print("  one client request is one row, with the id the app sent: the failed first try is counted in "
          "attempted_fallbacks, not as a row of its own")

    header("2. Who asked what today, per app and team (from LiteLLM_SpendLogs)")
    q = ("select coalesce(metadata->>'user_api_key_alias','(no key)'), coalesce(team_id,'-'), count(*), "
         "sum((status='success')::int), sum((metadata->'error_information'->>'error_code' = '400')::int), "
         "sum(prompt_tokens), sum(completion_tokens), round(sum(spend)::numeric, 6), "
         "round(avg(request_duration_ms) filter (where status='success')) "
         "from \"LiteLLM_SpendLogs\" where \"startTime\" >= current_date group by 1,2 order by 3 desc")
    print(f"  {'app (key)':<22} {'team':<14} {'calls':>5} {'ok':>4} {'400s':>5} {'tokens in':>9} {'out':>6} "
          f"{'USD':>10} {'avg ms':>7}")
    for x in sql("litellm", q):
        print(f"  {x[0]:<22} {x[1]:<14} {x[2]:>5} {x[3]:>4} {x[4]:>5} {x[5]:>9} {x[6]:>6} {x[7]:>10} {x[8] or '-':>7}")

    header("3. The guardrail verdict on every call (metadata.guardrail_information)")
    for k, text in enumerate([PROMPTS["howto"], PROMPTS["account"], PROMPTS["advice"]]):
        chat(gw, text, max_tokens=60, headers={"x-litellm-call-id": f"fern-{run}-verdict-{k}"})
    q = ("select litellm_call_id, status, jsonb_path_query_array(metadata->'guardrail_information', "
         "'$[*] ? (@.guardrail_name == \"fern-pii\").guardrail_mode')::text, "
         "jsonb_path_query_array(metadata->'guardrail_information', "
         "'$[*] ? (@.guardrail_name == \"fern-pii\").guardrail_status')::text "
         f"from \"LiteLLM_SpendLogs\" where litellm_call_id like 'fern-{run}-verdict-%' order by litellm_call_id")
    for x in wait_rows(q, 3):
        print(f"  {x[0]}: {x[1]:<8} fern-pii {x[2]} -> {x[3]}")
    print("  a pass is recorded as well as a block, so the log proves the check ran on every call")

    header("4. The records survive the gateway being rebuilt")
    before = sql("litellm", 'select count(*) from "LiteLLM_SpendLogs"')[0][0]
    print(f"  rows before: {before}. Removing the LiteLLM container and making a new one (make litellm-up) ...")
    t0 = time.time()
    subprocess.run(["docker", "rm", "-f", "switchboard-litellm"], capture_output=True, timeout=120)
    subprocess.run(["make", "litellm-up"], cwd=ROOT, capture_output=True, timeout=600)
    after = sql("litellm", 'select count(*) from "LiteLLM_SpendLogs"')[0][0]
    print(f"  new container up after {time.time() - t0:.0f}s; rows after: {after} (kept in PostgreSQL, volume "
          "switchboard-pgdata)")

elif name == "mlflow":
    admin = ("admin", ENV["MLFLOW_ADMIN_PASSWORD"])
    header("2. The trace of that call")
    exp = requests.get(gw.base + "/api/2.0/mlflow/experiments/get-by-name", auth=admin, timeout=30,
                       params={"experiment_name": "gateway/fern-broken"}).json()["experiment"]["experiment_id"]
    for _ in range(20):   # the trace is written when the call ends; wait until it is finished
        time.sleep(3)
        t = requests.post(gw.base + "/api/3.0/mlflow/traces/search", auth=admin, timeout=30,
                          json={"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": exp}}],
                                "max_results": 1, "order_by": ["timestamp_ms DESC"]}).json()["traces"][0]
        if t.get("state") != "IN_PROGRESS":
            break
    meta = t.get("trace_metadata") or {}
    tags = t.get("tags") or {}
    print(f"  trace {t['trace_id'][:14]}..., state {t.get('state')}, user {meta.get('mlflow.auth.username')}, "
          f"endpoint id {meta.get('mlflow.gateway.endpointId')}")
    print(f"  tokens {meta.get('mlflow.trace.tokenUsage')}, cost {meta.get('mlflow.trace.cost')}")
    print(f"  metadata keys: {', '.join(sorted(meta))[:400]}")
    print(f"  the app's id {rid}: {'found' if rid in json.dumps(t) else 'not in the trace'}")
    header("3. Calls per user today, from MLflow's trace tables")
    q = ("select coalesce(m.value, '(unknown)'), count(*) from trace_info t left join trace_request_metadata m "
         "on m.request_id = t.request_id and m.key = 'mlflow.auth.username' where t.timestamp_ms > "
         "extract(epoch from current_date) * 1000 group by 1 order by 2 desc")
    for x in sql("mlflow", q):
        print(f"  {x[0]:<18} {x[1]} traces")

else:
    header("2. The file-logger lines for that call")
    out = subprocess.run(["docker", "exec", "switchboard-apisix", "grep", rid, "logs/fern-audit.log"],
                         capture_output=True, text=True, timeout=30).stdout
    for row in out.splitlines():
        print("  " + row)
    print(f"  lines with the app's id: {len(out.splitlines())}")
    header("3. Calls per consumer today, from the log")
    out = subprocess.run(["docker", "exec", "switchboard-apisix", "cat", "logs/fern-audit.log"],
                         capture_output=True, text=True, timeout=30).stdout
    per = {}
    for row in out.splitlines():
        d = json.loads(row)
        k = (d.get("consumer") or "(no key)", d.get("status"))
        per[k] = per.get(k, 0) + 1
    for (c, s), n in sorted(per.items()):
        print(f"  {c:<18} status {s}: {n}")
