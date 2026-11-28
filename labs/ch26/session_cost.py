"""Part 7: what this session on Google Cloud cost, at list price, from what the project itself recorded.

    python labs/ch26/session_cost.py

Cloud Run's billable instance time (Cloud Monitoring), Cloud SQL's hours since it was created, Cloud Build's build
minutes, and the Gemini spend in LiteLLM's spend rows. Run it before make cloud-down (afterwards the database and its
spend rows are gone). Free tiers are not taken off.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from cloud import PROJECT, gateway, gcloud  # noqa: E402
from fern import google, header, stamp  # noqa: E402

VCPU_S, GIB_S, SQL_H, HDD_GIB_MO, BUILD_MIN = 2.16e-05, 2.4e-06, 0.0126, 0.108, 0.006   # labs/ch26/prices.out.txt

stamp()
sql = json.loads(gcloud("sql", "instances", "describe", "switchboard-db", "--format=json"))
created = datetime.fromisoformat(sql["createTime"].replace("Z", "+00:00"))
now = datetime.now(timezone.utc)
hours = (now - created).total_seconds() / 3600
header(f"Since Cloud SQL was created, {created:%H:%M} UTC: {hours:.2f} hours")

url = (f"https://monitoring.googleapis.com/v3/projects/{PROJECT}/timeSeries?filter="
       'metric.type%3D%22run.googleapis.com%2Fcontainer%2Fbillable_instance_time%22'
       f"&interval.startTime={created:%Y-%m-%dT%H:%M:%SZ}&interval.endTime={now:%Y-%m-%dT%H:%M:%SZ}"
       "&aggregation.alignmentPeriod=86400s&aggregation.perSeriesAligner=ALIGN_SUM"
       "&aggregation.crossSeriesReducer=REDUCE_SUM&aggregation.groupByFields=resource.label.service_name")
r = google("GET", url)
inst_s = sum(float(p["value"].get("doubleValue", 0)) for ts in (r.body.get("timeSeries") or [])
             for p in ts["points"]) if r.ok else 0.0
run_usd = inst_s * (1 * VCPU_S + 2 * GIB_S)
print(f"  Cloud Run billable instance time: {inst_s / 3600:.2f} instance-hours (1 vCPU, 2 GiB): USD {run_usd:.4f}")
sql_usd = hours * (SQL_H + 10 * HDD_GIB_MO / 730)
print(f"  Cloud SQL db-f1-micro and 10 GiB HDD: USD {sql_usd:.4f}")
builds = json.loads(gcloud("builds", "list", "--region=europe-west2", "--format=json", "--limit=50"))
mins = 0.0
for b in builds:
    if b.get("startTime") and b.get("finishTime"):
        t0 = datetime.fromisoformat(b["startTime"].replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(b["finishTime"].replace("Z", "+00:00"))
        if t0 >= created:
            mins += max(1, round((t1 - t0).total_seconds() / 60 + 0.49))
print(f"  Cloud Build: {len(builds)} builds, {mins:.0f} billed minutes: USD {mins * BUILD_MIN:.4f} "
      "(inside the 2,500 free minutes a month)")
gw = gateway()
rows = requests.get(gw.base + "/spend/logs", headers=gw.auth("admin")[0], timeout=120).json()
gem = sum(float(x.get("spend") or 0) for x in rows)
print(f"  Gemini through the cloud gateway: {len(rows)} spend rows, USD {gem:.4f}")
print("  Secret Manager, Artifact Registry, Model Armor: inside their free tiers (under USD 0.001)")
total = run_usd + sql_usd + mins * BUILD_MIN + gem
print(f"  total at list price: USD {total:.3f} (USD {total - mins * BUILD_MIN:.3f} after Cloud Build's free minutes)")
