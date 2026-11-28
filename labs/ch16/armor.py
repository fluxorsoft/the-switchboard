"""Chapter 16: create, list or delete the Model Armor template switchboard-fern (europe-west2).

  make armor-create     python labs/ch16/armor.py create
  make armor-delete     python labs/ch16/armor.py delete

The template (compose/model-armor/template.json) turns on prompt-injection and jailbreak detection, basic Sensitive
Data Protection and four responsible-AI filters. Model Armor's first 2 million tokens a month are free, then
USD 0.10 per million. europe-west2 does not offer the malicious-URL filter, so the template leaves it out.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import ENV, ROOT, google  # noqa: E402

LOC = "europe-west2"
TEMPLATE = "switchboard-fern"
BASE = (f"https://modelarmor.{LOC}.rep.googleapis.com/v1/projects/{ENV['GOOGLE_CLOUD_PROJECT']}/locations/{LOC}"
        "/templates")


def sanitize(text: str, kind: str = "prompt"):
    """One check. kind prompt = sanitizeUserPrompt, response = sanitizeModelResponse."""
    if kind == "prompt":
        return google("POST", f"{BASE}/{TEMPLATE}:sanitizeUserPrompt", {"userPromptData": {"text": text}})
    return google("POST", f"{BASE}/{TEMPLATE}:sanitizeModelResponse", {"modelResponseData": {"text": text}})


def matched_filters(result) -> list[str]:
    """The filters that matched, for example ['sdp:CREDIT_CARD_NUMBER', 'pi_and_jailbreak', 'rai:dangerous']."""
    out = []
    for name, f in ((result.body.get("sanitizationResult") or {}).get("filterResults") or {}).items():
        inner = next(iter(f.values())) if isinstance(f, dict) and f else {}
        if name == "sdp":
            ins = inner.get("inspectResult") or {}
            if ins.get("matchState") == "MATCH_FOUND":
                out += [f"sdp:{x['infoType']}" for x in ins.get("findings", [])] or ["sdp"]
            continue
        subs = [f"rai:{k}" for k, v in (inner.get("raiFilterTypeResults") or {}).items()
                if v.get("matchState") == "MATCH_FOUND"]
        if subs:
            out += subs
        elif inner.get("matchState") == "MATCH_FOUND":
            out.append(name)
    return out


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "list"
    if action == "create":
        body = json.loads((ROOT / "compose" / "model-armor" / "template.json").read_text())
        r = google("POST", f"{BASE}?templateId={TEMPLATE}", body)
        print(f"create {TEMPLATE} in {LOC}: HTTP {r.status}" + ("" if r.ok else f" {r.error()}"))
        if r.status == 409:
            print("it already exists: nothing to do")
        elif not r.ok:
            sys.exit(1)
    elif action == "delete":
        r = google("DELETE", f"{BASE}/{TEMPLATE}")
        print(f"delete {TEMPLATE}: HTTP {r.status}" + ("" if r.ok else f" {r.error()}"))
    r = google("GET", BASE)
    names = [t["name"].split("/")[-1] for t in (r.body.get("templates") or [])] if r.ok else []
    print(f"templates in {LOC} now: {names or 'none'}")


if __name__ == "__main__":
    main()
