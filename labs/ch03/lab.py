"""Chapter 3: product facts the chapter states, checked against the pinned releases themselves (no model calls).

  make lab CH=03

  1. LiteLLM's licence at the v1.111.0 tag: MIT, except litellm/enterprise/ (read from GitHub)
  2. Does MLflow 3.18.0's AI Gateway cache responses? (searched in the pinned image's own code)
  3. Does LiteLLM's response cache need a licence? (read in the pinned image's code; Chapter 12 ran it live)
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import header, stamp  # noqa: E402

RAW = "https://raw.githubusercontent.com/BerriAI/litellm/v1.111.0/"
stamp()

header("1. LiteLLM v1.111.0: the licence files at the tag")
top = requests.get(RAW + "LICENSE", timeout=30)
print(f"  LICENSE (HTTP {top.status_code}), first lines:")
for ln in top.text.splitlines()[:6]:
    print("    " + ln)
for path in ("enterprise/LICENSE", "litellm/enterprise/LICENSE", "litellm/enterprise/LICENSE.md"):
    r = requests.get(RAW + path, timeout=30)
    print(f"  {path}: HTTP {r.status_code}" + (f": {r.text.splitlines()[0]}" if r.ok else ""))
    if r.ok:
        text = " ".join(r.text.split())
        i = text.find("may only be used in production")
        j = text.find("you may copy and modify the Software for development and testing purposes")
        print(f"    \"...{text[i:i + 150]}...\"")
        print(f"    \"...{text[j:j + 120]}...\"")
print("  -> the top LICENSE points at litellm/enterprise/LICENSE, but the file at the tag is LICENSE.md")


def in_image(image, script):
    out = subprocess.run(["docker", "run", "--rm", "--memory", "256m", "--entrypoint", "sh", image, "-c", script],
                         capture_output=True, text=True, timeout=300)
    return out.stdout.strip()


header("2. MLflow 3.18.0 AI Gateway: any response cache in its code?")
print(in_image("ghcr.io/mlflow/mlflow:v3.18.0",
               "cd /usr/local/lib/python3.11/site-packages/mlflow; "
               "echo \"  files under gateway/ that mention 'cache': $(grep -ril cache gateway | grep -v pycache | wc -l)\"; "
               "grep -rli cache gateway | grep -v pycache | sed 's/^/    /'; "
               "echo \"  gateway endpoint config fields: $(grep -o 'routing_strategy\\|fallback_config\\|usage_tracking"
               "\\|cache[a-z_]*' store/tracking/gateway/abstract_mixin.py | sort -u | tr '\\n' ' ')\""))
print(in_image("ghcr.io/mlflow/mlflow:v3.18.0",
               "cd /usr/local/lib/python3.11/site-packages/mlflow/gateway; echo '  the words used, most common first:'; "
               "grep -rhoi '[a-z_]*cache[a-z_]*' . --include=*.py | sort | uniq -c | sort -rn | head -8"))
print("  -> every mention is the provider's prompt-cache token counts (cached_tokens, cache_read_input_tokens),"
      " cached credentials or the budget policy cache. No response cache, and no cache setting on an endpoint")

header("3. LiteLLM v1.111.0: where the response cache lives, and whether it checks a licence")
print(in_image("ghcr.io/berriai/litellm:v1.111.0",
               "d=$(python -c 'import litellm,os;print(os.path.dirname(litellm.__file__))'); "
               "echo \"  cache code: litellm/caching/ ($(ls $d/caching | wc -l) files), outside litellm/enterprise/\"; "
               "echo \"  mentions of premium_user or LITELLM_LICENSE in litellm/caching/: "
               "$(grep -rl 'premium_user\\|LITELLM_LICENSE' $d/caching | wc -l)\""))
print("  -> no licence check in the cache code; Chapter 12 ran it live with no licence set (second call billed $0)")
