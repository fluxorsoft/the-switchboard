"""Just enough of the APISIX route file to list its routes, consumers and consumer groups (no YAML package needed)."""
import re
from pathlib import Path


def summary(path: Path):
    text = Path(path).read_text(encoding="utf-8")
    section, routes, consumers, groups = None, [], [], []
    for ln in text.splitlines():
        top = re.match(r"^([a-z_]+):", ln)
        if top:
            section = top.group(1)
            continue
        m = re.match(r"^  - (?:id|username): (\S+)", ln)
        if m:
            {"routes": routes, "consumers": consumers, "consumer_groups": groups}.get(section, []).append(m.group(1))
    return routes, consumers, groups
