"""Chapter 15: limits. Requests and tokens per minute, per key and per team, and what the 429 looks like.

  make lab CH=15 GW=litellm   rpm_limit 3 on the cards-assistant key; tpm_limit 2,000 on the mortgages team
  make lab CH=15 GW=apisix    limit-count 3 a minute on the cards consumer group; 300 tokens a minute on fern-metered
  make lab CH=15 GW=mlflow    MLflow has no request or token limits: it says so and stops

The limits stay on after the lab (they match the APISIX route file). About 12 tiny calls.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PROMPTS, chat, gateway, header, line, need_gateway, saved_keys, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
DOC = ("Fernhollow two-year fixed mortgage, product sheet. " + "The rate is fixed for two years, then moves to the "
       "standard variable rate. Early repayment charges apply in the fixed period. ") * 40
stamp()

if name == "mlflow":
    print("MLflow 3.18.0's AI Gateway has no request or token rate limits (only budgets in US dollars: Chapter 21).")
    print("Put a gateway with limits in front of it, or use budgets.")
    sys.exit(0)

if name == "litellm":
    admin = {"Authorization": f"Bearer {ENV['LITELLM_MASTER_KEY']}"}
    keys = saved_keys("litellm")
    r = requests.post(gw.base + "/key/update", headers=admin, timeout=30,
                      json={"key": keys["cards-assistant"], "rpm_limit": 3})
    print(f"set rpm_limit 3 on key cards-assistant: HTTP {r.status_code}")
    r = requests.post(gw.base + "/team/update", headers=admin, timeout=30,
                      json={"team_id": "mortgages", "tpm_limit": 2000})
    print(f"set tpm_limit 2000 on team mortgages: HTTP {r.status_code}")

header("1. Requests per minute: the cards assistant sends 5 quick requests (limit 3 a minute)")
for k in range(5):
    r = chat(gw, PROMPTS["health"], app="cards-assistant", system=None, max_tokens=5)
    hdr = {h: r.headers[h] for h in r.headers if "ratelimit" in h.lower() or h.lower() == "retry-after"}
    print(line(f"request {k + 1}", r, f"{hdr} " if hdr else ""))

header("2. Tokens per minute: a long product sheet, summarised again and again")
model, app = ("fern-fast", "mortgage-helper") if name == "litellm" else ("fern-metered", "ask-fern")
limit = "2,000 a minute on the mortgages team" if name == "litellm" else "300 a minute on fern-metered"
print(f"  limit: {limit}")
for k in range(6):
    text = DOC if name == "litellm" else PROMPTS["howto"]
    r = chat(gw, f"Summarise in one sentence: {text}" if name == "litellm" else text, model=model, app=app,
             max_tokens=60)
    print(line(f"call {k + 1}", r))
    if r.status == 429:
        break

header("3. What the 429 looks like to the chatbot, and what Ask Fern should show")
print(f"  status {r.status}; body: {r.error()[:160]}")
print("  Ask Fern shows: \"Fern is busy right now. Please try again in a minute.\" It waits before trying again;"
      " it never retries at once in a loop")
