"""Fetch the real invoices the measurements use, and check they are the same files.

The PDFs themselves are not redistributed in this repo: they are other people's
documents, published on their own sites, with no licence that clearly allows
copying them here. What is kept is what makes the measurement reproducible: the
source URL, the SHA-256 of the exact file measured, its page count and a note on
its layout, all in data/manifest.json.

    python -m src.fetch_real          # fetch whatever is missing
    python -m src.fetch_real --check  # only verify what is already here

If a hash does not match, the file on that site has changed and any number
measured on the new file is a different number. The script says so instead of
quietly measuring something else.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "data" / "manifest.json"
DIRECTORIES = {"inv_": ROOT / "data" / "real", "h": ROOT / "data" / "heldout",
               "g": ROOT / "data" / "heldout2", "eta": ROOT / "data" / "real",
               "zatca": ROOT / "data" / "real"}


def target(name: str) -> Path:
    if name.startswith("inv_"):
        return ROOT / "data" / "real" / name
    if name.startswith("eta") or name.startswith("zatca"):
        return ROOT / "data" / "real" / name
    if name.startswith("g"):
        return ROOT / "data" / "heldout2" / name
    return ROOT / "data" / "heldout" / name


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    check_only = "--check" in sys.argv
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    missing, changed, ok = [], [], 0
    for name, entry in manifest.items():
        path = target(name)
        if path.exists():
            if digest(path) == entry["sha256"]:
                ok += 1
            else:
                changed.append(name)
            continue
        if check_only:
            missing.append(name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(entry["url"], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            path.write_bytes(response.read())
        if digest(path) == entry["sha256"]:
            ok += 1
            print(f"fetched {name}")
        else:
            changed.append(name)
            print(f"CHANGED {name}: the file at that URL is not the one that was measured")
    print(f"{ok} of {len(manifest)} files match the recorded hash")
    for name in missing:
        print(f"missing: {name} - run python -m src.fetch_real")
    for name in changed:
        print(f"changed: {name} - the source no longer serves the measured file; any number "
              f"measured on it now is a different number")


if __name__ == "__main__":
    main()
