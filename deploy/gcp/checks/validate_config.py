"""Chapter 28: Fernhollow's rules for the gateway config, checked on every pull request and before every deploy.

    python deploy/gcp/checks/validate_config.py [deploy/gcp/gateway/config.yaml]

Each rule is one line a platform engineer can read. The script prints PASS or FAIL for each and exits 1 on any FAIL.
It needs PyYAML (pip install -r deploy/gcp/checks/requirements.txt).
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
CONFIG = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "deploy" / "gcp" / "gateway" / "config.yaml"
ALIASES = {"fern-fast", "fern-backup", "fern-embed"}            # the story's aliases: apps know only these names
PRICED = {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-embedding-001"}  # list prices on file
failures = 0


def rule(ok: bool, text: str, detail: str = "") -> None:
    global failures
    failures += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {text}" + (f": {detail}" if detail and not ok else ""))


raw = CONFIG.read_text(encoding="utf-8")
cfg = yaml.safe_load(raw)
print(f"checking {CONFIG.relative_to(ROOT).as_posix()}")
models = cfg.get("model_list") or []
names = [m.get("model_name") for m in models]
rule(set(cfg) <= {"model_list", "router_settings", "litellm_settings", "general_settings", "guardrails"},
     "only the five known top-level sections", str(sorted(set(cfg))))
rule(set(names) <= ALIASES, "every model_name is one of the bank's aliases", str(sorted(set(names) - ALIASES)))
rule({"fern-fast", "fern-backup"} <= set(names), "fern-fast and fern-backup are both defined")
for m in models:
    p = m.get("litellm_params") or {}
    model = str(p.get("model", ""))
    rule(model.startswith("vertex_ai/") and model.split("/", 1)[1] in PRICED,
         f"{m.get('model_name')}: {model} is a Google model with a list price on file", "unknown or unpriced model")
    rule(p.get("vertex_location") == "global", f"{m.get('model_name')}: called on the global endpoint",
         str(p.get("vertex_location")))
    rule(p.get("vertex_project") == "os.environ/GOOGLE_CLOUD_PROJECT",
         f"{m.get('model_name')}: the project comes from the environment, not this file")
    rule(not {"api_key", "vertex_credentials"} & set(p), f"{m.get('model_name')}: no key or credentials file")
fallbacks = (cfg.get("router_settings") or {}).get("fallbacks") or []
for fb in fallbacks:
    for src, targets in fb.items():
        rule(src in names and all(t in names for t in targets), f"fallback {src} -> {', '.join(targets)} names models "
             "that exist")
rule(any("fern-fast" in fb for fb in fallbacks), "fern-fast has a fallback")
gs = cfg.get("general_settings") or {}
rule(str(gs.get("master_key", "")).startswith("os.environ/"), "the master key comes from the environment")
rule(str(gs.get("database_url", "")).startswith("os.environ/"), "the database URL comes from the environment")
rule(gs.get("store_prompts_in_spend_logs") is False, "prompts are not kept in the spend logs")
rule(not re.search(r"\bsk-[A-Za-z0-9]{8,}|-----BEGIN|AIza[0-9A-Za-z_\-]{20,}", raw), "no key or secret in the file")
guards = {g.get("guardrail_name"): g.get("litellm_params") or {} for g in cfg.get("guardrails") or []}
rule(guards.get("fern-pii", {}).get("default_on") is True, "fern-pii is on for every call")
rule("pre_call" in guards.get("fern-pii", {}).get("mode", []) and "post_call" in guards.get("fern-pii", {}).get(
    "mode", []), "fern-pii checks both the request and the answer")
pin = next((ln.split("=", 1)[1] for ln in (ROOT / "versions.env").read_text().splitlines()
            if ln.startswith("LITELLM_IMAGE=")), "")
rule(bool(re.fullmatch(r"ghcr\.io/berriai/litellm:v\d+\.\d+\.\d+(-rc\.\d+)?", pin)),
     "versions.env pins LiteLLM to an exact release", pin)
dockerfile = (ROOT / "deploy" / "gcp" / "gateway" / "Dockerfile").read_text()
rule(f"ARG LITELLM_IMAGE={pin}" in dockerfile, "the Dockerfile's default is the same pin as versions.env")
print(f"{'all rules passed' if not failures else f'{failures} rule(s) failed'}")
sys.exit(1 if failures else 0)
