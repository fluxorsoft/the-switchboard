"""Chapter 26: Fernhollow's teams and app keys in the cloud gateway, made once (the same as scripts/litellm_setup.py).

It calls the gateway with the master key (read from Secret Manager, never saved), makes the four teams and the three
app keys, and one more key for the deploy pipeline: ci-smoke, in team platform, with a USD 0.05 budget. That key goes
into the secret switchboard-ci-key, which only the deployer service account may read. The app keys are saved in
.run/keys/cloud.json (git-ignored). Running it again changes nothing that already exists.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from cloud import GCLOUD, PROJECT, gateway, saved_keys, save_keys  # noqa: E402
from fern import header, mask, stamp  # noqa: E402

gw = gateway()
H, _ = gw.auth("admin")
CHAT = ["fern-fast", "fern-backup"]
TEAMS = {  # team: (models the team may use, its app key, the key's budget in USD or None)
    "customer-help": (CHAT + ["fern-embed"], "ask-fern", None),
    "cards": (CHAT, "cards-assistant", None),
    "mortgages": (CHAT + ["fern-embed"], "mortgage-helper", None),
    "platform": (CHAT + ["fern-embed"], "ci-smoke", 0.05),
}


def call(method, path, body=None):
    r = requests.request(method, gw.base + path, headers=H, json=body, timeout=300)
    if r.status_code >= 300:
        raise SystemExit(f"{method} {path}: {r.status_code} {r.text[:300]}")
    return r.json()


stamp()
header(f"Teams and keys in the cloud gateway {gw.base}")
teams = {t["team_alias"]: t["team_id"] for t in call("GET", "/team/list") if t.get("team_alias")}
keys = saved_keys()
existing = {k.get("key_alias") for k in call("GET", "/key/list?return_full_object=true&size=100")["keys"]}
for alias, (models, app, budget) in TEAMS.items():
    if alias not in teams:
        call("POST", "/team/new", {"team_alias": alias, "team_id": alias, "models": models,
                                   "metadata": {"owner": f"{alias}@example.com"}})
        print(f"team {alias}: created, models {', '.join(models)}")
    else:
        print(f"team {alias}: already there")
    if app not in keys or app not in existing:
        body = {"key_alias": app, "team_id": alias, "models": models, "metadata": {"app": app, "team": alias}}
        if budget:
            body["max_budget"] = budget
        k = call("POST", "/key/generate", body)
        keys[app] = k["key"]
        print(f"key {app}: created for team {alias} ({mask(k['key'])})" + (f", budget USD {budget}" if budget else ""))
    else:
        print(f"key {app}: already there ({mask(keys[app])})")
call("POST", "/key/update", {"key": keys["cards-assistant"], "rpm_limit": 3})
call("POST", "/team/update", {"team_id": "mortgages", "tpm_limit": 2000})
print("limits: cards-assistant 3 requests a minute, team mortgages 2,000 tokens a minute")
save_keys(keys)
print("saved the app keys in .run/keys/cloud.json")

# The pipeline's key goes to Secret Manager, never to GitHub
with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as f:
    f.write(keys["ci-smoke"])
try:
    cur = subprocess.run([GCLOUD, "--quiet", f"--project={PROJECT}", "secrets", "versions", "access", "latest",
                          "--secret=switchboard-ci-key"], capture_output=True, text=True).stdout.strip()
    if cur != keys["ci-smoke"]:
        subprocess.run([GCLOUD, "--quiet", f"--project={PROJECT}", "secrets", "versions", "add", "switchboard-ci-key",
                        f"--data-file={f.name}"], check=True, capture_output=True)
        print("secret switchboard-ci-key: new version with the ci-smoke key")
    else:
        print("secret switchboard-ci-key: already holds the ci-smoke key")
finally:
    Path(f.name).unlink()
