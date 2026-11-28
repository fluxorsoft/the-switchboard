"""make litellm-up runs this after LiteLLM starts: Fernhollow's four teams and three app keys, made once.

Each app key belongs to one team and may call only the aliases its team needs. The keys are saved in
.run/keys/litellm.json (git-ignored) so the labs can use them; nothing secret is printed.
Running it again changes nothing that already exists.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "labs" / "common"))
import requests  # noqa: E402
from fern import ENV, KEYS, gateway, mask  # noqa: E402

GW = gateway("litellm")
H = {"Authorization": f"Bearer {ENV['LITELLM_MASTER_KEY']}"}
CHAT = ["fern-fast", "fern-backup"]
TEAMS = {  # team: (models the team may use, its app key, what the key may use)
    "customer-help": (CHAT + ["fern-embed", "fern-broken", "fern-split", "fern-slow"], "ask-fern",
                      CHAT + ["fern-embed", "fern-broken", "fern-split", "fern-slow"]),
    "cards": (CHAT, "cards-assistant", CHAT),
    "mortgages": (CHAT + ["fern-embed"], "mortgage-helper", CHAT + ["fern-embed"]),
    "platform": ([], None, None),
}


def call(method, path, body=None):
    r = requests.request(method, GW.base + path, headers=H, json=body, timeout=60)
    if r.status_code >= 300:
        raise SystemExit(f"{method} {path}: {r.status_code} {r.text[:300]}")
    return r.json()


def main():
    teams = {t["team_alias"]: t["team_id"] for t in call("GET", "/team/list") if t.get("team_alias")}
    keys = json.loads((KEYS / "litellm.json").read_text()) if (KEYS / "litellm.json").exists() else {}
    existing = {k.get("key_alias") for k in call("GET", "/key/list?return_full_object=true&size=100")["keys"]}
    for alias, (models, app, key_models) in TEAMS.items():
        if alias not in teams:
            teams[alias] = call("POST", "/team/new", {"team_alias": alias, "team_id": alias, "models": models or
                                                      ["no-default-models"],
                                                      "metadata": {"owner": f"{alias}@example.com"}})["team_id"]
            print(f"team {alias}: created")
        else:
            print(f"team {alias}: already there")
        if app and (app not in keys or app not in existing):
            k = call("POST", "/key/generate", {"key_alias": app, "team_id": teams[alias], "models": key_models,
                                               "metadata": {"app": app, "team": alias}})
            keys[app] = k["key"]
            print(f"key {app}: created for team {alias} ({mask(k['key'])}), models {', '.join(key_models)}")
        elif app:
            print(f"key {app}: already there ({mask(keys[app])})")
    # The limits Chapters 6 and 15 use, the same as the APISIX route file: the cards assistant may send 3 requests a
    # minute, the mortgages team 2,000 tokens a minute. Set every time, so a second run changes nothing.
    call("POST", "/key/update", {"key": keys["cards-assistant"], "rpm_limit": 3})
    call("POST", "/team/update", {"team_id": "mortgages", "tpm_limit": 2000})
    print("limits: cards-assistant 3 requests a minute, team mortgages 2,000 tokens a minute")
    KEYS.mkdir(parents=True, exist_ok=True)
    (KEYS / "litellm.json").write_text(json.dumps(keys, indent=2))
    print("saved the app keys in .run/keys/litellm.json")


main()
