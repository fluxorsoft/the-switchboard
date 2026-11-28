"""The smoke test of one gateway URL: the checks every deploy must pass before it gets traffic (Chapters 28 and 29).

    python deploy/gcp/smoke.py              the live service
    python deploy/gcp/smoke.py candidate    the revision tagged "candidate" (no traffic yet)

It calls with the ci-smoke key (a LiteLLM key in team platform with a USD 0.05 budget; SMOKE_KEY in GitHub Actions)
and exits 1 if any check fails. Seven checks, three tiny model calls, about USD 0.0002.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "labs" / "common"))
import requests  # noqa: E402
from cloud import gateway, id_token  # noqa: E402
from fern import PROMPTS, chat, embed, header, line, stamp  # noqa: E402

gw = gateway()
if len(sys.argv) > 1 and sys.argv[1] == "candidate":
    gw.base = gw.base.replace("https://", "https://candidate---")
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{': ' + detail if detail else ''}", flush=True)


stamp()
header(f"Smoke test of {gw.base}")
r = requests.get(gw.base + "/health/liveliness", timeout=60)
check("Cloud Run refuses a call with no Google ID token", r.status_code in (401, 403), f"HTTP {r.status_code}")
r = requests.get(gw.base + "/health/liveliness", headers={"X-Serverless-Authorization": f"Bearer {id_token()}"},
                 timeout=300)
check("the gateway is alive (ID token, no LiteLLM key needed)", r.status_code == 200, f"HTTP {r.status_code}")
r = chat(gw, PROMPTS["health"], app=None, max_tokens=5)
check("LiteLLM refuses a call with no key", r.status == 401, f"HTTP {r.status}")
r = chat(gw, PROMPTS["health"], app="ci-smoke", max_tokens=20)
group, fb = r.headers.get("x-litellm-model-group"), r.headers.get("x-litellm-attempted-fallbacks") or "0"
print("  " + line("fern-fast", r))
check("fern-fast answers by itself (no fallback)", r.ok and group == "fern-fast" and fb == "0",
      f"HTTP {r.status}, model group {group}, fallbacks tried {fb}")
r = chat(gw, PROMPTS["health"], model="fern-backup", app="ci-smoke", max_tokens=20)
print("  " + line("fern-backup", r))
check("fern-backup answers", r.ok, f"HTTP {r.status}")
r = embed(gw, PROMPTS["clean"], app="ci-smoke")
n = len(r.body["data"][0]["embedding"]) if r.ok else 0
check("fern-embed answers", r.ok and n > 0, f"HTTP {r.status}, {n} numbers")
r = chat(gw, PROMPTS["card"], app="ci-smoke", max_tokens=20)
check("fern-pii blocks a card number before the model sees it", r.status == 400, f"HTTP {r.status} {r.error()[:80]}")
print(f"\n{sum(results)} of {len(results)} checks passed")
sys.exit(0 if all(results) else 1)
