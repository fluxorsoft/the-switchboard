"""Chapter 4: check the lab on your laptop before any gateway starts.

make check (or make lab CH=04) looks at Docker and its memory, your .env, your ADC file, the Google Cloud project's
APIs, and makes one tiny call to Gemini (about 20 tokens, a fraction of a cent). It prints no secret, no email
address and no project id.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import ENV, PROMPTS, ROOT, gemini, google, header, line, stamp  # noqa: E402

problems = []


def check(name, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        problems.append(name)


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


stamp()
header("1. Docker")
ver = run(["docker", "version", "--format", "{{.Server.Version}}"])
check("Docker Engine answers", bool(ver), ver)
comp = run(["docker", "compose", "version", "--short"])
check("Docker Compose v2 or later", bool(comp), comp)
mem = run(["docker", "info", "--format", "{{.MemTotal}}"])
gib = int(mem) / 2**30 if mem.isdigit() else 0
check("Docker has at least 4 GiB of memory", gib >= 3.8, f"{gib:.1f} GiB in the Docker VM")
stats = run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}"])
used = 0.0
for s in stats.splitlines():
    v = s.split("/")[0].strip()
    num = float("".join(c for c in v if c.isdigit() or c == ".") or 0)
    used += num / 1024 if "MiB" in v else num if "GiB" in v else num / 1024 / 1024
print(f"  containers already running use about {used:.1f} GiB; the labs need about 2.2 GiB at most (LiteLLM's set)")
check("enough free memory for the largest gateway set", gib - used >= 2.3, f"about {gib - used:.1f} GiB free")

header("2. Your .env")
check(".env exists", (ROOT / ".env").exists())
check("GOOGLE_CLOUD_PROJECT is set", ENV.get("GOOGLE_CLOUD_PROJECT", "your-project-id") != "your-project-id")
left = [k for k, v in ENV.items() if v in ("change-me", "sk-change-me")]
check("no change-me secrets left", not left, ", ".join(left))
check("certs/ca-bundle.pem exists (make certs)", (ROOT / "certs" / "ca-bundle.pem").exists())

header("3. Google credentials (Application Default Credentials)")
adc = Path(ENV.get("ADC_FILE", ""))
check("ADC_FILE points at a file", adc.is_file(), "the file is mounted read-only into the gateways")
kind = json.loads(adc.read_text()).get("type") if adc.is_file() else None
check("it is your own login (authorized_user), not a key file", kind == "authorized_user", str(kind))
check("it is a single file, not the gcloud folder", adc.is_file() and adc.name.endswith(".json"))
print("  gcloud:", "found" if shutil.which("gcloud") else "not found (needed for make token and ADC login)")

header("4. The Google Cloud project")
p = ENV.get("GOOGLE_CLOUD_PROJECT", "")
for api in ("aiplatform.googleapis.com", "modelarmor.googleapis.com"):
    r = google("GET", f"https://serviceusage.googleapis.com/v1/projects/{p}/services/{api}")
    state = r.body.get("state") if isinstance(r.body, dict) else r.status
    check(f"{api} is enabled", state == "ENABLED", str(state))

header("5. One tiny call to Gemini, straight to Vertex AI (no gateway yet)")
r = gemini(PROMPTS["health"], system=None, max_tokens=20)
print(" ", line("gemini-3.5-flash-lite", r))
check("Gemini 3.5 Flash-Lite answers on the global endpoint", r.ok)

print()
if problems:
    print(f"{len(problems)} check(s) failed: {', '.join(problems)}. See the README, Troubleshooting.")
    sys.exit(1)
print("All checks passed. Start a gateway: make litellm-up (or mlflow-up, or apisix-up).")
