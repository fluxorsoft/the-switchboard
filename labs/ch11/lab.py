"""Chapter 11: retries, timeouts and streaming: what the customer sees while the gateway works.

  make lab CH=11 GW=litellm   (or apisix; MLflow has no per-endpoint timeout setting, so it shows streaming only)

fern-slow is fern-fast with a timeout far too short to answer in (200 ms). About 15 small calls.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import PROMPTS, chat, gateway, header, line, need_gateway, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
LONG = "Explain in about 150 words how to pay in a cheque with the Fernhollow app."
stamp()

if name in ("litellm", "apisix"):
    header("1. A timeout: fern-slow gives the model 200 ms")
    r = chat(gw, PROMPTS["clean"], model="fern-slow")
    print(line("fern-slow", r, f"answered by {r.headers.get('x-litellm-model-group', r.model)} "))
    if name == "litellm":
        print("  LiteLLM gave up on fern-slow after 0.2 s and moved to fern-backup (a fallback on timeout)")
        r = chat(gw, PROMPTS["clean"], model="fern-slow", extra={"disable_fallbacks": True})
        print(line("fern-slow, no fallback", r))
    else:
        print("  APISIX has one timeout for the whole ai-proxy-multi plugin, so the backup gets 200 ms too")

if name == "litellm":
    header("2. Retries, with fallbacks off: what each try adds to the customer's wait")
    r = chat(gw, PROMPTS["clean"], model="fern-broken", extra={"disable_fallbacks": True, "num_retries": 2})
    print(line("fern-broken, 2 retries", r, f"retries {r.headers.get('x-litellm-attempted-retries')} "))
    r = chat(gw, PROMPTS["clean"], model="fern-slow", extra={"disable_fallbacks": True, "num_retries": 2})
    print(line("fern-slow, 2 retries", r, f"retries {r.headers.get('x-litellm-attempted-retries')} "))
    print("  LiteLLM does not retry a 404 (the model is not there, so trying again cannot help). It does retry a "
          f"timeout, with a pause between tries: 3 tries of 0.2 s kept the customer waiting {r.seconds:.1f} s")

header("3. Streaming against waiting: the same 150-word answer, three times each")
rows = []
for k in range(3):
    s = chat(gw, LONG, stream=True, max_tokens=400)
    w = chat(gw, LONG, max_tokens=400)
    rows.append((s.ttft or 0, s.seconds, w.seconds, s.usage[1], w.usage[1]))
    print(f"  try {k + 1}: streamed: first words {s.ttft or 0:.2f}s, last {s.seconds:.2f}s ({s.chunks} chunks, "
          f"{s.usage[1]} tokens); not streamed: everything at {w.seconds:.2f}s ({w.usage[1]} tokens)")
ttft = sorted(r[0] for r in rows)[1]
full = sorted(r[2] for r in rows)[1]
print(f"  median: the customer reads the first words after {ttft:.2f}s when streamed, against {full:.2f}s "
      "for the whole answer at once")
