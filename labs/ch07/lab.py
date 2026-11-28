"""Chapter 7: the MLflow AI Gateway, inside the MLflow tracking server. Ask Fern logs in as the MLflow user ask-fern.

Needs make mlflow-up (which ran scripts/mlflow_setup.py: secrets, model definitions, endpoints, users).
About 5 small calls.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PROMPTS, chat, embed, gateway, header, line, stamp  # noqa: E402

gw = gateway("mlflow")
admin = ("admin", ENV["MLFLOW_ADMIN_PASSWORD"])
api = gw.base + "/ajax-api/3.0/mlflow/gateway"
stamp()

header("1. What the platform team set up (as admin)")
for s in requests.get(api + "/secrets/list", auth=admin, timeout=30).json().get("secrets", []):
    cfg = s.get("auth_config") or {}
    print(f"  secret {s['secret_name']:<26} provider {s['provider']}, auth_mode {cfg.get('auth_mode')}, "
          f"location {cfg.get('vertex_location')}, stored value: {s.get('masked_value') or '(none)'}")
for e in requests.get(api + "/endpoints/list", auth=admin, timeout=30).json().get("endpoints", []):
    models = [f"{m.get('model_definition', {}).get('model_name')} ({m.get('linkage_type', '?').lower()})"
              for m in sorted(e.get("model_mappings", []), key=lambda m: m.get("linkage_type", ""), reverse=True)]
    print(f"  endpoint {e['name']:<12} usage_tracking {e.get('usage_tracking')}, fallback "
          f"{(e.get('fallback_config') or {}).get('strategy', '-')}, models {models}")

header("2. Ask Fern v1 through MLflow: the OpenAI-style call, with model = the endpoint name")
r = chat(gw, PROMPTS["clean"])
print(line("fern-fast (user ask-fern)", r))
r = chat(gw, PROMPTS["clean"])
print(line("fern-fast, second call", r))
print(f"  provider in the answer: {r.body.get('provider') if isinstance(r.body, dict) else '-'}")

header("3. Streaming")
r = chat(gw, PROMPTS["howto"], stream=True)
print(line("fern-fast, stream", r, f"first words {r.ttft:.2f}s, {r.chunks} chunks " if r.ok else ""))

header("4. Embeddings")
r = embed(gw, PROMPTS["howto"])
print(f"  POST /gateway/fern-embed/mlflow/invocations: HTTP {r.status} {r.seconds:.2f}s, "
      f"{len(r.body['data'][0]['embedding']) if r.ok else 0} numbers, usage {r.body.get('usage') if r.ok else r.error()}")
print("  (the OpenAI-style /gateway/mlflow/v1/embeddings route answered 400 \"No endpoint name found\" when tried)")

header("5. No login, and a user that may not use the endpoint")
print(line("no login", chat(gw, PROMPTS["health"], app=None, system=None)))
r = requests.post(gw.base + "/gateway/mlflow/v1/chat/completions", auth=gw.auth("cards-assistant")[1], timeout=60,
                  json={"model": "fern-embed", "messages": [{"role": "user", "content": "hi"}]})
print(f"  cards-assistant asks for fern-embed: HTTP {r.status_code} {r.text[:120]}")
