"""Chapter 29: what the live gateway is doing right now, in a few lines (labs/ch29/run.sh calls it between steps).

    python labs/ch29/probe.py [calls]

Prints the database state the serving revision reports and its LiteLLM version (a response header), then sends Ask Fern's clean question
`calls` times (default 5) and counts which model group answered and how many needed a fallback.
"""
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from cloud import gateway, id_token  # noqa: E402
from fern import PROMPTS, chat, cost  # noqa: E402

n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
gw = gateway()
r = requests.get(gw.base + "/health/readiness", headers={"X-Serverless-Authorization": f"Bearer {id_token()}"},
                 timeout=300)
body = r.json() if r.ok else {}
print(f"  readiness: HTTP {r.status_code}, database {body.get('db')}")
groups, fallbacks, secs, usd, errors, versions = Counter(), 0, [], 0.0, Counter(), Counter()
for _ in range(n):
    r = chat(gw, PROMPTS["clean"], max_tokens=60)
    if r.ok:
        groups[r.headers.get("x-litellm-model-group")] += 1
        fallbacks += int(r.headers.get("x-litellm-attempted-fallbacks") or 0) > 0
        usd += cost(r.model, *r.usage)
    else:
        errors[r.status] += 1
    secs.append(r.seconds)
    versions[r.headers.get("x-litellm-version")] += 1
print(f"  LiteLLM version (header x-litellm-version): {dict(versions)}")
print(f"  {n} calls: answered by {dict(groups) or 'nobody'}; {fallbacks} needed a fallback; errors {dict(errors) or 'none'}; "
      f"median {statistics.median(secs):.2f} s; USD {usd:.6f}")
