"""Sandbox entrypoint for the Quiet Options Basket entry.

The grader runs this file with no network and no secrets. Its only job is to
hand the bind receipt to the scorer: copy PREDICTED.json, which sits beside
this file in the repo (mounted at /bot in the sandbox), into /output.
"""

import json
import os
import shutil
import sys


def find_source():
    """Return the first existing PREDICTED.json near this script."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "PREDICTED.json"),
        "/bot/PREDICTED.json",
        os.path.join(os.getcwd(), "PREDICTED.json"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def main():
    source = find_source()
    if source is None:
        print("PREDICTED.json not found next to main.py", file=sys.stderr)
        return 1

    # Sanity-check the receipt before copying so a corrupt file fails loudly
    # here instead of silently at scoring time.
    with open(source, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    for field in ("handle", "order", "receipt"):
        if field not in payload:
            print(f"PREDICTED.json is missing {field!r}", file=sys.stderr)
            return 1

    os.makedirs("/output", exist_ok=True)
    destination = "/output/PREDICTED.json"
    shutil.copyfile(source, destination)
    print(f"copied {source} -> {destination} for handle {payload['handle']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
