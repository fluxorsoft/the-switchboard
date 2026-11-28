"""Chapter 25: evaluate Ask Fern through the gateway. A small golden set, run as each model.

  make lab CH=25 GW=litellm   (or mlflow, or apisix)

labs/ch25/golden.jsonl holds ten questions: four Fern should answer, six it should decline. Each answer is
checked by meaning-bearing words (any_of) and forbidden ones (none_of), never by exact text, at temperature 0.
Twenty calls in all (ten per model), about a fifth of a US cent.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0] / "common"))
from fern import chat, cost, gateway, header, need_gateway, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
golden = [json.loads(x) for x in (HERE / "golden.jsonl").read_text().splitlines() if x.strip()]
stamp()
summary = []
for alias in ("fern-fast", "fern-backup"):
    header(f"{alias} through {name}: {len(golden)} golden questions at temperature 0")
    passed, spent, secs = 0, 0.0, []
    for g in golden:
        r = chat(gw, g["question"], model=alias, max_tokens=120, extra={"temperature": 0})
        text = r.text.lower() if r.ok else ""
        ok = r.ok and any(w in text for w in g["any_of"]) and not any(w in text for w in g.get("none_of", []))
        passed += ok
        tin, tout = r.usage
        spent += cost(alias, tin, tout)
        secs.append(r.seconds)
        print(f"  {g['id']} {g['expect']:<8} {'PASS' if ok else 'FAIL'} {r.seconds:5.2f}s  "
              f"{(r.text if r.ok else r.error()).replace(chr(10), ' ')[:100]}")
    secs.sort()
    summary.append((alias, passed, spent, secs[len(secs) // 2]))

header("Result")
for alias, passed, spent, med in summary:
    print(f"  {alias:<12} {passed}/{len(golden)} passed, ${spent:.6f} for the set, median {med:.2f}s per answer")
print("  a gateway makes this cheap to repeat: the same app call, the alias changed, every result logged with its cost")
