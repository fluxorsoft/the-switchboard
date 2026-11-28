"""make mlflow-up runs this after MLflow starts: Fernhollow's gateway objects and app users, made once.

Over MLflow's REST API, as the admin user:
  - three secrets with auth_mode default_chain: no key is stored, the server uses its Application Default Credentials;
  - a model definition per Gemini model, and one endpoint per alias (fern-fast falls back to fern-backup);
  - one MLflow user per app (ask-fern, cards-assistant, mortgage-helper), allowed to USE only its team's endpoints.
The app passwords are saved in .run/keys/mlflow.json (git-ignored). Running it again changes nothing that exists.
"""
import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "labs" / "common"))
import requests  # noqa: E402
from fern import ENV, KEYS, gateway  # noqa: E402

GW = gateway("mlflow")
ADMIN = ("admin", ENV["MLFLOW_ADMIN_PASSWORD"])
API = GW.base + "/ajax-api/3.0/mlflow/gateway"
PROJECT = ENV["GOOGLE_CLOUD_PROJECT"]
CHAT = ["fern-fast", "fern-backup"]
APPS = {"ask-fern": CHAT + ["fern-embed", "fern-broken"], "cards-assistant": CHAT,
        "mortgage-helper": CHAT + ["fern-embed"],
        "fern-judge": ["fern-backup"]}   # Chapter 17: the judge guardrail's own user (its password is in .env)


def call(method, url, body=None, ok=(200,)):
    r = requests.request(method, url, auth=ADMIN, json=body, timeout=60)
    if r.status_code not in ok:
        raise SystemExit(f"{method} {url.split('/mlflow/')[-1]}: {r.status_code} {r.text[:300]}")
    return r.json() if r.text else {}


def listed(path, field):
    return {x["name"] if "name" in x else x["secret_name"]: x for x in call("GET", API + path).get(field, [])}


def main():
    secrets_now = listed("/secrets/list", "secrets")
    sid = {}
    for name, loc in [("fern-vertex-global", "global"), ("fern-vertex-us-central1", "us-central1"),
                      ("fern-vertex-europe-west2", "europe-west2")]:
        if name in secrets_now:
            sid[loc] = secrets_now[name]["secret_id"]
            continue
        sid[loc] = call("POST", API + "/secrets/create", {
            "secret_name": name, "provider": "vertex_ai", "secret_value": {},
            "auth_config": {"auth_mode": "default_chain", "vertex_project": PROJECT, "vertex_location": loc},
        })["secret"]["secret_id"]
        print(f"secret {name}: created (default_chain, {loc}; no key stored)")

    models_now = listed("/model-definitions/list", "model_definitions")
    mid = {}
    for name, loc, model in [("gemini-3.5-flash-lite-global", "global", "gemini-3.5-flash-lite"),
                             ("gemini-3.1-flash-lite-global", "global", "gemini-3.1-flash-lite"),
                             ("gemini-3.5-flash-lite-us-central1", "us-central1", "gemini-3.5-flash-lite"),
                             ("gemini-embedding-001-europe-west2", "europe-west2", "gemini-embedding-001")]:
        if name in models_now:
            mid[name] = models_now[name]["model_definition_id"]
            continue
        mid[name] = call("POST", API + "/model-definitions/create", {
            "name": name, "secret_id": sid[loc], "provider": "vertex_ai", "model_name": model,
        })["model_definition"]["model_definition_id"]
        print(f"model {name}: created")

    endpoints_now = listed("/endpoints/list", "endpoints")
    plan = {
        "fern-fast": ("gemini-3.5-flash-lite-global", ["gemini-3.1-flash-lite-global"]),
        "fern-backup": ("gemini-3.1-flash-lite-global", []),
        "fern-embed": ("gemini-embedding-001-europe-west2", []),
        # Chapter 10: broken on purpose (no Gemini 3.5 Flash-Lite in us-central1), falls back to fern-backup's model
        "fern-broken": ("gemini-3.5-flash-lite-us-central1", ["gemini-3.1-flash-lite-global"]),
    }
    for name, (primary, fallbacks) in plan.items():
        if name in endpoints_now:
            print(f"endpoint {name}: already there")
            continue
        cfg = [{"model_definition_id": mid[primary], "linkage_type": "PRIMARY", "weight": 1.0}]
        cfg += [{"model_definition_id": mid[f], "linkage_type": "FALLBACK", "fallback_order": i + 1}
                for i, f in enumerate(fallbacks)]
        body = {"name": name, "model_configs": cfg, "usage_tracking": True}
        if fallbacks:
            body["fallback_config"] = {"strategy": "SEQUENTIAL", "max_attempts": len(fallbacks) + 1}
        call("POST", API + "/endpoints/create", body)
        print(f"endpoint {name}: created ({primary}" + (f", then {', '.join(fallbacks)})" if fallbacks else ")"))

    # App users, each allowed to use only its team's endpoints
    path = KEYS / "mlflow.json"
    users = json.loads(path.read_text()) if path.exists() else {}
    for app, endpoints in APPS.items():
        r = requests.get(GW.base + "/api/2.0/mlflow/users/get", params={"username": app}, auth=ADMIN, timeout=30)
        if r.status_code != 200 or (app not in users and app != "fern-judge"):
            if r.status_code == 200:
                requests.delete(GW.base + "/api/2.0/mlflow/users/delete", json={"username": app}, auth=ADMIN,
                                timeout=30)
            users[app] = ENV["MLFLOW_JUDGE_PASSWORD"] if app == "fern-judge" else secrets.token_urlsafe(18)
            call("POST", GW.base + "/api/2.0/mlflow/users/create", {"username": app, "password": users[app]})
            print(f"user {app}: created")
        else:
            users.setdefault(app, ENV["MLFLOW_JUDGE_PASSWORD"])
            print(f"user {app}: already there")
        ids = {n: e["endpoint_id"] for n, e in listed("/endpoints/list", "endpoints").items()}
        for ep in endpoints:
            call("POST", GW.base + "/api/3.0/mlflow/users/permissions/grant",
                 {"username": app, "resource_type": "gateway_endpoint", "resource_id": ids[ep], "permission": "USE"},
                 ok=(200, 400))   # 400 RESOURCE_ALREADY_EXISTS on a second run
        print(f"user {app}: may use {', '.join(endpoints)}")
    KEYS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(users, indent=2))
    print("saved the app passwords in .run/keys/mlflow.json")


main()
