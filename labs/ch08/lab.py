"""Chapter 8: Apache APISIX, an API gateway that learnt AI. Ask Fern calls it with its consumer key (apikey header).

Needs make apisix-up (which ran make token). About 5 small calls.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
import yaml_lite  # noqa: E402
from fern import ENV, PROMPTS, ROOT, chat, embed, gateway, header, line, stamp  # noqa: E402

gw = gateway("apisix")
stamp()

header("1. What the route file holds (compose/apisix/apisix.yaml.tmpl, rendered by make token)")
routes, consumers, groups = yaml_lite.summary(ROOT / "compose" / "apisix" / "apisix.yaml.tmpl")
print(f"  {len(routes)} routes: {', '.join(routes)}")
print(f"  {len(consumers)} consumers (apps): {', '.join(consumers)}; consumer groups (teams): {', '.join(groups)}")

header("2. Ask Fern v1 through APISIX: the OpenAI-style call, with the alias in \"model\"")
r = chat(gw, PROMPTS["clean"])
print(line("fern-fast (ask_fern)", r))

header("3. Streaming")
r = chat(gw, PROMPTS["howto"], stream=True)
print(line("fern-fast, stream", r, f"first words {r.ttft:.2f}s, {r.chunks} chunks " if r.ok else ""))

header("4. Embeddings")
r = embed(gw, PROMPTS["howto"])
print(f"  fern-embed: HTTP {r.status} {r.seconds:.2f}s, "
      f"{len(r.body['data'][0]['embedding']) if r.ok else 0} numbers, usage {r.body.get('usage') if r.ok else r.error()}")

header("5. No key, and an alias with no route")
print(line("no key", chat(gw, PROMPTS["health"], app=None, system=None)))
print(line("model fern-unknown", chat(gw, PROMPTS["health"], model="fern-unknown", system=None)))

header("6. The token in the route file: when it was rendered, and how long it lasts")
info = requests.get("https://oauth2.googleapis.com/tokeninfo", timeout=30, params={"access_token": next(
    l.split("Bearer ")[1].split('"')[0] for l in (ROOT / ".run/apisix/apisix.yaml").read_text().splitlines()
    if "Bearer " in l)}).json()
print(f"  the token expires in {int(info.get('expires_in', 0)) // 60} minutes; scope {info.get('scope', '')[:60]}")
print("  run make token again before then; APISIX re-reads the file within seconds, with no restart")
