"""Reapply the PvP79 UI extensions to reviewed translated modules."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def apply(check=False, only=None):
    patches = json.loads((ROOT / "tools/pvp79_ui_hooks.json").read_text("utf8"))
    for patch in patches:
        path = ROOT / patch["file"]
        if only and path.name != only:
            continue
        text = path.read_text("utf8")
        if patch["after"] in text:
            continue
        if check or text.count(patch["before"]) != 1:
            raise SystemExit(f"Missing PvP79 UI hook in {path.name}")
        path.write_text(text.replace(patch["before"], patch["after"], 1), encoding="utf8")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    apply(parser.parse_args().check)
