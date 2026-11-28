"""Chapter 18: security of the gateway itself. A checklist, run against the live containers.

  make lab CH=18 GW=litellm   (or mlflow, or apisix)

Checks: ports on 127.0.0.1 only, memory limits, the Google credential mounted read-only as one file, no gcloud
folder, pinned image versions and their digests, the signature of the LiteLLM image (cosign), the admin surfaces
locked, secrets kept out of Git, and who the process runs as. No model calls.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, ROOT, gateway, header, need_gateway, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
fails = []


def check(what, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}{': ' + detail if detail else ''}")
    if not ok:
        fails.append(what)


def inspect(container):
    out = subprocess.run(["docker", "inspect", container], capture_output=True, text=True, timeout=30)
    return json.loads(out.stdout)[0] if out.returncode == 0 else None


stamp()
containers = {"litellm": ["switchboard-litellm"], "mlflow": ["switchboard-mlflow"],
              "apisix": ["switchboard-apisix", "switchboard-redis"]}[name] + ["switchboard-postgres",
                                                                              "switchboard-prometheus",
                                                                              "switchboard-grafana"]
header("1. Network: what listens, and where")
for c in containers:
    info = inspect(c)
    binds = [(p, b["HostIp"]) for p, bs in (info["HostConfig"]["PortBindings"] or {}).items() for b in bs or []]
    check(f"{c} ports bound to 127.0.0.1 only", all(ip == "127.0.0.1" for _, ip in binds),
          ", ".join(f"{ip}:{p}" for p, ip in binds) or "no port on the laptop")

header("2. Containers: limits, images, users")
for c in containers:
    info = inspect(c)
    mem = info["HostConfig"]["Memory"]
    check(f"{c} has a memory limit", mem > 0, f"{mem // 2**20} MiB")
    image = info["Config"]["Image"]
    check(f"{c} image pinned to a version", ":" in image and not image.endswith(":latest"), image)
    user = subprocess.run(["docker", "exec", c, "id", "-u"], capture_output=True, text=True, timeout=30).stdout.strip()
    print(f"  [INFO] {c} runs as uid {user or '?'}{' (root inside the container)' if user == '0' else ''}")
main = inspect(containers[0])
digest = subprocess.run(["docker", "image", "inspect", main["Config"]["Image"], "--format", "{{json .RepoDigests}}"],
                        capture_output=True, text=True, timeout=30).stdout.strip()
print(f"  [INFO] {main['Config']['Image']} is the digest {digest}: a tag can be moved, a digest cannot")
if name == "litellm":
    cosign = ENV.get("COSIGN") or shutil.which("cosign")
    if cosign:
        out = subprocess.run([cosign, "verify", "--certificate-identity",
                              "https://github.com/BerriAI/project-releaser/.github/workflows/release.yml@refs/heads/main",
                              "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com",
                              main["Config"]["Image"]], capture_output=True, text=True, timeout=120,
                             env={**os.environ, "SSL_CERT_FILE": str(ROOT / "certs" / "ca-bundle.pem")})
        signed = out.returncode == 0 and digest.split("@")[-1].strip('"]') in out.stdout
        check("the LiteLLM image is signed by BerriAI's release workflow (cosign verify)", signed,
              "signature matches the local digest" if signed else out.stderr.strip()[:160])
    else:
        print("  [SKIP] cosign not found: install it, or set COSIGN in .env to its path")

header("3. The Google credential")
mounts = main["Mounts"]
adc = [m for m in mounts if m["Destination"] == "/secrets/adc.json"]
if name == "apisix":
    check("APISIX has no credential file mounted (it gets a short-lived token)", not adc)
    rendered = ROOT / ".run" / "apisix" / "apisix.yaml"
    ign = subprocess.run(["git", "check-ignore", "-q", str(rendered)], cwd=ROOT).returncode == 0
    check("the rendered route file with the token is ignored by Git", ign, ".run/apisix/apisix.yaml")
else:
    check("ADC file mounted read-only", bool(adc) and not adc[0]["RW"], "RW false" if adc and not adc[0]["RW"] else "")
    check("only the one file, not the gcloud folder", bool(adc) and adc[0]["Source"].endswith(".json") and
          not any(m["Destination"].endswith("gcloud") or "/.config/gcloud" in m["Destination"] for m in mounts))
check("no credential file in the repository", not any(
    "credentials" in p.name or p.suffix == ".pem" for p in (ROOT / "compose").rglob("*")))

header("4. Admin surfaces")
if name == "litellm":
    r = requests.get(gw.base + "/metrics/", timeout=30)
    check("/metrics needs a key", r.status_code == 401, f"HTTP {r.status_code} without one")
    r = requests.get(gw.base + "/key/list", headers={"Authorization": "Bearer sk-1234"}, timeout=30)
    check("the well-known default master key sk-1234 does not work", r.status_code in (401, 403),
          f"HTTP {r.status_code}")
    r = requests.get(gw.base + "/key/list", headers={"Authorization": f"Bearer {json.loads((ROOT / '.run/keys/litellm.json').read_text())['ask-fern']}"}, timeout=30)
    check("an app key cannot list keys", r.status_code in (401, 403), f"HTTP {r.status_code}")
elif name == "mlflow":
    r = requests.get(gw.base + "/ajax-api/3.0/mlflow/gateway/endpoints/list", timeout=30)
    check("the gateway's admin API needs a login", r.status_code == 401, f"HTTP {r.status_code} without one")
    users = json.loads((ROOT / ".run/keys/mlflow.json").read_text())
    r = requests.get(gw.base + "/ajax-api/3.0/mlflow/gateway/secrets/list", auth=("ask-fern", users["ask-fern"]),
                     timeout=30)
    seen = r.json().get("secrets", []) if r.ok else []
    check("an app user cannot see the provider secrets", r.status_code in (401, 403) or not seen,
          f"HTTP {r.status_code}, {len(seen)} secrets listed")
    check("the KEK passphrase is set (not MLflow's built-in development default)",
          bool(ENV.get("MLFLOW_KEK_PASSPHRASE")) and ENV["MLFLOW_KEK_PASSPHRASE"] != "change-me")
else:
    out = subprocess.run(["docker", "exec", "switchboard-apisix", "sh", "-c",
                          "cat /proc/net/tcp | awk '{print $2}' | grep -ci ':23EC'"], capture_output=True, text=True)
    check("the Admin API (port 9180) is not listening", out.stdout.strip() in ("0", ""), "enable_admin: false")
    r = requests.post(gw.base + "/v1/chat/completions", json={"model": "fern-fast", "messages": []}, timeout=30)
    check("a call without a key is refused", r.status_code == 401, f"HTTP {r.status_code}")

header("5. Secrets kept out of Git")
tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
check(".env is not tracked", ".env" not in tracked)
check(".run/ (keys, rendered token) is not tracked", not any(p.startswith(".run/") for p in tracked))
leaks = [p for p in tracked if (ROOT / p).is_file() and p.endswith((".py", ".yaml", ".yml", ".tmpl", ".md", ".json"))
         and any(v in (ROOT / p).read_text(encoding="utf-8", errors="ignore") for k, v in ENV.items()
                 if v and len(v) > 12 and any(w in k for w in ("KEY", "PASSWORD", "PASSPHRASE")))]
check("no secret from .env appears in a tracked file", not leaks, ", ".join(leaks))

print(f"\n{len(fails)} failed" + (f": {', '.join(fails)}" if fails else "") +
      ". Not covered on a laptop: TLS in front of the gateway, network policy, who may change the config (Ch. 28)")
