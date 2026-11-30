"""Extend both wave08 draft heads with the PvP79 secret rows."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "extract/data"
MODEL = DATA / "pvp/ai/ranked-fast-heads.json"
MIXES = {
    "secret:三叶草": {"secret:黄油": 0.5, "plant:三叶草": 0.5},
    "zsecret:蹦蹦": {"zsecret:体育生": 0.5, "zsecret:加急": 0.25,
                    "zombie:蹦蹦僵尸": 0.125, "zombie:黑蹦蹦僵尸": 0.125},
}


def read(path):
    return json.loads(path.read_bytes())


def extend(bundle):
    catalog = read(DATA / "catalog.json")["CARDS"]
    old_keys = bundle["keys"]
    keys = sorted(catalog)
    if set(old_keys) - set(keys) or set(keys) - set(old_keys) - MIXES.keys():
        raise ValueError("Draft vocabulary differs by more than the two supported secrets")
    for side in ("plant", "zombie"):
        head = bundle[side]
        if (len(head["cards"]) != len(old_keys) + 1 or len(head["prior"]) != len(old_keys)
                or len(head["coverage"]) != len(old_keys) or any(len(row) != 96 for row in head["cards"])):
            raise ValueError(f"Invalid wave08 {side} head dimensions")
        embeddings = dict(zip(old_keys, head["cards"][:-1]))
        priors = dict(zip(old_keys, head["prior"]))
        coverage = dict(zip(old_keys, head["coverage"]))
        for key, weights in MIXES.items():
            embeddings[key] = [sum(value * weights[parent] for parent, value in zip(weights, column))
                               for column in zip(*(embeddings[parent] for parent in weights))]
            priors[key] = sum(priors[parent] * weight for parent, weight in weights.items())
            coverage[key] = True
        head["cards"] = [embeddings[key] for key in keys] + [head["cards"][-1]]
        head["prior"] = [priors[key] for key in keys]
        head["coverage"] = [coverage[key] for key in keys]
    bundle["build"] = read(DATA / "__init__.json")["BUILD"]
    bundle["keys"] = keys
    bundle["sides"] = [catalog[key]["side"] for key in keys]
    bundle["new_card_initialization"].update(MIXES)
    return bundle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=MODEL)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = extend(read(args.source))
    if args.check:
        if read(MODEL) != result:
            raise SystemExit("Exported draft heads do not match the catalog and secret initialization")
    else:
        MODEL.write_bytes(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print(f'{len(result["keys"])} draft rows per head, build {result["build"]}')
