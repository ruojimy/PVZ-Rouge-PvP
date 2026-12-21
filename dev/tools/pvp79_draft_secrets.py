"""Extend both wave08 draft heads with the PvP79 secret rows."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "extract/data"
MODEL = DATA / "pvp/ai/ranked-fast-heads.json"
POLICY = DATA / "pvp/ai/seat-policy-v1.json"
MIXES = {
    "secret:三叶草": {"secret:黄油": 0.5, "plant:三叶草": 0.5},
    "zsecret:蹦蹦": {"zsecret:体育生": 0.5, "zsecret:加急": 0.25,
                    "zombie:蹦蹦僵尸": 0.125, "zombie:黑蹦蹦僵尸": 0.125},
    "secret:透视": {"plant:玉米加农炮": 0.6, "secret:核平": 0.4},
    "zsecret:腐化": {"zombie:豌豆僵尸": 0.35, "zombie:机枪僵尸": 0.35, "zsecret:豌豆": 0.3},
}


def read(path):
    return json.loads(path.read_bytes())


def _sum(values):
    total = 0.0
    for value in values:
        total += value
    return total


def extend(bundle, preserve_existing=False):
    catalog = read(DATA / "catalog.json")["CARDS"]
    old_keys = bundle["keys"]
    keys = sorted(catalog)
    if set(old_keys) - set(keys) or set(keys) - set(old_keys) - MIXES.keys():
        raise ValueError("Draft vocabulary differs by more than the supported secrets")
    for side in ("plant", "zombie"):
        head = bundle[side]
        hidden = len(head["cards"][0]) if head.get("cards") else 0
        if (hidden == 0 or len(head["cards"]) != len(old_keys) + 1
                or any(len(row) != hidden for row in head["cards"])):
            raise ValueError(f"Invalid draft {side} card embedding dimensions")
        has_prior = "prior" in head
        has_cov = "coverage" in head
        if (has_prior and len(head["prior"]) != len(old_keys)) or (has_cov and len(head["coverage"]) != len(old_keys)):
            raise ValueError(f"Invalid draft {side} prior/coverage dimensions")
        embeddings = dict(zip(old_keys, head["cards"][:-1]))
        priors = dict(zip(old_keys, head["prior"])) if has_prior else None
        coverage = dict(zip(old_keys, head["coverage"])) if has_cov else None
        for key, weights in MIXES.items():
            if preserve_existing and key in embeddings:
                continue
            embeddings[key] = [_sum(value * weights[parent] for parent, value in zip(weights, column))
                               for column in zip(*(embeddings[parent] for parent in weights))]
            if priors is not None:
                priors[key] = _sum(priors[parent] * weight for parent, weight in weights.items())
            if coverage is not None:
                coverage[key] = True
        head["cards"] = [embeddings[key] for key in keys] + [head["cards"][-1]]
        if priors is not None:
            head["prior"] = [priors[key] for key in keys]
        if coverage is not None:
            head["coverage"] = [coverage[key] for key in keys]
    bundle["build"] = read(DATA / "__init__.json")["BUILD"]
    bundle["keys"] = keys
    bundle["sides"] = [catalog[key]["side"] for key in keys]
    bundle.setdefault("new_card_initialization", {}).update(MIXES)
    return bundle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=MODEL)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = extend(read(args.source), preserve_existing=True)
    policy = read(POLICY)
    policy_out = dict(policy, draft=extend(dict(policy["draft"]), preserve_existing=True))
    if args.check:
        if read(MODEL) != result:
            raise SystemExit("Exported draft heads do not match the catalog and secret initialization")
        if read(POLICY) != policy_out:
            raise SystemExit("Installed seat policy draft head does not match the catalog and build")
    else:
        MODEL.write_bytes(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        POLICY.write_bytes(json.dumps(policy_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print(f'{len(result["keys"])} draft rows per head, build {result["build"]}')
