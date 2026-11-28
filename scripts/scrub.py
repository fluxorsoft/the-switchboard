"""Hide what must not be published in a lab's saved output:  some-command 2>&1 | python scripts/scrub.py | tee x.out.txt

Swaps the project id for your-project-id and the project number for your-project-number, shortens anything that
looks like a key (sk-..., a 40-character random secret) and drops Google ID and access tokens. Standard library only.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def value(path: Path, name: str) -> str:
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip()
    return ""


project = value(ROOT / ".env", "GOOGLE_CLOUD_PROJECT")
number = value(ROOT / ".run" / "project-number.env", "PROJECT_NUMBER")
sys.stdout.reconfigure(encoding="utf-8")
for line in sys.stdin.buffer:
    text = line.decode("utf-8", "replace")
    if project:
        text = text.replace(project, "your-project-id")
    if number:
        text = text.replace(number, "your-project-number")
    text = re.sub(r"\bsk-[A-Za-z0-9_\-]{6,}", lambda m: m.group()[:6] + "...", text)
    text = re.sub(r"\beyJ[\w-]{10,}\.[\w-]+\.[\w-]+", "eyJ...(an ID token)", text)
    text = re.sub(r"\bya29\.[\w\-.]+", "ya29...(an access token)", text)
    text = re.sub(r"-[a-z0-9]{10}-[a-z]{2}\.a\.run\.app", "-xxxxxxxxxx-nw.a.run.app", text)  # the hashed run.app URL
    sys.stdout.write(text)
    sys.stdout.flush()
