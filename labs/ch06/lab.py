"""Chapter 6: LiteLLM in front of Gemini. Ask Fern v1 calls the gateway with its own key, ask-fern.

Needs make litellm-up. About 6 small calls, well under a cent.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PROMPTS, chat, embed, gateway, header, line, mask, saved_keys, stamp  # noqa: E402

gw = gateway("litellm")
key = saved_keys("litellm")["ask-fern"]
stamp()

header("1. Which aliases may the ask-fern key use? (GET /v1/models)")
r = requests.get(gw.base + "/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
print(f"  HTTP {r.status_code}: {', '.join(m['id'] for m in r.json()['data'])}")

header("2. Ask Fern v1: the same OpenAI-style call, now to the gateway")
r = chat(gw, PROMPTS["clean"])
print(line("fern-fast", r))
for h in ("x-litellm-model-group", "x-litellm-model-api-base", "x-litellm-response-cost",
          "x-litellm-response-duration-ms", "x-litellm-key-spend"):
    v = r.headers.get(h, "-")
    print(f"  {h}: {v.split('/projects/')[0] + '/projects/...' if 'projects/' in v else v}")

header("3. Streaming: the words arrive as they are written")
r = chat(gw, PROMPTS["howto"], stream=True)
print(line("fern-fast, stream", r, f"first words after {r.ttft:.2f}s, {r.chunks} chunks "))

header("4. Embeddings with the same key")
r = embed(gw, PROMPTS["howto"])
vec = r.body["data"][0]["embedding"] if r.ok else []
print(f"  fern-embed: HTTP {r.status} {r.seconds:.2f}s, {len(vec)} numbers, "
      f"{r.body.get('usage', {}).get('prompt_tokens') if r.ok else '-'} tokens, "
      f"cost header {r.headers.get('x-litellm-response-cost')}")

header("5. A wrong key, and no key")
print(line("wrong key", chat(gw, PROMPTS["health"], app="sk-not-a-real-key")))
print(line("no key", chat(gw, PROMPTS["health"], app=None)))

header("6. What the gateway now knows about the ask-fern key (GET /key/info, as the platform team)")
info = requests.get(gw.base + "/key/info", params={"key": key},
                    headers={"Authorization": f"Bearer {ENV['LITELLM_MASTER_KEY']}"}, timeout=30).json()["info"]
print(f"  alias {info['key_alias']}, team {info['team_id']}, models {len(info['models'])}, "
      f"spend so far ${info['spend']:.7f}, key {mask(key)}")
print("  (LiteLLM writes spend to PostgreSQL in batches, so a new key shows its spend about a minute later)")

header("7. Where a call can stop (Chapter 3, Figure 3.14): one call stopped at each check, and one that passes")
rows = [("step 2, key check: unknown key", chat(gw, PROMPTS["health"], app="sk-not-a-real-key", system=None)),
        ("step 2, key check: model not allowed", embed(gw, PROMPTS["health"], app="cards-assistant"))]
for _ in range(3):   # the cards-assistant key may send 3 requests a minute (Chapter 15 sets rpm_limit 3)
    chat(gw, PROMPTS["health"], app="cards-assistant", system=None, max_tokens=5)
rows.append(("step 3, limit: 4th request in a minute", chat(gw, PROMPTS["health"], app="cards-assistant", system=None)))
rows.append(("step 4, guardrail in: card number", chat(gw, PROMPTS["card"])))
rows.append(("steps 5 to 9: passes", chat(gw, PROMPTS["clean"])))
for label, r in rows:
    print(f"  {label:<40} HTTP {r.status}  {r.error()[:110] if not r.ok else r.text[:80]}")
