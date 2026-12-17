"""Production charm gate used by the native suite and focused reruns (Python 3.8+)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SEATS = ("duel-none", "duel-plant", "duo-none", "duo-plant", "duo-plant2")
# Review the bite contract when adding a new attacker. Independent attacks also
# need a contact scenario below, even when their unit shares a mobile prototype.
BITE_GROUPS = {
    0: "稻草人",
    10: """普通僵尸 掷弹兵僵尸 路障僵尸 铁桶僵尸 垃圾桶僵尸 钢门普通僵尸 铁桶钢门僵尸 报纸僵尸
           橄榄球僵尸 撑杆跳僵尸 梯子僵尸 传送带僵尸 蹦蹦僵尸 气球僵尸 矿工僵尸 雪人僵尸 潜水僵尸
           海豚僵尸 鸭子普通僵尸 鸭子路障僵尸 鸭子铁桶僵尸 旗帜僵尸 伴舞僵尸 舞王僵尸 小鬼僵尸
           史莱姆僵尸 中型史莱姆 小型史莱姆 雪橇车僵尸 雪橇车小队 投篮车僵尸 小丑僵尸 飞贼僵尸
           豌豆僵尸 机枪僵尸 大喷菇僵尸 坚果僵尸 高坚果僵尸 毁灭菇僵尸 辣椒僵尸 倭瓜僵尸 三叶草僵尸
           路灯花僵尸 萝卜伞僵尸 吸金磁僵尸 黑蹦蹦僵尸 滚桶僵尸 小鬼炮 钩索僵尸 死神僵尸 海盗鹦鹉
           雪橇车小队僵尸 盾卫僵尸""",
    30: "墓碑吞噬者僵尸 黑普通僵尸 黑路障僵尸 黑铁桶僵尸 黑旗帜僵尸 黑撑杆僵尸 黑橄榄僵尸 乌鸦",
    40: "海盗船长",
    100: "巨人僵尸 红眼巨人 角斗士巨人",
}
INNATE_FAST = set("橄榄球僵尸 黑橄榄僵尸 小鬼僵尸 小型史莱姆 飞贼僵尸".split())
ROUTES = {"海盗鹦鹉": "flyer", "乌鸦": "flyer", "稻草人": "passive", "雪橇车僵尸": "vehicle",
          "投篮车僵尸": "vehicle", "小鬼炮": "vehicle", "克苏鲁之仆": "terraria"}
BITE = {name: damage for damage, names in BITE_GROUPS.items() for name in names.split()}


def verify(report, cards):
    roster = {key[7:] for key, card in cards.items() if key.startswith("zombie:") and card["behavior"] != "grave"}
    reviewed = set(BITE) | {"克苏鲁之仆"}
    errors = []
    if roster != reviewed:
        errors.append("Review attack routes for added/removed cards: " + repr(sorted(roster ^ reviewed)))
    expected = {}
    for seat in SEATS:
        active = not seat.endswith("-none")
        multiplier = 0.5 if active else 1
        for name, base in BITE.items():
            fast = name in INNATE_FAST
            expected["zombie:" + name + "/" + seat] = dict(route=ROUTES.get(name, "mobile"), innate_fast=fast,
                incoming=base * multiplier, outgoing=base, normal_clock=2 if fast else 1,
                charmed_clock=2 if active or fast else 1)
            if ROUTES.get(name, "mobile") in ("mobile", "passive"):
                # A giant can attack after being charmed. The reciprocal bite
                # triggered by its opponent only applies to size-two bodies.
                expected["zombie:" + name + "/" + seat].update(
                    contact_out=base, contact_in=0 if name in ("巨人僵尸", "红眼巨人", "角斗士巨人") else base * multiplier)
        expected["zombie:克苏鲁之仆/" + seat] = dict(route="terraria", mushroom_immune=True)
        for name in ("普通僵尸", "黑蹦蹦僵尸", "海盗鹦鹉", "乌鸦"):
            for direction in ("in", "out"):
                expected["contact/{}/{}/{}".format(name, seat, direction)] = dict(loss=BITE[name] * (multiplier if direction == "in" else 1))
        for name, damage in (("蹦蹦僵尸", 10), ("黑蹦蹦僵尸", 30)):
            for direction in ("in", "out"):
                expected["stomp/{}/{}/{}".format(name, seat, direction)] = dict(
                    loss=damage * (multiplier if direction == "in" else 1))
        for name in ("普通僵尸", "黑蹦蹦僵尸"):
            expected["mushroom/{}/{}".format(name, seat)] = dict(converted=True, consumed=True)
        for state, base in (("paper-intact", 10), ("paper-broken", 40), ("grave-above", 30),
                            ("grave-half", 60), ("grave-below", 60)):
            for direction in ("in", "out"):
                damage = base * (multiplier if direction == "in" else 1)
                rage = state == "paper-broken"
                clock = 1 + 4 * rage + int(active and direction == "out")
                expected["state/{}/{}/{}".format(state, seat, direction)] = dict(
                    loss=damage, packet=damage, clock=clock, berserk=rage)
        expected["projectile/" + seat] = dict(loss=20)
        expected["crush/" + seat + "/ally"] = dict(crushed=False, survivor_hp_unchanged=True)
        expected["crush/" + seat + "/enemy"] = dict(crushed=True)
    checks = report.get("checks", [])
    if len(checks) != 1 or checks[0].get("name") != "charm79":
        return ["Missing charm79 production group"], len(expected)
    if report.get("failures") != 0 or checks[0].get("passed") is not True:
        errors.append("Native charm assertions failed")
    seen = set()
    for row in checks[0].get("evidence", []):
        key = row["id"]
        if key in seen or key not in expected:
            errors.append("Duplicate or unexpected case: " + key)
        seen.add(key)
        if row.get("passed") is not True:
            errors.append(key + ": " + str(row.get("error", "did not run")))
            continue
        if key.startswith("state/grave-"):
            state = key.split("/")[1]
            offset = {"grave-above": 1, "grave-half": 0, "grave-below": -1}.get(state)
            hp = row.get("hp_at_attack")
            maximum = row.get("max_hp")
            if offset is None or not isinstance(maximum, (int, float)) or maximum <= 0 or hp != maximum / 2 + offset:
                errors.append(key + ": gravebuster was not at the requested HP boundary")
        for field, value in expected.get(key, {}).items():
            actual = row.get(field)
            if actual != value or isinstance(actual, bool) != isinstance(value, bool):
                errors.append("{} {}: expected {!r}, measured {!r}".format(key, field, value, actual))
    if expected.keys() - seen:
        errors.append("Missing cases: " + ", ".join(sorted(expected.keys() - seen)))
    return errors, len(expected)


def digest(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def run_native_gate(exe, out, timeout, group, verify_report):
    out.mkdir(parents=True, exist_ok=False)
    result = dict(passed=False)
    try:
        exe = exe.resolve()
        before = digest(exe)
        env = dict(os.environ, PVP76R3_AUDIT_CASE=group)
        with (out / "audit.log").open("wb") as log:
            rc = subprocess.run([str(exe), str(out.resolve())], cwd=str(ROOT), env=env,
                                stdout=log, stderr=subprocess.STDOUT, timeout=timeout).returncode
        report = json.loads((out / "results.json").read_text(encoding="utf-8"))
        cards = json.loads((ROOT / "extract/data/catalog.json").read_text(encoding="utf-8"))["CARDS"]
        errors, expected = verify_report(report, cards)
        if before != digest(exe):
            errors.append("Audit executable changed during the run")
        result.update(passed=not errors and rc == 0, exit=rc, expected=expected, errors=errors,
                      raw_report_sha256=digest(out / "results.json"), executable_sha256=before)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        result["error"] = str(exc)
    (out / "gate.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def run(exe, out, timeout):
    return run_native_gate(exe, out, timeout, "charm79", verify)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--exe", type=Path, default=ROOT / "build/app-typed72-v2/Release/pvp76r3_audit.exe")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    result = run(args.exe, args.out, args.timeout)
    print(json.dumps(result, ensure_ascii=True))
    raise SystemExit(0 if result["passed"] else 1)
