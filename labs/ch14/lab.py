"""Chapter 14: who may call what. One key per app, one team per key, a model list per key, and rotation.

  make lab CH=14 GW=litellm   virtual keys and teams (made by scripts/litellm_setup.py), block, rotate, expire
  make lab CH=14 GW=mlflow    MLflow users with USE permission on endpoints (made by scripts/mlflow_setup.py)
  make lab CH=14 GW=apisix    consumers in consumer groups, and consumer-restriction on fern-embed

About 12 tiny calls.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, KEYS, PROMPTS, chat, embed, gateway, header, line, mask, need_gateway, saved_keys, stamp  # noqa

name = need_gateway(sys.argv)
gw = gateway(name)
APPS = ["ask-fern", "cards-assistant", "mortgage-helper"]
stamp()


def matrix():
    header("Each app tries fern-fast (chat) and fern-embed (embeddings)")
    for app in APPS:
        c = chat(gw, PROMPTS["health"], app=app, system=None, max_tokens=5)
        e = embed(gw, PROMPTS["health"], app=app)
        print(f"  {app:<16} chat {c.status}   embed {e.status}  {'' if e.ok else e.error()[:90]}")


if name == "litellm":
    admin = {"Authorization": f"Bearer {ENV['LITELLM_MASTER_KEY']}"}
    header("Fernhollow's teams and app keys in LiteLLM")
    for t in requests.get(gw.base + "/team/list", headers=admin, timeout=30).json():
        print(f"  team {t['team_alias']:<14} models: {', '.join(t['models'])}")
    for k in requests.get(gw.base + "/key/list?return_full_object=true&size=50", headers=admin,
                          timeout=30).json()["keys"]:
        if k.get("key_alias") in APPS:
            print(f"  key  {k['key_alias']:<16} team {k['team_id']:<14} models: {', '.join(k['models'])}")
    matrix()

    header("Block a key (a leaked key, say), then unblock it")
    keys = saved_keys("litellm")
    requests.post(gw.base + "/key/block", headers=admin, json={"key": keys["cards-assistant"]}, timeout=30)
    print(line("cards-assistant blocked", chat(gw, PROMPTS["health"], app="cards-assistant", system=None)))
    requests.post(gw.base + "/key/unblock", headers=admin, json={"key": keys["cards-assistant"]}, timeout=30)
    print(line("cards-assistant unblocked", chat(gw, PROMPTS["health"], app="cards-assistant", system=None,
                                                 max_tokens=5)))

    header("Rotate mortgage-helper's key")
    old = keys["mortgage-helper"]
    r = requests.post(gw.base + f"/key/{old}/regenerate", headers=admin, json={}, timeout=30)
    print(f"  /key/regenerate: HTTP {r.status_code} {r.json()['error']['message'][:80] if not r.ok else ''}")
    print("  the open-source way instead: make a new key for the same app and team, move the app to it, "
          "delete the old one")
    info = requests.get(gw.base + "/key/info", params={"key": old}, headers=admin, timeout=30).json()["info"]
    requests.post(gw.base + "/key/update", headers=admin, json={"key": old, "key_alias": "mortgage-helper-old"},
                  timeout=30)
    k = requests.post(gw.base + "/key/generate", headers=admin, timeout=30,
                      json={"key_alias": "mortgage-helper", "team_id": info["team_id"], "models": info["models"],
                            "metadata": info.get("metadata") or {}}).json()
    new = k["key"]
    keys["mortgage-helper"] = new
    (KEYS / "litellm.json").write_text(json.dumps(keys, indent=2))
    print(line(f"new key {mask(new)}", chat(gw, PROMPTS["health"], app=new, system=None, max_tokens=5)))
    r = requests.post(gw.base + "/key/delete", headers=admin, json={"keys": [old]}, timeout=30)
    print(f"  delete the old key: HTTP {r.status_code}")
    print(line(f"old key {mask(old)}", chat(gw, PROMPTS["health"], app=old, system=None)))

    header("A key that expires by itself: 5 seconds")
    t = requests.post(gw.base + "/key/generate", headers=admin, timeout=30,
                      json={"key_alias": "ask-fern-demo-5s", "team_id": "customer-help", "models": ["fern-fast"],
                            "duration": "5s"}).json()
    print(line("at once", chat(gw, PROMPTS["health"], app=t["key"], system=None, max_tokens=5)))
    time.sleep(7)
    print(line("7 s later", chat(gw, PROMPTS["health"], app=t["key"], system=None, max_tokens=5)))
    requests.post(gw.base + "/key/delete", headers=admin, json={"keys": [t["key"]]}, timeout=30)

elif name == "mlflow":
    admin = ("admin", ENV["MLFLOW_ADMIN_PASSWORD"])
    header("Fernhollow's app users in MLflow, and what each may use")
    for app in APPS:
        r = requests.get(gw.base + "/api/2.0/mlflow/users/get", params={"username": app}, auth=admin, timeout=30)
        print(f"  user {app}: HTTP {r.status_code}, admin {r.json()['user'].get('is_admin') if r.ok else '-'}")
    matrix()
    header("A wrong password, and no login")
    print(line("wrong password", chat(gw, PROMPTS["health"], app="no-such-user", system=None)))
    print(line("no login", chat(gw, PROMPTS["health"], app=None, system=None)))
    header("Rotate cards-assistant's password")
    users = saved_keys("mlflow")
    import secrets
    new = secrets.token_urlsafe(18)
    r = requests.patch(gw.base + "/api/2.0/mlflow/users/update-password", auth=admin, timeout=30,
                       json={"username": "cards-assistant", "password": new})
    print(f"  update-password: HTTP {r.status_code}")
    print(line("old password", chat(gw, PROMPTS["health"], app="cards-assistant", system=None)))
    users["cards-assistant"] = new
    (KEYS / "mlflow.json").write_text(json.dumps(users, indent=2))
    print(line("new password", chat(gw, PROMPTS["health"], app="cards-assistant", system=None, max_tokens=5)))

else:
    header("Fernhollow's consumers in APISIX (from the route file): one per app, one consumer group per team")
    print("  ask_fern -> group customer-help; cards_assistant -> group cards; mortgage_helper -> group mortgages")
    matrix()
    header("A wrong key, and no key")
    print(line("wrong key", chat(gw, PROMPTS["health"], app="not-a-real-key", system=None)))
    print(line("no key", chat(gw, PROMPTS["health"], app=None, system=None)))
    print("\n  rotation in APISIX: change the key in .env and run make token; the route file is reloaded in seconds")
