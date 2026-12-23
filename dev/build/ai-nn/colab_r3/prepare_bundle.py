"""Freeze reviewed shard inputs and portable code into a transferable batch."""

import argparse
import json
import shutil
import time
import zipfile
from dataclasses import fields
from pathlib import Path

import numpy as np

from corpus import load, pack_decisions, read_json, read_rows, sha256, SIDES
from trainer_v2 import write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    shards = parser.add_mutually_exclusive_group(required=True)
    shards.add_argument("--shards", type=Path, nargs="+")
    shards.add_argument("--shard-plan", type=Path,
                        help="Frozen round-plan.json containing the shard path list")
    parser.add_argument("--pack", action="store_true", help="Precompute native decision tensors on the local CPU")
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    study = args.study.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    payload = out / "payload"
    payload.mkdir()
    release = Path(read_json(study / "pinned-release.json")["release"])
    anchor = release / "extract/data/pvp/ai/ranked-fast-heads.json"
    if not anchor.exists():
        raise FileNotFoundError(anchor)
    mappings = {
        "base.json": anchor,
        "catalog-pvp83-r2.json": study.parent / "ai-pvp83-r2/unified/catalog-pvp83-r2.json",
        "catalog-pvp83-r3.json": study / "catalog-pvp83-r3.json",
    }
    for name, path in mappings.items():
        shutil.copyfile(path, payload / name)
    for name in ("corpus.py", "deckvalue_attr.py", "networks.py", "trainer_v2.py"):
        shutil.copyfile(source / name, payload / name)
    sealed = set(read_json(study / "sealed-seeds.json")["seeds"])
    files = []
    count = 0
    source_games = {}
    selected_shards = args.shards if args.shards is not None else [
        Path(name) for name in read_json(args.shard_plan)["shards"]]
    if not selected_shards:
        raise ValueError("No selected training shards")
    for shard in selected_shards:
        shard = shard.resolve()
        eligible = 0
        for row in read_rows(shard):
            if row["split_role"] == "train":
                if row["seed"] in sealed:
                    raise ValueError(f"Sealed seed in training shard: {shard.name}: {row['seed']}")
                eligible += 1
                source_games[row["source_version"]] = source_games.get(row["source_version"], 0) + 1
            else:
                raise ValueError(f"Do not upload sealed/nontraining shard: {shard}")
        count += eligible
        if shard.name in files:
            raise ValueError(f"Duplicate shard basename: {shard.name}")
        shutil.copyfile(shard, payload / shard.name)
        files.append(shard.name)
    manifest = {"version": "1.6.0.83-typed.20261221-r3", "shards": files, "sealed_seeds": sorted(sealed),
                "games": count, "source_games": source_games, "group_seed": 83261221,
                "files": {p.name: sha256(p) for p in payload.iterdir()}}
    write_json(payload / "manifest.json", manifest)
    start = time.monotonic()
    data = load(payload, seed=manifest["group_seed"], retain_history=args.pack)
    if len(data.rows) != count:
        raise ValueError("Unexpected row count")
    if args.pack:
        for s, side in enumerate(SIDES):
            item = pack_decisions(data, s)
            path = payload / f"decisions-{side}.npz"
            np.savez_compressed(path, **{f.name: getattr(item, f.name) for f in fields(item)})
            manifest["files"][path.name] = sha256(path)
            print("packed", side, len(item.row), round(time.monotonic() - start, 1), flush=True)
        manifest["packed"] = True
        write_json(payload / "manifest.json", manifest)
    archive = out / "bundle.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(payload.iterdir()):
            if path.is_file():
                z.write(path, path.name)
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise ValueError("Corrupt transfer bundle")
    write_json(out / "bundle-receipt.json", {"bundle_sha256": sha256(archive), "manifest_sha256": sha256(payload / "manifest.json"),
               "games": count, "source_games": source_games, "seconds": time.monotonic() - start, "bytes": archive.stat().st_size})
    print(archive, archive.stat().st_size, source_games, flush=True)


if __name__ == "__main__":
    main()
