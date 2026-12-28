"""Verified native ranked drafts and group-isolated training inputs."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np



SIDES = ("plant", "zombie")
VERSIONS = ("pvp83-r2", "pvp83-r3")
OUTCOMES = ("plant", "T", "zombie")
STAGES = ("opening_ban", "opening_pick", "second_ban", "final_pick")
CHANGED = {"zombie:矿工僵尸", "zombie:投篮车僵尸"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_rows(path):
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def matchup(row):
    return tuple(tuple(sorted(row["decks"][side])) for side in SIDES)


class Groups:
    def __init__(self, n):
        self.parent = list(range(n))

    def root(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, i, j):
        i, j = self.root(i), self.root(j)
        if i != j:
            self.parent[max(i, j)] = min(i, j)


def split_rows(rows, seed, folds=5, holdout=0.12, latest_version=VERSIONS[1]):
    """A shared seed OR exact final matchup keeps all linked rows in one group."""
    groups = Groups(len(rows))
    seed_index, matchup_index = {}, {}
    for i, row in enumerate(rows):
        for mapping, key in ((seed_index, row["seed"]), (matchup_index, matchup(row))):
            if key in mapping:
                groups.join(i, mapping[key])
            else:
                mapping[key] = i
    members = {}
    for i in range(len(rows)):
        members.setdefault(groups.root(i), []).append(i)
    rng = np.random.default_rng(seed)
    grouped = list(members.values())
    rng.shuffle(grouped)
    target = max(1, round(sum(row["source_version"] == latest_version for row in rows) * holdout))
    if not any(row["source_version"] == latest_version for row in rows):
        raise ValueError(f"A pure {latest_version} validation sample is required")
    counts = np.zeros(folds, dtype=np.int64)
    assigned = np.full(len(rows), -2, dtype=np.int16)
    held_r3 = 0
    for group in grouped:
        n_r3 = sum(rows[i]["source_version"] == latest_version for i in group)
        if n_r3 and held_r3 < target:
            assigned[group] = -1
            held_r3 += n_r3
            continue
        f = int(counts.argmin())
        assigned[group] = f
        counts[f] += len(group)
    if not held_r3 or not np.all(counts):
        raise ValueError(f"Insufficient isolated r3/fit groups: held={held_r3}, folds={counts.tolist()}")
    assert not (set(rows[i]["seed"] for i in np.where(assigned == -1)[0]) &
                set(rows[i]["seed"] for i in np.where(assigned >= 0)[0]))
    assert not (set(matchup(rows[i]) for i in np.where(assigned == -1)[0]) &
                set(matchup(rows[i]) for i in np.where(assigned >= 0)[0]))
    return assigned


@dataclass
class Corpus:
    rows: list
    base: dict
    catalogs: list
    keys: list
    owner: np.ndarray
    decks: np.ndarray
    versions: np.ndarray
    outcomes: np.ndarray
    fold: np.ndarray
    attributes: np.ndarray
    ids: dict
    changed_cards: set | None = None

    def weights(self, blind_weight, old_weight, changed_weight):
        frequency = Counter(matchup(row) for row in self.rows)
        values = []
        for i, row in enumerate(self.rows):
            w = 1.0
            if self.versions[i] == 0:
                changed = self.changed_cards if self.changed_cards is not None else CHANGED
                w = changed_weight if any(c in changed for side in SIDES for c in row["decks"][side]) else old_weight
            if row["sample_kind"] == "historical_gate":
                w *= blind_weight / np.sqrt(frequency[matchup(row)])
            values.append(w)
        return np.asarray(values, dtype=np.float32)


def load(root, seed=83261221, folds=5, limit=None, retain_history=True):
    import deckvalue_attr
    root = Path(root)
    manifest = read_json(root / "manifest.json")
    rule_versions = tuple(manifest.get("rule_versions", VERSIONS))
    if len(rule_versions) != 2:
        raise ValueError("Expected historical and current rules in the training manifest")
    for name, expected in manifest["files"].items():
        if sha256(root / name) != expected:
            raise ValueError(f"Input fingerprint mismatch: {name}")
    base = read_json(root / "base.json")
    keys = base["keys"]
    if keys != sorted(set(keys)) or base["build"] != manifest["version"]:
        raise ValueError("Wrong draft anchor for frozen rules")
    catalogs = [read_json(root / f"catalog-{version}.json")["cards"] for version in rule_versions]
    ids = {k: i for i, k in enumerate(keys)}
    owner = np.asarray([SIDES.index(side) for side in base["sides"]], dtype=np.int8)
    rows = []
    sealed = set(manifest.get("sealed_seeds", []))
    for name in manifest["shards"]:
        for row in read_rows(root / name):
            if row["split_role"] != "train":
                continue
            if row["seed"] in sealed:
                raise ValueError(f"Sealed seed in training shard: {row['seed']}")
            validate_row(row, ids, owner, rule_versions)
            columns = ("seed", "decks", "game", "source_version", "source_run", "split_role", "sample_kind")
            if retain_history:
                # Native legal masks repeat card strings tens of millions of times.
                for step in row["history"]:
                    if "legal_offers" in step:
                        step["legal_offers"] = [sys.intern(k) if k is not None else None for k in step["legal_offers"]]
                columns += ("bans", "history")
            rows.append({key: row[key] for key in columns})
    if limit and len(rows) > limit:
        # Stratify by rule version rather than accidentally starving r3 validation.
        rng = np.random.default_rng(seed)
        r3 = [i for i, row in enumerate(rows) if row["source_version"] == rule_versions[1]]
        old = [i for i, row in enumerate(rows) if row["source_version"] == rule_versions[0]]
        n3 = min(len(r3), max(min(limit // 2, len(r3)), limit - len(old)))
        chosen = [*rng.choice(r3, n3, replace=False), *rng.choice(old, limit - n3, replace=False)]
        rows = [rows[i] for i in sorted(chosen)]
    groups = split_rows(rows, seed, folds=folds, latest_version=rule_versions[1])
    decks = np.asarray([[[ids[k] for k in row["decks"][s]] for s in SIDES] for row in rows], dtype=np.int16)
    versions = np.asarray([rule_versions.index(row["source_version"]) for row in rows], dtype=np.int8)
    outcomes = np.asarray([OUTCOMES.index(row["game"]["regular"]) for row in rows], dtype=np.int8)
    # Fit catalog normalization jointly with distinct version-specific attribute rows.
    version_cards = {f"{v}:{k}": catalog[k] for v, catalog in enumerate(catalogs) for k in keys if k in catalog}
    akeys, _, matrix, _ = deckvalue_attr.attributes(version_cards)
    attr_ids = {key: i for i, key in enumerate(akeys)}
    attrs = np.zeros((len(rule_versions), len(keys), matrix.shape[1]), dtype=np.float32)
    for v in range(len(rule_versions)):
        for i, k in enumerate(keys):
            if f"{v}:{k}" in attr_ids:
                attrs[v, i] = matrix[attr_ids[f"{v}:{k}"]]
    return Corpus(rows, base, catalogs, keys, owner, decks, versions, outcomes, groups, attrs, ids,
                  set(manifest["historical_changed_cards"]) if "historical_changed_cards" in manifest else None)


def validate_row(row, ids, owner, rule_versions=VERSIONS):
    if row["source_version"] not in rule_versions or row["sample_kind"] not in ("collect", "historical_gate"):
        raise ValueError("Unrecognized data provenance")
    if row["game"]["regular"] not in OUTCOMES or len(row["history"]) != 30:
        raise ValueError(f"Invalid native match row {row['seed']}")
    for s, side in enumerate(SIDES):
        deck = row["decks"][side]
        if len(deck) != 7 or len(set(deck)) != 7 or any(owner[ids[k]] != s for k in deck):
            raise ValueError(f"Invalid seven-card deck {row['seed']}")
    picked = {side: [] for side in SIDES}
    bans = []
    for step in row["history"]:
        side = step["side"]
        card = step["card"]
        if step["kind"] not in ("pick", "ban") or step["stage"] not in STAGES:
            raise ValueError("Unexpected native draft action")
        ban = step["kind"] == "ban"
        target = SIDES.index(side) ^ int(ban)
        if not step.get("automatic"):
            legal = step["legal_offers"]
            if (not isinstance(legal, list) or len(set(legal)) != len(legal) or card not in legal or
                any(k is not None and owner[ids[k]] != target for k in legal)):
                raise ValueError(f"Native mask mismatch: seed={row['seed']} step={step['step']}")
        if card is not None:
            (bans if ban else picked[side]).append(card)
    if picked != row["decks"] or bans != row["bans"]:
        raise ValueError(f"Native draft reconstruction mismatch: {row['seed']}")


@dataclass
class Decisions:
    row: np.ndarray
    pools: np.ndarray
    flags: np.ndarray
    candidates: np.ndarray
    mask: np.ndarray
    replacement_pos: np.ndarray
    replacement_id: np.ndarray
    comparable: np.ndarray
    chosen: np.ndarray
    ban: np.ndarray


def starter_grave(meta):
    return (meta.get("side") == "zombie" and meta.get("behavior") == "grave"
            and bool(meta.get("producer")) and meta.get("selectable", True) and meta.get("cost", 999) <= 100)


def is_secret(key):
    return key.startswith(("secret:", "zsecret:"))


def replacement_context(deck, catalog, side):
    present = set(deck)
    required = {catalog.get(key, {}).get("dependency") for key in deck} & present
    starters = {key for key in deck if starter_grave(catalog.get(key, {}))} if side == 1 else set()
    return present, required, starters


def swap_is_comparable(context, from_key, to_key, catalog):
    """Only ask the value model about comparable final decks, not arbitrary legal public actions."""
    if from_key == to_key:
        return True
    present, required, starters = context
    if to_key is None or from_key is None or to_key in present or from_key not in present:
        return False
    if is_secret(from_key) != is_secret(to_key):
        return False
    if from_key in required:
        return False
    dependency = catalog.get(to_key, {}).get("dependency") or ""
    if dependency and (dependency not in present or dependency == from_key):
        return False
    if starters == {from_key} and not starter_grave(catalog.get(to_key, {})):
        return False
    return True


def pack_decisions(corpus, side):
    n = len(corpus.keys)
    ids, owner = corpus.ids, corpus.owner
    counts = [len(step["legal_offers"]) for row in corpus.rows for step in row["history"]
              if step["side"] == SIDES[side] and not step.get("automatic") and len(step["legal_offers"]) > 1]
    count = len(counts)
    if not count:
        raise ValueError(f"No nontrivial native decisions for {SIDES[side]}")
    width = max(counts)
    pool = np.full((count, 4, 16), n + 1, dtype=np.int16)
    flags_out = np.zeros((count, 11), dtype=np.float32)
    game = np.zeros(count, dtype=np.int32)
    cand = np.full((count, width), n, dtype=np.int16)
    mask = np.zeros((count, width), dtype=np.bool_)
    pos = np.full((count, width), -1, dtype=np.int8)
    repl = np.zeros((count, width), dtype=np.int16)
    comparable = np.zeros((count, width), dtype=np.bool_)
    chosen = np.zeros(count, dtype=np.int16)
    bans_out = np.zeros(count, dtype=np.bool_)
    i = 0
    for gi, row in enumerate(corpus.rows):
        own, enemy, bans = [], [], []
        final = [row["decks"][s] for s in SIDES]
        catalog = corpus.catalogs[corpus.versions[gi]]
        contexts = [replacement_context(deck, catalog, s) for s, deck in enumerate(final)]
        for step in row["history"]:
            acting = SIDES.index(step["side"])
            ban = step["kind"] == "ban"
            current = step["card"]
            if acting == side and not step.get("automatic"):
                legal = step["legal_offers"]
                if len(legal) > 1:
                    own_b = [ids[k] for k in bans if owner[ids[k]] == side]
                    opp_b = [ids[k] for k in bans if owner[ids[k]] != side]
                    pools = [[ids[k] for k in own], [ids[k] for k in enemy], own_b, opp_b]
                    # Match the public-state summary and pool grouping in ranked_fast_heads.h.
                    flags = [float(step["stage"] == stage) for stage in STAGES]
                    flags.extend([float(not ban), float(ban), float(side == 0), float(side == 1),
                                  len(own) / 7, len(enemy) / 7, len(bans) / 16])
                    target = side ^ int(ban)
                    deck = final[target]
                    for group, members in enumerate(pools):
                        pool[i, group, :len(members)] = members
                    game[i] = gi
                    flags_out[i] = flags
                    mask[i, :len(legal)] = True
                    chosen[i] = legal.index(current)
                    bans_out[i] = ban
                    for j, proposed in enumerate(legal):
                        cand[i, j] = n if proposed is None else ids[proposed]
                        if proposed == current:
                            comparable[i, j] = True
                        elif ban and proposed not in deck:
                            # Outside the opposing final deck, the interchange gives
                            # no resolved downstream effect; leave the anchor unchanged.
                            continue
                        else:
                            old, new = (proposed, current) if ban else (current, proposed)
                            if swap_is_comparable(contexts[target], old, new, catalog):
                                pos[i, j] = target * 7 + deck.index(old)
                                repl[i, j] = ids[new]
                                comparable[i, j] = True
                    i += 1
            if current is not None:
                if ban:
                    bans.append(current)
                elif acting == side:
                    own.append(current)
                else:
                    enemy.append(current)
    assert i == count
    return Decisions(game, pool, flags_out, cand, mask, pos, repl, comparable, chosen, bans_out)
