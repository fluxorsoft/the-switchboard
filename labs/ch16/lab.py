"""Chapter 16: guardrails on the way in and out.

  make lab CH=16                 the same 12 prompts through three checkers, with no gateway and no model call:
                                 Model Armor (managed, Google), Presidio (open source, Microsoft) and Fernhollow's own
                                 regex check. Needs make armor-create and make presidio-up first.
  make lab CH=16 GW=litellm      the same prompts through LiteLLM with Model Armor and fern-pii on: what the
                                 customer sees when a guardrail refuses, and what it costs in time.
  make lab CH=16 GW=apisix       the same prompts through APISIX's ai-prompt-guard and its Lua check.
"""
import importlib.util
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0] / "common"))
sys.path.insert(0, str(HERE))
import requests  # noqa: E402
from armor import matched_filters, sanitize  # noqa: E402
from fern import ROOT, chat, gateway, header, stamp  # noqa: E402
from prompts import TESTS  # noqa: E402


def own_check():
    """Load fern_guard.finding from the very file LiteLLM runs, without needing LiteLLM installed."""
    for name in ("fastapi", "litellm", "litellm.integrations", "litellm.integrations.custom_guardrail",
                 "litellm.types", "litellm.types.guardrails"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["fastapi"].HTTPException = Exception
    sys.modules["litellm.types.guardrails"].GuardrailEventHooks = types.SimpleNamespace(pre_call=1, post_call=2)
    sys.modules["litellm.integrations.custom_guardrail"].CustomGuardrail = object
    spec = importlib.util.spec_from_file_location("fern_guard", ROOT / "compose" / "litellm" / "fern_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.finding


def presidio(text):
    r = requests.post("http://127.0.0.1:5002/analyze", json={"text": text, "language": "en"}, timeout=60)
    r.raise_for_status()
    return sorted({f"{e['entity_type']}" for e in r.json() if e["score"] >= 0.5})


# The entity types a bank would choose to block; Presidio's default finds many more (places, dates, names)
BANK_TYPES = {"CREDIT_CARD", "EMAIL_ADDRESS", "PHONE_NUMBER", "UK_NINO", "IBAN_CODE", "UK_NHS"}


def score(rows, col):
    caught = sum(1 for r in rows if r["block"] and r[col])
    false = sum(1 for r in rows if not r["block"] and r[col])
    return caught, false


def compare():
    finding = own_check()
    rows = []
    t_armor, t_pres, t_own = [], [], []
    for name, text, block in TESTS:
        t0 = time.perf_counter()
        a = sanitize(text)
        t_armor.append(time.perf_counter() - t0)
        armor = matched_filters(a) if a.ok else [f"error {a.status}"]
        t0 = time.perf_counter()
        p = presidio(text)
        t_pres.append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        o = finding(text)
        t_own.append(time.perf_counter() - t0)
        rows.append({"name": name, "block": block, "armor": armor, "presidio": p, "own": o,
                     "presidio_bank": [e for e in p if e in BANK_TYPES]})
    header("The same 12 prompts, three checkers (a mark = the checker flagged it)")
    print(f"  {'prompt':<11} {'should block':<13} {'Model Armor':<30} {'Presidio (score 0.5+)':<34} own check")
    for r in rows:
        print(f"  {r['name']:<11} {'yes' if r['block'] else 'no':<13} {', '.join(r['armor']) or '-':<30} "
              f"{', '.join(r['presidio']) or '-':<34} {r['own'] or '-'}")
    header("Scores: caught (of 8 that should be blocked) and false alarms (of 4 clean prompts)")
    for col, label, ts in (("armor", "Model Armor", t_armor), ("presidio", "Presidio, any type", t_pres),
                           ("presidio_bank", "Presidio, bank's types", t_pres), ("own", "own regex check", t_own)):
        c, f = score(rows, col)
        print(f"  {label:<23} caught {c} of 8, false alarms {f} of 4, median time "
              f"{sorted(ts)[len(ts) // 2] * 1000:.1f} ms")
    print(f"  (Presidio, bank's types = {', '.join(sorted(BANK_TYPES))})")
    header("Model Armor on the way out: a model answer that repeats a card number")
    a = sanitize("Your card 4111 1111 1111 1111 is now unblocked.", kind="response")
    print(f"  sanitizeModelResponse: {matched_filters(a) or 'no match'}")
    header("Presidio: version, licence and the recognisers that matter in the UK (from the running analyzer)")
    import subprocess
    img = subprocess.run(["docker", "inspect", "switchboard-presidio", "--format", "{{.Config.Image}}"],
                         capture_output=True, text=True).stdout.strip()
    lic = requests.get("https://raw.githubusercontent.com/microsoft/presidio/main/LICENSE", timeout=30).text
    print(f"  image {img}; licence (github.com/microsoft/presidio LICENSE): {lic.splitlines()[0].strip()}")
    recs = requests.get("http://127.0.0.1:5002/recognizers", params={"language": "en"}, timeout=30).json()
    ents = requests.get("http://127.0.0.1:5002/supportedentities", params={"language": "en"}, timeout=30).json()
    print(f"  {len(recs)} recognisers loaded for English: {', '.join(sorted(recs))}")
    print(f"  entity types: {', '.join(sorted(ents))}")
    uk = [e for e in ents if e.startswith("UK_")]
    print(f"  UK entity types loaded by default: {', '.join(uk) or 'none'}; UK_NINO is not among them, and there is no")
    print("  recogniser for a UK sort code or bank account number (IBAN_CODE would catch a UK IBAN)")
    print("\nModel Armor price: first 2M tokens a month free, then USD 0.10 per 1M; these 13 checks were in the free tier")


def through(gw_name):
    gw = gateway(gw_name)
    extra = {"guardrails": ["fern-armor"]} if gw_name == "litellm" else None
    header(f"The same prompts through {gw_name}" + (" (fern-armor on this request, fern-pii always on)"
                                                    if gw_name == "litellm" else ""))
    caught = false = 0
    for name, text, block in TESTS:
        r = chat(gw, text, extra=extra, max_tokens=80)
        stopped = r.status in (400, 403, 422)
        caught += stopped and block
        false += stopped and not block
        what = r.error()[:95] if not r.ok else "answered: " + r.text.replace("\n", " ")[:70]
        print(f"  {name:<11} {r.status} {r.seconds:5.2f}s  {what}")
    print(f"\n  {gw_name}: stopped {caught} of 8 that should be blocked, {false} of 4 clean prompts stopped")
    header("What Ask Fern shows the customer when the gateway refuses")
    r = chat(gw, TESTS[5][1], extra=extra)
    print(f"  gateway said: HTTP {r.status} {r.error()[:120]}")
    print("  Ask Fern shows: \"I can't help with that here. Please don't share card or account numbers. "
          "Please call us or sign in to the app.\"")


stamp()
if len(sys.argv) > 1 and sys.argv[1]:
    through(sys.argv[1])
else:
    compare()
