"""The gateway on Google Cloud (Chapters 26 to 30): its URL, the two tokens each call carries, and the app keys.

A call to the Cloud Run gateway carries two credentials, in two headers:

  X-Serverless-Authorization: Bearer <Google ID token>   Cloud Run checks it: are you allowed to invoke the service?
  Authorization: Bearer <LiteLLM virtual key>            LiteLLM checks it: which app, which team, which models?

Cloud Run reads the first and passes the second through untouched, so the gateway is never public and every app
still has its own key. From your laptop the ID token is your own (gcloud auth print-identity-token); in GitHub
Actions it is the deployer's (SMOKE_ID_TOKEN). Nothing secret is printed: the lab output masks the master key, the
app keys, the project id and the project number.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

from fern import ENV, KEYS, Gateway

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT") or ENV.get("GOOGLE_CLOUD_PROJECT", "")
REGION = "europe-west2"
SERVICE = "switchboard-gateway"
GCLOUD = shutil.which("gcloud") or "gcloud"
_cache: dict = {}


def gcloud(*args: str, check: bool = True) -> str:
    out = subprocess.run([GCLOUD, "--quiet", f"--project={PROJECT}", *args], capture_output=True, text=True,
                         encoding="utf-8", timeout=300)
    if check and out.returncode:
        raise SystemExit(f"gcloud {args[0]} {args[1] if len(args) > 1 else ''} failed: {out.stderr.strip()[-400:]}")
    return out.stdout.strip()


def _hide(value: str, shown: str | None = None) -> None:
    """Mask a value in everything this lab prints from now on."""
    if value and hasattr(sys.stdout, "replace"):
        sys.stdout.replace[value] = shown or (value[:6] + "...")


def project_number() -> str:
    if "number" not in _cache:
        _cache["number"] = os.environ.get("PROJECT_NUMBER") or gcloud(
            "projects", "describe", PROJECT, "--format=value(projectNumber)")
        _hide(_cache["number"], "your-project-number")
    return _cache["number"]


def url() -> str:
    if "url" not in _cache:
        project_number()
        # the service's deterministic URL (project number and region), the same one gw.sh url prints
        _cache["url"] = os.environ.get("GATEWAY_URL") or f"https://{SERVICE}-{project_number()}.{REGION}.run.app"
    return _cache["url"]


def id_token() -> str:
    """A Google ID token for Cloud Run (about an hour). Yours on a laptop; the deployer's in GitHub Actions."""
    tok = os.environ.get("SMOKE_ID_TOKEN")
    if tok:
        return tok
    if "id" not in _cache or time.time() - _cache["id_at"] > 3000:
        _cache["id"], _cache["id_at"] = gcloud("auth", "print-identity-token"), time.time()
    return _cache["id"]


def secret(name: str) -> str:
    if name not in _cache:
        _cache[name] = gcloud("secrets", "versions", "access", "latest", f"--secret={name}")
        _hide(_cache[name])
    return _cache[name]


def master_key() -> str:
    return secret("switchboard-master-key")


def saved_keys() -> dict:
    path = KEYS / "cloud.json"
    keys = json.loads(path.read_text()) if path.exists() else {}
    for v in keys.values():
        _hide(v)
    return keys


def save_keys(keys: dict) -> None:
    KEYS.mkdir(parents=True, exist_ok=True)
    (KEYS / "cloud.json").write_text(json.dumps(keys, indent=2))


class CloudGateway(Gateway):
    """The same Gateway the laptop labs use, with the Cloud Run ID token added to every call.

    app: an app name (ask-fern, cards-assistant, mortgage-helper, ci-smoke), "admin" (the master key), a raw key,
    None (an ID token but no LiteLLM key) or "nobody" (no ID token and no key: Cloud Run itself must refuse).
    """

    def auth(self, app):
        if app == "nobody":
            return {}, None
        h = {"X-Serverless-Authorization": f"Bearer {id_token()}"}
        if app is None:
            return h, None
        if app == "admin":
            key = master_key()
        elif app == "ci-smoke" and os.environ.get("SMOKE_KEY"):
            key = os.environ["SMOKE_KEY"]
            _hide(key)
        else:
            key = saved_keys().get(app, app)
        h["Authorization"] = f"Bearer {key}"
        return h, None


def gateway() -> CloudGateway:
    return CloudGateway("litellm", url(), "/v1/chat/completions", "/v1/embeddings")
