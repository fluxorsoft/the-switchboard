"""Chapter 10: routing and fallbacks, with a model failing on purpose.

  make lab CH=10 GW=litellm   (or mlflow, or apisix)

fern-broken asks for Gemini 3.5 Flash-Lite in us-central1, where it is not served (Vertex answers 404). The gateway
must move on to fern-backup's model. fern-split shares one alias between two models, three to one (LiteLLM and
APISIX; MLflow splits traffic by weight on one endpoint, which this lab does not set up). About 20 small calls.
"""
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import PROMPTS, chat, gateway, header, line, need_gateway, sql, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
stamp()

header("1. The normal path: fern-fast answers")
r = chat(gw, PROMPTS["clean"])
print(line("fern-fast", r))
normal = r.seconds

header("2. A model failing on purpose: fern-broken, three times")
for k in range(3):
    r = chat(gw, PROMPTS["clean"], model="fern-broken")
    extra = ""
    if name == "litellm":
        extra = (f"fallbacks tried {r.headers.get('x-litellm-attempted-fallbacks')}, "
                 f"answered by group {r.headers.get('x-litellm-model-group')} ")
    print(line(f"fern-broken {k + 1}", r, extra))
print(f"  the customer still got an answer; the failed first try cost about {r.seconds - normal:+.2f}s "
      "against the normal call (no tokens: the 404 is free)")

if name == "litellm":
    header("3. The same call with fallbacks switched off for this one request (what v0 would have shown)")
    r = chat(gw, PROMPTS["clean"], model="fern-broken", extra={"disable_fallbacks": True})
    print(line("fern-broken, no fallback", r))

if name in ("litellm", "apisix"):
    header("4. Load balancing: fern-split, 12 calls, weights 3 (3.5 Flash-Lite) to 1 (3.1 Flash-Lite)")
    seen = collections.Counter()
    for k in range(12):
        r = chat(gw, PROMPTS["health"], model="fern-split", system=None, max_tokens=5)
        model = r.model
        if name == "litellm":   # LiteLLM returns the alias; the deployment's address names the real model
            base = r.headers.get("x-litellm-model-api-base", "")
            model = "3.1-flash-lite" if "3.1-flash-lite" in base else "3.5-flash-lite" if base else "?"
        seen["3.1-flash-lite" if "3.1" in str(model) else "3.5-flash-lite"] += 1
    print(f"  answered by: {dict(seen)} (expected about 9 and 3)")

if name == "mlflow":
    import time
    time.sleep(5)
    header("3. MLflow: the proof is in the trace. The spans of the last fern-broken call")
    rows = sql("mlflow", "select s.name, s.status, round(s.duration_ns / 1e6) from spans s where s.trace_id = (select "
                         "t.request_id from trace_info t join experiments e on e.experiment_id = t.experiment_id where "
                         "e.name = 'gateway/fern-broken' order by t.timestamp_ms desc limit 1) order by s.start_time_unix_nano")
    for n, st, ms in rows:
        print(f"  span {n:<52} {st:<6} {ms} ms")

if name == "apisix":
    import subprocess
    header("5. APISIX: the proof is in its error log")
    log = subprocess.run(["docker", "logs", "--since", "3m", "switchboard-apisix"], capture_output=True, text=True,
                         timeout=60)
    lines = [ln for ln in (log.stdout + log.stderr).splitlines() if "falling back" in ln]
    for ln in lines[-3:]:
        print("  " + ln[ln.find("[lua]"):][:200])
