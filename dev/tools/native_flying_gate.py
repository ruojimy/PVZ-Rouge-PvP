"""Verify the flying plant interactions in the production kernel, including the coverage denominator."""
import argparse
from pathlib import Path

from native_charm_gate import ROOT, run_native_gate


# New always-flying cards are included from the shipped catalog. The named forms also
# prevent losing coverage when a card accidentally loses its flying flag.
REQUIRED = {"plant:旋转芜菁", "plant:旋转菠萝", "plant:芦笋战机", "plant:幽灵辣椒", "plant:三叶草"}
CONDITIONAL = {("plant:路灯花", "secret:光疗"), ("plant:海蘑菇", "secret:水兵")}
NO_AIR_SHELL = {"plant:幽灵辣椒", "plant:三叶草"}
REQUIRED_SHELLS = {"plant:南瓜头", "plant:阳光藤蔓", "plant:忧郁藤蔓", "plant:抓人草"}


def verify(report, cards):
    forms = {(key, "") for key, card in cards.items() if key.startswith("plant:") and card.get("selectable") and card.get("allow_air")}
    forms.update((key, "") for key in REQUIRED)
    forms.update(CONDITIONAL)
    shells = REQUIRED_SHELLS | {key for key, card in cards.items() if card.get("selectable") and card.get("behavior") == "vine"}
    expected = {(host, secret, dense, copy) for host, secret in forms for dense in (False, True) for copy in (False, True)}
    errors, seen = [], set()
    groups = report.get("checks", [])
    if len(groups) != 1 or groups[0].get("name") != "flying80":
        return ["Missing flying80 production group"], len(expected)
    if report.get("failures") != 0 or groups[0].get("passed") is not True:
        errors.append("Native flying assertions failed")
    for row in groups[0].get("evidence", []):
        case = tuple(row.get(k) for k in ("host", "book", "dense", "copy"))
        label = row.get("id", "?")
        if case in seen or case not in expected or row.get("passed") is not True:
            errors.append(label + ": " + row.get("error", "duplicate or unreviewed form"))
            continue
        seen.add(case)
        host, book, dense, copy = case
        layers = row.get("layers", [])
        accepted = host not in NO_AIR_SHELL
        if (len(layers) != len(shells) or {s.get("card") for s in layers} != shells or
                any(s.get("accepted") is not accepted for s in layers)):
            errors.append(label + ": missing or incorrect shell result")
        if (row.get("teleport") is not True or row.get("peer_preview") is not True or row.get("body_limit") != (3 if dense else 1) or
                row.get("thief") is not (accepted and book != "secret:水兵") or row.get("ticks_before_shovel", 0) < 350):
            errors.append(label + ": incomplete interaction evidence")
    errors.extend("Missing " + repr(case) for case in sorted(expected - seen))
    return errors, len(expected)


def run(exe, out, timeout):
    return run_native_gate(exe, out, timeout, "flying80", verify)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--exe", type=Path, default=ROOT / "build/app-typed72-v2/Release/pvp76r3_audit.exe")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    gate = run(args.exe, args.out, args.timeout)
    print(gate)
    raise SystemExit(0 if gate["passed"] else 1)
