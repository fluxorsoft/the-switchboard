"""Chapter 9: the same five calls through each gateway. Run it once per gateway:

  make litellm-up && make lab CH=09 GW=litellm
  make mlflow-up  && make lab CH=09 GW=mlflow
  make apisix-up  && make lab CH=09 GW=apisix

The five calls: a chat, a streamed chat, an embedding, a model that fails (the gateway must fall back), and a call
with no credentials (the gateway must refuse). labs/ch09/feature-table.md holds the table built from these runs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import PROMPTS, chat, embed, gateway, header, line, need_gateway, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
stamp()
header(f"The same five calls through {name}")
results = []

r = chat(gw, PROMPTS["clean"])
print(line("1 chat fern-fast", r))
results.append(("chat", r.ok))

r = chat(gw, PROMPTS["howto"], stream=True)
print(line("2 stream fern-fast", r, f"first words {r.ttft:.2f}s, {r.chunks} chunks, usage in stream: "
                                    f"{'yes' if r.usage[0] else 'no'} " if r.ok else ""))
results.append(("streaming", r.ok and r.chunks > 1))

r = embed(gw, PROMPTS["howto"])
n = len(r.body["data"][0]["embedding"]) if r.ok else 0
tok = (r.body.get("usage") or {}).get("prompt_tokens") if r.ok else None
print(f"{'3 embed fern-embed':<26} {r.status} {r.seconds:6.2f}s  {n} numbers, tokens reported: {tok}"
      + ("" if r.ok else f"  {r.error()}"))
results.append(("embeddings", r.ok and n > 0))

r = chat(gw, PROMPTS["clean"], model="fern-broken")
print(line("4 fern-broken (fallback)", r))
fb = r.headers.get("x-litellm-attempted-fallbacks")
if fb:
    print(f"  x-litellm-attempted-fallbacks: {fb}, x-litellm-model-group: {r.headers.get('x-litellm-model-group')}")
results.append(("fallback", r.ok))

r = chat(gw, PROMPTS["health"], app=None)
print(line("5 no credentials", r))
results.append(("refuses a caller with no credentials", r.status in (401, 403)))

header("Result")
for what, ok in results:
    print(f"  {what:<38} {'PASS' if ok else 'FAIL'}")
