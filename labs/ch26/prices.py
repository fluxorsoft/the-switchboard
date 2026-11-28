"""Chapter 26: what the cloud gateway costs per hour, at list price, read from the Cloud Billing Catalog.

    python labs/ch26/prices.py

Reads the London (europe-west2) SKUs for Cloud Run, Cloud SQL, Secret Manager, Artifact Registry and Cloud Build,
then adds up an hour of what labs/ch26 deploys. Reading the catalog is free. Free tiers and your own discounts are
not taken off: this is the list price.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import google, header, stamp  # noqa: E402

SERVICES = {"Cloud Run": "152E-C115-5142", "Cloud SQL": "9662-B51E-5089", "Secret Manager": "EE82-7A5E-871C",
            "Artifact Registry": "149C-F9EC-3994", "Cloud Build": "8B5D-EF7D-EB12"}
WANT = {  # (service, exact SKU description): what it prices
    ("Cloud Run", "Services CPU (Instance-based billing) in europe-west2"): "vcpu_s",
    ("Cloud Run", "Services Memory (Instance-based billing) in europe-west2"): "gib_s",
    ("Cloud SQL", "Cloud SQL for PostgreSQL: Zonal - Micro instance in London"): "sql_h",
    ("Cloud SQL", "Cloud SQL for PostgreSQL: Zonal - Low cost storage in London"): "hdd_gib_mo",
    ("Cloud SQL", "Cloud SQL for PostgreSQL: Zonal - IP address reservation in London"): "ip_h",
    ("Secret Manager", "Secret version replica storage"): "secret_mo",
    ("Secret Manager", "Secret access operations"): "secret_10k",
    ("Artifact Registry", "Artifact Registry Storage"): "ar_gib_mo",
    ("Cloud Build", "Build time e2-standard-2"): "build_min",
}


def unit_price(sku):
    """The last tier's price (after any free tier) and its unit."""
    expr = sku["pricingInfo"][0]["pricingExpression"]
    t = expr["tieredRates"][-1]["unitPrice"]
    return int(t.get("units", 0)) + t["nanos"] / 1e9, expr["usageUnitDescription"], expr["tieredRates"]


stamp()
header("List prices, London (europe-west2), from the Cloud Billing Catalog")
p = {}
for svc, sid in SERVICES.items():
    skus, page = [], ""
    while True:
        r = google("GET", f"https://cloudbilling.googleapis.com/v1/services/{sid}/skus?pageSize=5000&pageToken={page}")
        if not r.ok:
            raise SystemExit(f"{svc}: HTTP {r.status} {r.error()}")
        skus += r.body.get("skus", [])
        page = r.body.get("nextPageToken", "")
        if not page:
            break
    for sku in skus:
        key = WANT.get((svc, sku["description"]))
        regions = sku.get("serviceRegions", [])
        if key and key not in p and ("europe-west2" in regions or "global" in regions or not regions):
            price, unit, tiers = unit_price(sku)
            p[key] = price
            free = f" (first {tiers[-1]['startUsageAmount']:g} free)" if len(tiers) > 1 and \
                tiers[0]["unitPrice"]["nanos"] == 0 and not tiers[0]["unitPrice"].get("units") else ""
            print(f"  {svc:<18} {sku['description']:<66} USD {price:.9g} per {unit}{free}")
missing = [k for k in WANT.values() if k not in p]
if missing:
    print(f"  not found in the catalog: {missing}")

header("One hour of the cloud gateway, at list price")
run_h = 3600 * (1 * p.get("vcpu_s", 0) + 2 * p.get("gib_s", 0))
sql_h = p.get("sql_h", 0) + 10 * p.get("hdd_gib_mo", 0) / 730
sec_h = 6 * p.get("secret_mo", 0) / 730          # 5 secrets, 6 versions with the ci-smoke key's
ar_h = 1.0 * p.get("ar_gib_mo", 0) / 730          # about 1 GiB of images (each tag shares LiteLLM's layers)
rows = [("Cloud Run: one instance (1 vCPU, 2 GiB), while it is up", run_h),
        ("Cloud SQL: db-f1-micro and 10 GiB HDD, always on", sql_h),
        ("Secret Manager: 6 secret versions", sec_h),
        ("Artifact Registry: about 1 GiB of images", ar_h)]
for name, usd in rows:
    print(f"  {name:<62} USD {usd:.5f}")
total = sum(u for _, u in rows)
print(f"  {'total with one instance up':<62} USD {total:.5f} an hour")
print(f"  {'total with the service scaled to zero':<62} USD {total - run_h:.5f} an hour")
print(f"  a whole day with the instance up: USD {24 * total:.2f}; scaled to zero: USD {24 * (total - run_h):.2f}")
print(f"  each Cloud Build of the image (about 3 minutes on e2-standard-2): USD {3 * p.get('build_min', 0):.4f}")
print(f"  the IP address reservation (USD {p.get('ip_h', 0)} an hour) is charged only while the instance is stopped")
print("  Gemini calls are extra, per token, the same prices as on the laptop (README, Google Cloud setup)")
