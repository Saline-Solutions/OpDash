"""Public-facing desktop branding, independent of backend and storage names."""
import json
import re
from pathlib import Path


def brand():
    value = json.loads(Path(__file__).with_name("desktop-brand.json").read_text())
    name, slug = value["name"], value["slug"]
    if not name.strip() or not name.isprintable() or "\\" in name:
        raise ValueError("Enter a printable desktop name without backslashes.")
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", slug) or slug == "operator-inbox":
        raise ValueError("Choose a lowercase desktop slug distinct from operator-inbox.")
    return name, slug


if __name__ == "__main__":
    print(brand()[1])
