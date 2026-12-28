"""Apply PvP77 UI hooks after the earlier generation hooks; --check never writes."""
import argparse
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true")
check = parser.parse_args().check
for rel, old, new in json.loads(Path(__file__).with_name("pvp77_ui_edits.json").read_text(encoding="utf8")):
    path = root / rel
    raw = path.read_bytes()
    # PvP84 moved the original solo77 launcher to a root mode card.
    if rel.endswith("pm_menu_view.cpp") and "solo77" in new:
        replacement = ('SV("闯关模式"),SV("继续游戏"),SV("solo77")' if "闯关模式" in new
                       else 'L_action=="solo77"?V::tuple({SV("solo77"),SV("modes")})')
        if raw.count(replacement.encode("utf8")) == 1:
            continue
    nl = b"\r\n" if b"\r\n" in raw else b"\n"
    old, new = (s.encode("utf8").replace(b"\n", nl) for s in (old, new))
    if raw.count(new) == 1:
        continue
    if check or raw.count(old) != 1:
        raise SystemExit(f"Missing or ambiguous PvP77 hook in {rel}: {new[:110]!r}")
    path.write_bytes(raw.replace(old, new))
print("PvP77 hooks checked")
