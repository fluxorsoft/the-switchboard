"""Chapter 21: cost per call, per team, per month. FinOps for AI, from the gateway's own records.

  make lab CH=21 GW=litellm   spend per team and app, unit cost per answer, the cost of each lab run so far, a team
                              budget that stops spending, and next month's forecast
  make lab CH=21 GW=mlflow    a USD budget policy on an endpoint that rejects with 429 (calendar-day window)
  make lab CH=21 GW=apisix    APISIX counts tokens but has no prices: cost per consumer = tokens x list price

About 5 small calls.
"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PRICES, PROMPTS, ROOT, chat, gateway, header, line, need_gateway, prometheus, sql, stamp  # noqa

name = need_gateway(sys.argv)
gw = gateway(name)
VOLUME = 20000   # questions a day the forecast assumes for Ask Fern (an assumption, not a measurement)
stamp()

if name == "litellm":
    admin = {"Authorization": f"Bearer {ENV['LITELLM_MASTER_KEY']}"}
    header("1. Spend per team and per app, from the gateway's records (all lab runs so far)")
    q = ("select coalesce(team_id,'-'), coalesce(metadata->>'user_api_key_alias','(no key)'), count(*), "
         "round(sum(spend)::numeric, 6), round((sum(spend) filter (where status='success' and call_type like "
         "'%completion%') / nullif(count(*) filter (where status='success' and call_type like '%completion%'),0))"
         "::numeric, 7) from \"LiteLLM_SpendLogs\" group by 1,2 order by 4 desc")
    print(f"  {'team':<14} {'app':<18} {'calls':>5} {'USD':>10} {'USD per answer':>15}")
    for t, a, n, usd, unit in sql("litellm", q):
        print(f"  {t:<14} {a:<18} {n:>5} {usd:>10} {unit or '-':>15}")

    header("2. The measured cost of each LiteLLM lab run (spend rows between one lab's start and the next)")
    starts = []
    for f in sorted((ROOT / "labs").glob("ch*/litellm*.out.txt")):
        m = re.search(r"run at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC", f.read_text(encoding="utf-8"))
        if m:
            starts.append((m.group(1), f.parent.name + ("" if f.name == "litellm.out.txt" else f" ({f.name})")))
    starts.append((time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "this run"))
    starts.sort()
    for (s, lab), (e, _) in zip(starts, starts[1:]):
        usd, n = sql("litellm", f"select coalesce(round(sum(spend)::numeric,6),0), count(*) from \"LiteLLM_SpendLogs\" "
                                f"where \"startTime\" >= '{s}' and \"startTime\" < '{e}'")[0]
        print(f"  {lab:<36} {n:>4} calls  ${usd}")

    header("3. A team budget that stops spending: mortgages gets USD 0.0005 a month")
    spent = float(sql("litellm", "select coalesce(sum(spend),0) from \"LiteLLM_SpendLogs\" where team_id='mortgages'")[0][0])
    r = requests.post(gw.base + "/team/update", headers=admin, timeout=30,
                      json={"team_id": "mortgages", "max_budget": 0.0005, "budget_duration": "30d"})
    print(f"  team mortgages has spent ${spent:.6f}; set max_budget 0.0005: HTTP {r.status_code}")
    print(line("mortgage-helper asks", chat(gw, PROMPTS["howto"], app="mortgage-helper", max_tokens=40)))
    r = requests.post(gw.base + "/team/update", headers=admin, timeout=30,
                      json={"team_id": "mortgages", "max_budget": 1.0, "budget_duration": "30d"})
    print(f"  budget back to USD 1.00 a month: HTTP {r.status_code}")
    print(line("mortgage-helper again", chat(gw, PROMPTS["howto"], app="mortgage-helper", max_tokens=40)))
    print("  the budget is checked before a call and charged after it, so the last call before the stop can overshoot")

    header("4. Next month's forecast for Ask Fern, from the measured cost per answer")
    unit = sql("litellm", "select avg(spend) from \"LiteLLM_SpendLogs\" where status='success' and model_group="
                          "'fern-fast' and metadata->>'user_api_key_alias'='ask-fern' and prompt_tokens between 60 and 120")
    unit = float(unit[0][0] or 0)
    print(f"  measured: ${unit:.7f} per Ask Fern answer (fern-fast, a short question with Fern's system prompt)")
    print(f"  at {VOLUME:,} questions a day (an assumption): ${unit * VOLUME:,.2f} a day, ${unit * VOLUME * 30:,.2f} "
          "a month; with 10% of calls falling back to fern-backup it is slightly less, as fern-backup is cheaper")

elif name == "mlflow":
    admin = ("admin", ENV["MLFLOW_ADMIN_PASSWORD"])
    api = gw.base + "/ajax-api/3.0/mlflow/gateway"
    eps = {e["name"]: e["endpoint_id"] for e in requests.get(api + "/endpoints/list", auth=admin, timeout=30).json()["endpoints"]}
    header("1. A budget on fern-backup: USD 0.0002 a day, reject when spent")
    # the cost of each call is on its provider span in MLflow's spans table
    spent = sql("mlflow", "select coalesce(sum(s.total_cost), 0) from spans s join trace_info t on t.request_id = "
                          "s.trace_id join experiments e on e.experiment_id = t.experiment_id where e.name = "
                          "'gateway/fern-backup' and s.name like 'provider/%' and t.timestamp_ms >= "
                          "extract(epoch from current_date) * 1000")[0][0]
    print(f"  fern-backup has already spent ${float(spent):.6f} today (UTC), before the budget exists")
    r = requests.post(api + "/budgets/create", auth=admin, timeout=30, json={
        "budget_unit": "USD", "budget_amount": 0.0002, "duration": {"unit": "DAYS", "value": 1},
        "target_scope": "ENDPOINT", "target_value": eps["fern-backup"], "budget_action": "REJECT"})
    print(f"  budgets/create: HTTP {r.status_code} {r.text[:200] if not r.ok else ''}")
    policy = r.json().get("budget_policy", {}).get("budget_policy_id") if r.ok else None
    for k in range(3):
        print(line(f"fern-backup call {k + 1}", chat(gw, PROMPTS["howto"], model="fern-backup", max_tokens=60)))
    print("  the window is the calendar day in UTC, and spend made before the policy existed counts")
    header("2. The policy, then taken off again (Chapter 25 uses fern-backup)")
    for b in requests.get(api + "/budgets/list", auth=admin, timeout=30).json().get("budget_policies", []):
        print(f"  {b.get('budget_policy_id')}: {b.get('budget_amount')} {b.get('budget_unit')} per "
              f"{(b.get('duration') or {}).get('value')} {(b.get('duration') or {}).get('unit')}, "
              f"{b.get('target_scope')}, {b.get('budget_action')}")
    if policy:
        r = requests.delete(api + "/budgets/delete", auth=admin, timeout=30, json={"budget_policy_id": policy})
        print(f"  budgets/delete: HTTP {r.status_code}")
else:
    import json
    import subprocess
    header("Cost per consumer from APISIX's own log lines (tokens per call) x list prices")
    out = subprocess.run(["docker", "exec", "switchboard-apisix", "cat", "logs/fern-audit.log"], capture_output=True,
                         text=True, timeout=60).stdout
    rows = {}
    for ln in out.splitlines():
        d = json.loads(ln)
        lm = str(d.get("model") or "")
        if not lm or int(d.get("status", 0)) != 200:
            continue
        model = ("gemini-embedding-001" if "embedding" in lm else
                 "gemini-3.1-flash-lite" if "3.1" in lm else "gemini-3.5-flash-lite")
        r = rows.setdefault((d.get("consumer") or "-", model), [0, 0, 0])
        r[0] += 1
        r[1] += int(d.get("prompt_tokens") or 0)
        r[2] += int(d.get("completion_tokens") or 0)
    total = 0.0
    for (c, model), (n, tin, tout) in sorted(rows.items()):
        p_in, p_out = PRICES[model]
        usd = tin * p_in / 1e6 + tout * p_out / 1e6
        total += usd
        print(f"  {c:<18} {model:<24} {n:>4} calls, tokens in {tin:>6} out {tout:>5}  ${usd:.6f}")
    print(f"  total ${total:.6f}. APISIX counts tokens but has no price table: the prices live outside the gateway,")
    print("  a cached answer (ai-cache HIT) is logged with 0 tokens and no model, so it adds nothing here, as it should")
    header("The same tokens in Prometheus (counters restart at zero when APISIX restarts)")
    for res in prometheus("sum by (consumer) (increase(apisix_llm_prompt_tokens[1d]))"):
        print(f"  prompt tokens in the last day, consumer {res['metric'].get('consumer')}: {float(res['value'][1]):.0f}")
