"""Chapter 26: from laptop to Google Cloud. Ask Fern's gateway on Cloud Run, measured.

    CONFIG=labs/ch29/config-retired.yaml bash deploy/gcp/gw.sh canary    first: a candidate revision for the fallback
    python labs/ch26/lab.py          what was deployed, who may call it, a call, a fallback, embeddings, the records
    python labs/ch26/lab.py cold     the first call after the service has scaled to zero (wait 20 minutes first)

About ten small calls, under USD 0.001 in Gemini tokens.
"""
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from cloud import REGION, SERVICE, gateway, gcloud, id_token  # noqa: E402
from fern import PROMPTS, chat, cost, embed, header, line, stamp  # noqa: E402

gw = gateway()
stamp()


if len(sys.argv) > 1 and sys.argv[1] == "cold":
    header("A cold start: the first call after the service has scaled to zero")
    t0 = time.perf_counter()
    r = requests.get(gw.base + "/health/liveliness", headers={"X-Serverless-Authorization": f"Bearer {id_token()}"},
                     timeout=300)
    t1 = time.perf_counter()
    print(f"  /health/liveliness: HTTP {r.status_code} after {t1 - t0:.1f} s (a new instance had to start)")
    r = chat(gw, PROMPTS["clean"])
    print("  " + line("then fern-fast", r))
    r = chat(gw, PROMPTS["clean"])
    print("  " + line("and again, warm", r))
    sys.exit(0)

header("What runs: the Cloud Run service")
svc = json.loads(gcloud("run", "services", "describe", SERVICE, f"--region={REGION}", "--format=json"))
meta, spec = svc["metadata"], svc["spec"]["template"]
c = spec["spec"]["containers"][0]
ann = spec["metadata"]["annotations"]
print(f"  revision:        {svc['status']['latestReadyRevisionName']}")
print(f"  image:           {c['image'].split('/')[-1]}")
print(f"  runs as:         {spec['spec']['serviceAccountName']} (no key file: tokens from the metadata server)")
print(f"  ingress:         {meta['annotations'].get('run.googleapis.com/ingress')}")
print(f"  CPU, memory:     {c['resources']['limits']['cpu']} vCPU, {c['resources']['limits']['memory']}; "
      f"CPU always on: {ann.get('run.googleapis.com/cpu-throttling') == 'false'}")
print(f"  instances:       {ann.get('autoscaling.knative.dev/minScale', '0')} to {ann.get('autoscaling.knative.dev/maxScale')}")
print(f"  Cloud SQL:       {ann.get('run.googleapis.com/cloudsql-instances')} (Unix socket, no authorised networks)")
for e in c.get("env", []):
    src = e.get("valueFrom", {}).get("secretKeyRef")
    if src:
        print(f"  secret env:      {e['name']} <- Secret Manager {src['name']} ({src['key']})")
policy = json.loads(gcloud("run", "services", "get-iam-policy", SERVICE, f"--region={REGION}", "--format=json"))
members = [m for b in policy.get("bindings", []) if b["role"] == "roles/run.invoker" for m in b["members"]]
print(f"  run.invoker on the service: {members or 'nobody beyond project roles'}; "
      f"allUsers: {'YES, PUBLIC' if 'allUsers' in members else 'no'}")

header("Who may call it: two checks, two headers")
r = chat(gw, PROMPTS["health"], app="nobody", max_tokens=5)
print(f"  no ID token, no key:            HTTP {r.status} (Cloud Run refuses; LiteLLM never sees it)")
r = chat(gw, PROMPTS["health"], app=None, max_tokens=5)
print(f"  ID token, no LiteLLM key:       HTTP {r.status} {r.error()[:70]}")
r = chat(gw, PROMPTS["health"], app="sk-not-a-real-key", max_tokens=5)
print(f"  ID token, a made-up key:        HTTP {r.status} {r.error()[:70]}")

header("A call through it: Ask Fern's clean question, five times")
times, spent = [], 0.0
for i in range(5):
    r = chat(gw, PROMPTS["clean"])
    print("  " + line(f"call {i + 1}", r, f"cost header {r.headers.get('x-litellm-response-cost')} "))
    times.append(r.seconds)
    spent += cost(r.model, *r.usage)
print(f"  median {statistics.median(times):.2f} s from this laptop to London, to Gemini on global and back "
      f"(the gateway's own time: header x-litellm-response-duration-ms {r.headers.get('x-litellm-response-duration-ms')})")

header("A fallback: the candidate revision, whose fern-fast names a retired model (no traffic goes to it)")
cand = gateway()
cand.base = cand.base.replace("https://", "https://candidate---")
for i in range(3):
    r = chat(cand, PROMPTS["clean"])
    print("  " + line(f"candidate call {i + 1}", r, f"group {r.headers.get('x-litellm-model-group')}, fallbacks tried "
                      f"{r.headers.get('x-litellm-attempted-fallbacks')} "))
    spent += cost(r.model, *r.usage)
print("  the live revision still answers from fern-fast: the candidate has the tag, not the traffic")

header("Embeddings on the global endpoint")
r = embed(gw, PROMPTS["howto"])
print(f"  fern-embed: HTTP {r.status} in {r.seconds:.2f} s, {len(r.body['data'][0]['embedding']) if r.ok else 0} "
      f"numbers, {r.body.get('usage', {}).get('prompt_tokens') if r.ok else '-'} tokens")

header("The records: spend rows in Cloud SQL, read through the gateway's API")
time.sleep(75)  # LiteLLM writes spend rows in batches, about once a minute
r = requests.get(gw.base + "/spend/logs/v2?page_size=20", headers=gw.auth("admin")[0], timeout=120)
rows = (r.json().get("data") or []) if r.ok else []
if not rows:
    r = requests.get(gw.base + "/spend/logs", headers=gw.auth("admin")[0], timeout=120)
    rows = r.json() if r.ok and isinstance(r.json(), list) else []
print(f"  /spend/logs: HTTP {r.status_code}, {len(rows)} rows")
for row in rows[:6]:
    print(f"  {str(row.get('startTime'))[:19]}  {row.get('metadata', {}).get('user_api_key_alias') or row.get('api_key', '')[:8]:<16}"
          f" team {row.get('team_id') or '-':<14} {row.get('model_group') or row.get('model'):<12} "
          f"{row.get('status', '')} tokens {row.get('prompt_tokens')}/{row.get('completion_tokens')} "
          f"USD {float(row.get('spend') or 0):.7f}")
print(f"\nmeasured Gemini cost of this lab: ${spent:.6f}")
