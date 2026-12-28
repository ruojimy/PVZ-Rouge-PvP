"""Verify frozen PvP83 r3 environment & collect pure PvP83 r3 7+7 ranked games with native legal_offers.

Subcommands:
  --mode verify   Verify frozen r3 binaries, export catalog-pvp83-r4.json & atlas.bin, verify draft-1 vs draft-2
                  exact C++ forward parity, all_legal loading, and 2 cold-start 600s battles (0 ai_error).
  --mode collect  Collect pure PvP83 r3 games with native legal_offers, rotating League opponents & targeted
                  r3 balance-changed card exploration, enforcing thermal/RAM/CPU/disk limits, writing atomic
                  resumable shards + updating collab/antigravity-status.json.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(r"c:\Users\xiech\Downloads\PVZ_rougePvP_native")
R3_ROOT = ROOT / "test_results/ai-pvp83-r4"
BIN = R3_ROOT / "build/Release"
PINNED = R3_ROOT / "pinned-release.json"
LIMITS_PATH = R3_ROOT / "runtime-limits.json"
SEALED_PATH = R3_ROOT / "sealed-seeds.json"
CATALOG_PATH = R3_ROOT / "catalog-pvp83-r4.json"
ATLAS_JSON = R3_ROOT / "atlas.json"
ATLAS_BIN = R3_ROOT / "atlas.bin"
LEAGUE_DIR = R3_ROOT / "league"
SCRATCH_ROOT = Path(os.environ["LOCALAPPDATA"]) / "PVZNativeTestScratch/pvp83-r4"
EXPECTED_VERSION = "1.6.0.83-typed.20261223-r4"
SIDES = ("plant", "zombie")
STAGES = ("opening_ban", "opening_pick", "second_ban", "final_pick")
TOP8_WEIGHTS = np.asarray([0.29, 0.20, 0.15, 0.12, 0.09, 0.07, 0.05, 0.03], dtype=np.float64)
R3_CHANGED_CARDS = {"plant:仙人掌", "plant:冰冻生菜", "plant:吸金磁", "plant:寒冰射手", "plant:寒冰辣椒",
                    "plant:磁力菇", "plant:金盏花", "secret:磁力", "zombie:吸金磁僵尸"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def gelu_np(x: np.ndarray) -> np.ndarray:
    return 0.5 * x * (1.0 + np.vectorize(math.erf)(x * 0.7071067811865475)).astype(np.float32)


def _act_np(x: np.ndarray, name: str) -> np.ndarray:
    if name == "gelu":
        return gelu_np(x)
    if name == "tanh":
        return np.tanh(x).astype(np.float32)
    if name == "relu":
        return np.maximum(x, 0.0).astype(np.float32)
    if name == "silu":
        return (x / (1.0 + np.exp(-x))).astype(np.float32)
    if name == "linear":
        return x.astype(np.float32)
    raise ValueError(f"Unknown activation: {name}")


def _parse_layers(spec: dict, default_act: str) -> list[tuple[np.ndarray, np.ndarray, str]]:
    if "layers" in spec:
        return [
            (np.asarray(l["weights"], dtype=np.float32), np.asarray(l["bias"], dtype=np.float32), l.get("activation", default_act))
            for l in spec["layers"]
        ]
    return [(np.asarray(spec["weights"], dtype=np.float32), np.asarray(spec["bias"], dtype=np.float32), default_act)]


def _run_layers_np(layers: list[tuple[np.ndarray, np.ndarray, str]], x: np.ndarray) -> np.ndarray:
    cur = x
    for w, b, act in layers:
        cur = _act_np(cur @ w.T + b, act)
    return cur


class FastDraftModel:
    """Exact float32 NumPy mirror of C++ ranked_fast_heads.h (supports draft-1 & dynamic multi-layer draft-2)."""

    def __init__(self, path: Path):
        self.path = path
        self.name = path.name
        self.sha256 = sha256_file(path)
        doc = load_json(path)
        self.keys = doc["keys"]
        self.ids = {k: i for i, k in enumerate(self.keys)}
        self.sides = doc["sides"]
        self.none_id = len(self.keys)
        self.heads = {}
        for s in SIDES:
            h = doc[s]
            cards = np.asarray(h["cards"], dtype=np.float32)
            self.heads[s] = dict(
                cards=cards,
                hidden=cards.shape[1],
                shortlist_mode=h.get("shortlist_mode", "prior24_cov"),
                shortlist_k=int(h.get("shortlist_k", 24)),
                prior=np.asarray(h.get("prior", []), dtype=np.float32),
                coverage=np.asarray(h.get("coverage", []), dtype=np.bool_),
                ctx_layers=_parse_layers(h["context"], "gelu"),
                sc_layers=_parse_layers(h["score"], "gelu"),
                out_layers=_parse_layers(h["output"], "linear"),
            )

    def rank_offers(self, side: str, stage: str, ban: bool, mine: list[str], enemy: list[str], bans: list[str], legal_offers: list[str | None]):
        h = self.heads[side]
        hidden = h["hidden"]
        inp = np.zeros(4 * hidden + 11, dtype=np.float32)
        for group, seq in enumerate((mine, enemy, bans)):
            for k in seq:
                idx = self.ids.get(k)
                if idx is None:
                    continue
                g = 3 if (group == 2 and self.sides[idx] != side) else group
                inp[g * hidden : (g + 1) * hidden] += h["cards"][idx]
        inp[4 * hidden :] = np.asarray(
            [float(stage == st) for st in STAGES]
            + [float(not ban), float(ban), float(side == "plant"), float(side == "zombie"),
               len(mine) / 7.0, len(enemy) / 7.0, len(bans) / 16.0],
            dtype=np.float32,
        )
        ctx = _run_layers_np(h["ctx_layers"], inp[None, :])[0]
        # Determine shortlist matching C++ ranked_fast_heads.h
        has_pass = None in legal_offers
        card_ids = [self.ids[k] for k in legal_offers if k is not None and k in self.ids]
        if h["shortlist_mode"] == "all_legal" or h["prior"].size == 0 or h["coverage"].size == 0:
            cands = sorted(card_ids)
        else:
            ordered = sorted(card_ids, key=lambda i: float(h["prior"][i]), reverse=True)
            cands = list(ordered[: h["shortlist_k"]])
            seen = set(cands)
            for i in sorted(card_ids):
                if h["coverage"][i] and i not in seen:
                    cands.append(i)
                    seen.add(i)
        if has_pass:
            cands.append(self.none_id)
        if not cands:
            return []
        cand_arr = np.asarray(cands, dtype=np.int64)
        pair = np.empty((len(cands), ctx.shape[0] + hidden), dtype=np.float32)
        pair[:, : ctx.shape[0]] = ctx
        pair[:, ctx.shape[0] :] = h["cards"][cand_arr]
        feat = _run_layers_np(h["sc_layers"], pair)
        vals = _run_layers_np(h["out_layers"], feat)[:, 0]
        order = np.argsort(-vals, kind="stable")
        ranked = [(None if cands[i] == self.none_id else self.keys[cands[i]], float(vals[i])) for i in order]
        return ranked


class NativeRoom:
    def __init__(self, release_dir: Path, head_path: Path | None = None):
        env = dict(os.environ)
        env["PVP_USERDATA"] = str(SCRATCH_ROOT / "isolated-user")
        env["PVZ_TEST_ROOT"] = str(release_dir)
        if head_path is not None:
            env["PVZ_RANKED_FAST_HEADS"] = str(head_path)
        self.proc = subprocess.Popen(
            [str(BIN / "ranked_draft_room.exe")],
            cwd=str(release_dir),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def ask(self, op: str, **kwargs):
        self.proc.stdin.write((json.dumps(dict(op=op, **kwargs), ensure_ascii=False) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError(f"ranked_draft_room EOF: {self.proc.stderr.read().decode('utf-8', 'replace')}")
        ans = json.loads(line.decode("utf-8"))
        if isinstance(ans, dict) and "error" in ans:
            raise RuntimeError(f"ranked_draft_room error: {ans['error']}")
        return ans

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def query_legal_offers(room: NativeRoom, keys: list[str], sides_map: dict[str, str], action: dict) -> list[str | None]:
    ban = action["kind"] == "ban"
    target = action.get("target", action["category"])
    sec_cat = action["category"] == "secret"
    cand = [
        k for k in keys
        if sides_map[k] == target and (not ban or k.startswith(("secret:", "zsecret:")) == sec_cat)
    ]
    if ban:
        cand.append(None)
    return room.ask("legal", keys=cand, count=len(cand) + 1)


def to_draft2(doc: dict, shortlist_mode: str | None, revision: str) -> dict:
    out = deepcopy(doc)
    out.update(format="pvz-ranked-fast-draft-2", schema_version=2, revision=revision)
    for s in SIDES:
        h = doc[s]
        head = {
            "shortlist_mode": shortlist_mode or h.get("shortlist_mode", doc.get("shortlist_mode", "prior24_cov")),
            "shortlist_k": h.get("shortlist_k", doc.get("shortlist_k", 24)),
            "temperature": 0.0,
            "top_k": 0,
            "cards": h["cards"],
        }
        for name, activation in (("context", "gelu"), ("score", "gelu"), ("output", "linear")):
            layer = h[name]
            head[name] = deepcopy(layer) if "layers" in layer else {"layers": [{**layer, "activation": activation}]}
        if "prior" in h and "coverage" in h:
            head["prior"] = h["prior"]
            head["coverage"] = h["coverage"]
        out[s] = head
    return out


def result_at(outcome: dict) -> str:
    if not outcome.get("finished"):
        return "T"
    r = outcome.get("result")
    if isinstance(r, dict) and r.get("winner") in SIDES:
        return r["winner"]
    if isinstance(r, dict) and r.get("winner") in ("draw", None):
        return "D"
    raise ValueError(f"Unexpected outcome: {outcome}")


def run_cold_battle(release_dir: Path, scene: dict, tag: str, limit_seconds: int = 600, export_atlas_if_missing: bool = False,
                    record_deployments: bool = False, reserve_probe: tuple[Path, int] | None = None):
    case_dir = SCRATCH_ROOT / "cases" / f"{tag}-{os.getpid()}-{threading.get_ident()}"
    if case_dir.exists():
        shutil.rmtree(case_dir, ignore_errors=True)
    case_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PVP_USERDATA"] = str(SCRATCH_ROOT / "isolated-user")
    env["PVZ_TEST_ROOT"] = str(release_dir)
    env["PVZ_AI_POLICY"] = str(release_dir / "extract/data/pvp/ai/seat-policy-v1.json")
    event_binary = BIN / "event_match.exe"
    if reserve_probe is not None:
        event_binary, suns = reserve_probe
        env["PVZ_R4_RESEARCH_PLANT_RESERVE"] = str(suns)
    try:
        opening_path = case_dir / "opening.json"
        cold_path = case_dir / "cold.json"
        draw_path = case_dir / "draw.json"
        opening_path.write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")

        if export_atlas_if_missing and not ATLAS_JSON.exists():
            proc = subprocess.run(
                [str(BIN / "native_cold_export.exe"), str(opening_path), str(cold_path), str(ATLAS_BIN)],
                cwd=str(release_dir), env=env, capture_output=True, check=True, timeout=180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            info = json.loads(proc.stdout.decode("utf-8").splitlines()[-1])
            atlas_sha = sha256_file(ATLAS_BIN)
            assert info["atlas_sha256"] == atlas_sha, f"atlas sha mismatch: {info} vs {atlas_sha}"
            shutil.copyfile(Path(str(ATLAS_BIN) + ".draw.json"), draw_path)
            atomic_json(ATLAS_JSON, {"path": str(ATLAS_BIN), "sha256": atlas_sha})
        else:
            atlas = load_json(ATLAS_JSON)
            proc = subprocess.run(
                [str(BIN / "native_cold_export.exe"), str(opening_path), str(cold_path), "--draw-only", str(draw_path)],
                cwd=str(release_dir), env=env, capture_output=True, check=True, timeout=180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            info = json.loads(proc.stdout.decode("utf-8").splitlines()[-1])
            assert info["atlas_sha256"] == atlas["sha256"], "atlas_sha256 mismatch"

        atlas = load_json(ATLAS_JSON)
        cold = load_json(cold_path)
        assert cold["battle"]["mode"] == "duel"
        assert cold["battle"]["rules"] == scene["rules"]
        assert cold["battle"]["bans"] == scene["bans"]
        assert all(cold["players"][s]["deck"] == scene["decks"][s] for s in SIDES)

        rel_atlas = Path(os.path.relpath(atlas["path"], case_dir)).as_posix()
        (case_dir / "index.json").write_text(
            json.dumps({"entries": [{**scene, "id": "000", "cold": "cold.json", "draw": "draw.json"}], "atlas": rel_atlas}, ensure_ascii=False),
            encoding="utf-8",
        )
        out_jsonl = case_dir / "out.jsonl"
        event_log = case_dir / "events.jsonl"
        log_args = ["--log", str(event_log)] if record_deployments else []
        subprocess.run(
            [str(event_binary), "--corpus", str(case_dir), "--id", "000", "--out", str(out_jsonl),
             "--no-records", "--digest-every", "0", "--limit-seconds", str(limit_seconds), "--control-hz", "15", *log_args],
            cwd=str(release_dir), env=env, capture_output=True, check=True, timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        h, f = map(json.loads, out_jsonl.read_bytes().splitlines())
        assert h["seed"] == scene["seed"] and h["decks"] == scene["decks"] and h["rules"] == scene["rules"]
        assert not f.get("ai_error"), f"ai_error: {f.get('ai_error')}"
        game = {
            "regular": result_at(f["regular"]),
            "extended": result_at(f),
            "end": f["time"],
            "hp": f["hp"],
            "digest": f["log_sha256"],
        }
        if record_deployments:
            deployments = {s: {} for s in SIDES}
            with event_log.open(encoding="utf-8") as stream:
                for line in stream:
                    event = json.loads(line)
                    if event.get("event") != "deploy":
                        continue
                    record = deployments[event["side"]].setdefault(event["card"], {"count": 0, "first": event["time"]})
                    record["count"] += 1
            game["deployments"] = deployments
        return game
    finally:
        shutil.rmtree(case_dir, ignore_errors=True)


def do_verify():
    rel = load_json(PINNED)
    assert rel["version"] == EXPECTED_VERSION
    release_dir = Path(rel["release"])
    assert sha256_file(release_dir / "PvZPvPNative.exe") == rel["exe_sha256"]
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    (SCRATCH_ROOT / "isolated-user").mkdir(parents=True, exist_ok=True)

    # 1. Export catalog-pvp83-r4.json
    shipped_draft = LEAGUE_DIR / "shipped-r4.json"
    room = NativeRoom(release_dir, shipped_draft)
    try:
        cat = room.ask("catalog")
        atomic_json(CATALOG_PATH, cat)
        keys = sorted(cat["cards"].keys())
        sides_map = {k: cat["cards"][k]["side"] for k in keys}
        assert len(keys) == 244, f"Expected 244 cards, got {len(keys)}"
    finally:
        room.close()

    # 2. Verify draft-1 C++ vs NumPy exact parity AND draft-2 (prior24_cov & all_legal) C++ cold load
    d1_doc = load_json(shipped_draft)
    d2_p24_path = SCRATCH_ROOT / "verify-draft2-prior24.json"
    d2_all_path = SCRATCH_ROOT / "verify-draft2-alllegal.json"
    atomic_json(d2_p24_path, to_draft2(d1_doc, None, "verify-d2-anchor-parity"))
    atomic_json(d2_all_path, to_draft2(d1_doc, "all_legal", "verify-d2-alllegal"))
    np_model = FastDraftModel(shipped_draft)

    def run_native_greedy(model_path: Path, seed: int, check_numpy: bool = False):
        r = NativeRoom(release_dir, model_path)
        try:
            st = r.ask("start", seed=seed, map="家院", weather="clear", night=False)
            offers_map = {}
            while st["action"] is not None:
                a = st["action"]
                legal = query_legal_offers(r, keys, sides_map, a)
                cpp_card = r.ask("selected")["card"]
                assert cpp_card in legal, f"C++ selected {cpp_card} not in legal"
                if check_numpy:
                    side = a["side"]
                    foe = "zombie" if side == "plant" else "plant"
                    ranked = np_model.rank_offers(side, a["stage"], a["kind"] == "ban", st["decks"][side], st["decks"][foe], st["bans"], legal)
                    assert ranked[0][0] == cpp_card, f"NumPy vs C++ mismatch at step {st['step']}: np={ranked[0]} cpp={cpp_card}"
                offers_map[st["step"]] = legal
                st = r.ask("act", key=cpp_card)
            rules = st["rules"]
            assert rules["build"] == EXPECTED_VERSION and rules["ranked"] and not rules["extra_slot"]
            assert rules["plant_slots"] == 7 and rules["zombie_slots"] == 7
            assert len(st["history"]) == 30 and not st.get("battle_error")
            return dict(seed=seed, map="家院", weather="clear", night=False, rules=rules,
                        decks=st["decks"], bans=st["bans"], draft_history=st["history"])
        finally:
            r.close()

    sc_d1 = run_native_greedy(shipped_draft, 510000001, check_numpy=True)
    sc_d2_p24 = run_native_greedy(d2_p24_path, 510000001, check_numpy=False)
    assert sc_d1["decks"] == sc_d2_p24["decks"] and sc_d1["bans"] == sc_d2_p24["bans"], "Serialized r4 anchor changed native selections!"
    sc_d2_all = run_native_greedy(d2_all_path, 510000002, check_numpy=False)

    # 3. Export atlas.bin & run 2 full 600s cold battles
    t0 = time.time()
    g1 = run_cold_battle(release_dir, sc_d1, "verify-1", limit_seconds=600, export_atlas_if_missing=True)
    g2 = run_cold_battle(release_dir, sc_d2_all, "verify-2", limit_seconds=600, export_atlas_if_missing=False)
    dt = time.time() - t0

    report = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "version": EXPECTED_VERSION,
        "exe_sha256": rel["exe_sha256"],
        "catalog_sha256": sha256_file(CATALOG_PATH),
        "catalog_cards": len(keys),
        "atlas": load_json(ATLAS_JSON),
        "shipped_r4_vs_numpy_exact": True,
        "reserialized_r4_anchor_exact": True,
        "draft2_all_legal_loaded_and_legal": True,
        "battles": [
            {"tag": "verify-1-d1", "seed": sc_d1["seed"], "game": g1},
            {"tag": "verify-2-d2-all", "seed": sc_d2_all["seed"], "game": g2},
        ],
        "two_battle_seconds": round(dt, 2),
    }
    atomic_json(R3_ROOT / "verify-r4-report.json", report)
    print("VERIFY_R3_OK:", json.dumps(report, ensure_ascii=False), flush=True)


def check_guardrails(limits: dict) -> tuple[bool, str, dict]:
    mem = psutil.virtual_memory()
    avail_gib = mem.available / (1024 ** 3)
    disk_gib = shutil.disk_usage(R3_ROOT).free / (1024 ** 3)
    gpu_c = None
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode().strip()
        gpu_c = int(out.splitlines()[0])
    except Exception:
        pass
    info = {"avail_ram_gib": round(avail_gib, 2), "free_disk_gib": round(disk_gib, 1), "gpu_c": gpu_c}
    if avail_gib < float(limits.get("single_lane_min_ram_gib", 3.0)):
        return False, f"low_ram:{avail_gib:.2f}GiB", info
    if disk_gib < 20.0:
        return False, f"low_disk:{disk_gib:.1f}GiB", info
    if gpu_c is not None and gpu_c >= int(limits.get("gpu_pause_c", 95)):
        return False, f"hot_gpu:{gpu_c}C", info
    return True, "ok", info


CONTINUOUS_ATTACKS = {"shoot", "laser", "cannon", "mortar", "reed61", "flying56", "spring", "spike"}
FAST_DEFENSE = {"wall", "spring", "ice_contact", "taunt", "mine", "squash", "garlic"}
SUPPORT = {"magnet", "wind", "umbrella", "lantern", "freeze", "charm", "gravebuster", "support", "torch", "marigold", "reflect_peas"}
BURST = {"ash", "doom", "chili", "ghost"}
PLANT_PROFILES = ("balanced", "anti_rush", "counter_support", "area", "burst")
FUNCTIONAL_PROFILES = PLANT_PROFILES + ("support_cover", "one_primary")


def plant_roles(meta):
    behavior = meta.get("behavior")
    cost = meta.get("cost") or 0
    attack = behavior in CONTINUOUS_ATTACKS
    return {
        "big": attack and cost >= 200,
        "small": attack and cost <= 175,
        "trap": behavior == "mine",
        "melee": behavior == "chomp",
        "control": behavior in {"freeze","ice_contact","charm","croton"},
        "defense": behavior in FAST_DEFENSE,
        "support": behavior in SUPPORT or meta.get("effect") == "magnet",
        "area": attack and (bool(meta.get("splash")) or behavior in {"laser","reed61","mortar","cannon"}),
        "burst": behavior in BURST,
        "magnet": behavior == "magnet",
        "magnet_secret": meta.get("effect") == "magnet",
    }


def structured_plant_pick(rng, legal, ranked, mine, enemy, roles, offsets, profile, metal_zombies):
    """Explore coherent plant lineups with bounded rank and per-opening score offsets."""
    counts = Counter(role for card in mine for role, yes in roles.get(card, {}).items() if yes)
    preference = {
        "balanced": ("small", "defense", "support"),
        "anti_rush": ("small", "defense", "burst"),
        "counter_support": ("support", "defense"),
        "area": ("area", "small"),
        "burst": ("burst", "small"),
        "support_cover": ("support", "small", "defense"),
        "one_primary": ("small", "defense", "burst", "area"),
    }[profile]
    rank_index = {card: i for i, (card, _) in enumerate(ranked)}
    metal_threat = min(2, sum(card in metal_zombies for card in enemy))
    # Prefer high-ranked legal cards while letting a novel complementary role enter
    # even if the old shortlist never represented it. No card or role is forced.
    def score(card):
        pos = rank_index.get(card, max(len(ranked), 24))
        base = -0.85 * math.log1p(pos)
        card_roles = roles.get(card, {})
        complement = sum(0.95 / (1 + counts[role]) for role in preference if card_roles.get(role))
        if card_roles.get("big"):
            complement += 0.5 if counts["big"] == 0 else -(.65 + .65 * (not counts["small"]) + .65 * (counts["big"] - 1))
            if profile in ("support_cover", "one_primary") and counts["big"]:
                complement -= 0.7 if profile == "one_primary" else 0.4
        if card_roles.get("magnet"):
            complement += 1.3 * metal_threat / (1 + counts["magnet"])
            complement += .45 * bool(counts["magnet_secret"])
        if card_roles.get("magnet_secret"):
            complement += .7 * bool(counts["magnet"]) - .55 * (not counts["magnet"] and len(mine) >= 4)
        return base + complement + offsets.get(card, 0.) + rng.gauss(0., 0.35)
    return max(legal, key=score)


def draft_r3_game(room: NativeRoom, keys: list[str], sides_map: dict[str, str],
                  models: dict[str, FastDraftModel], base_seed: int,
                  p_model_name: str, z_model_name: str, explore: float, r3_boost: float,
                  plant_profile: str | None = None, roles: dict | None = None, metal_zombies: set | None = None):
    """Try up to 12 seed offsets if Battle::__init__ rejects opening (native starter check)."""
    pm = models[p_model_name]
    zm = models[z_model_name]
    for offset in range(12):
        seed = base_seed + 1_000_000 * offset
        rng = random.Random(seed ^ 0x5EED83)
        # One randomized preference per card for the whole opening, not a
        # repeatedly redrawn independent bias at every pick.
        offset_rng = random.Random(seed ^ 0x71B49F)
        offsets = {card: max(-1.25,min(1.25,offset_rng.gauss(0., 0.65))) for card in keys} if plant_profile else {}
        st = room.ask("start", seed=seed, map="家院", weather="clear", night=False)
        offers_by_step = {}
        sampling = []
        while st["action"] is not None:
            a = st["action"]
            side = a["side"]
            foe = "zombie" if side == "plant" else "plant"
            ban = a["kind"] == "ban"
            legal = query_legal_offers(room, keys, sides_map, a)
            m = pm if side == "plant" else zm
            ranked = m.rank_offers(side, a["stage"], ban, st["decks"][side], st["decks"][foe], st["bans"], legal)
            top_cards = [c for c, _ in ranked[:8]]
            if not top_cards:
                chosen = legal[0]
                how = "fallback"
            elif plant_profile and side == "plant" and not ban:
                if rng.random() < explore:
                    chosen = rng.choice(legal)
                    how = "uniform"
                else:
                    chosen = structured_plant_pick(rng, legal, ranked, st["decks"][side], st["decks"][foe],
                                                   roles, offsets, plant_profile, metal_zombies or set())
                    how = "lineup_" + plant_profile
            elif rng.random() < explore:
                # Boost exposure of r3 balance-changed cards on a subset of explore steps
                boosted = [c for c in legal if c in R3_CHANGED_CARDS]
                if boosted and rng.random() < r3_boost:
                    chosen = rng.choice(boosted)
                    how = "r3_boost"
                else:
                    chosen = rng.choice(legal)
                    how = "uniform"
            else:
                k = len(top_cards)
                w = TOP8_WEIGHTS[:k]
                w = w / w.sum()
                idx = int(np.searchsorted(np.cumsum(w), rng.random(), side="right"))
                chosen = top_cards[min(idx, k - 1)]
                how = "top8"
            assert chosen in legal, f"illegal chosen={chosen}"
            offers_by_step[len(sampling)] = (a, legal, chosen, how)
            sampling.append({"side": side, "kind": a["kind"], "stage": a["stage"], "card": chosen, "how": how})
            st = room.ask("act", key=chosen)
        if st.get("battle_error"):
            continue
        rules = st["rules"]
        assert rules["build"] == EXPECTED_VERSION and rules["ranked"] and not rules["extra_slot"]
        assert rules["plant_slots"] == 7 and rules["zombie_slots"] == 7 and len(st["history"]) == 30
        # Attach exact legal_offers to every non-automatic step
        out_hist = []
        na_i = 0
        for step_rec in st["history"]:
            entry = dict(step_rec)
            if not entry.get("automatic"):
                _, legal, chosen, _ = offers_by_step[na_i]
                assert entry["card"] == chosen
                entry["legal_offers"] = legal
                na_i += 1
            out_hist.append(entry)
        assert na_i == len(offers_by_step)
        scene = {
            "seed": seed, "map": "家院", "weather": "clear", "night": False,
            "rules": rules, "decks": st["decks"], "bans": st["bans"], "draft_history": st["history"],
        }
        return scene, out_hist, sampling
    raise RuntimeError(f"All 12 offsets rejected for base_seed={base_seed}")


def write_r3_shard(out_dir: Path, prefix: str, records: list[dict], extra_meta: dict):
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_gz = out_dir / f".{prefix}.tmp.jsonl.gz"
    with gzip.open(tmp_gz, "wt", encoding="utf-8", compresslevel=6) as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    digest = sha256_file(tmp_gz)
    final_gz = out_dir / f"{prefix}-{len(records)}g-{digest[:8]}.jsonl.gz"
    os.replace(tmp_gz, final_gz)
    res_counts = Counter(r["game"]["regular"] for r in records)
    r3_card_games = sum(
        1 for r in records
        if (set(r["decks"]["plant"]) | set(r["decks"]["zombie"])) & R3_CHANGED_CARDS
    )
    non_auto = sum(1 for r in records for s in r["history"] if not s.get("automatic"))
    offers_n = sum(1 for r in records for s in r["history"] if (not s.get("automatic")) and isinstance(s.get("legal_offers"), list))
    null_pass = sum(1 for r in records for s in r["history"] if (not s.get("automatic")) and (None in (s.get("legal_offers") or [])))
    seeds = sorted({r["seed"] for r in records})
    meta = {
        "file": final_gz.name,
        "sha256": digest,
        "bytes": final_gz.stat().st_size,
        "games": len(records),
        "unique_seeds": len(seeds),
        "seed_min": seeds[0] if seeds else None,
        "seed_max": seeds[-1] if seeds else None,
        "source_version": "pvp83-r4",
        "split_role": "train",
        "sample_kind": "collect",
        "regular_counts": dict(res_counts),
        "r3_changed_card_games": r3_card_games,
        "has_native_offers": offers_n == non_auto and non_auto > 0,
        "non_auto_steps": non_auto,
        "offers_steps": offers_n,
        "null_pass_legal_steps": null_pass,
        **extra_meta,
    }
    meta_path = final_gz.with_name(final_gz.name + ".meta.json")
    atomic_json(meta_path, meta)
    return final_gz, meta


def do_collect(run_name: str, count: int, seed_base: int, workers: int, chunk_size: int, out_subdir: str, meta_frac: float = 0.30,
               exploration_profile: str = "legacy"):
    rel = load_json(PINNED)
    assert rel["version"] == EXPECTED_VERSION
    release_dir = Path(rel["release"])
    limits = load_json(LIMITS_PATH)
    sealed = set(load_json(SEALED_PATH).get("seeds", [])) if SEALED_PATH.exists() else set()
    cat = load_json(CATALOG_PATH)
    keys = sorted(cat["cards"].keys())
    sides_map = {k: cat["cards"][k]["side"] for k in keys}
    if exploration_profile not in ("legacy", "plant_lineup", "functional_lineup"):
        raise ValueError(f"Unknown exploration profile {exploration_profile}")
    lineup = exploration_profile != "legacy"
    profiles = FUNCTIONAL_PROFILES if exploration_profile == "functional_lineup" else PLANT_PROFILES
    roles = {k: plant_roles(meta) for k, meta in cat["cards"].items() if sides_map[k] == "plant"}
    metal_zombies = {k for k, meta in cat["cards"].items() if sides_map[k] == "zombie" and meta.get("metal")}

    # Lower own process priority to below_normal
    try:
        psutil.Process(os.getpid()).nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass

    league_files = sorted(LEAGUE_DIR.glob("*.json"))
    models = {p.name: FastDraftModel(p) for p in league_files}
    league_names = list(models.keys())
    assert "shipped-r4.json" in models

    receipt_dir = R3_ROOT / "receipts" / run_name
    receipt_dir.mkdir(parents=True, exist_ok=True)
    out_dir = R3_ROOT / "shards" / out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Pre-assign deterministic game configs (rotating shipped-r3 & League + strong_meta vs diverse_explore)
    specs = []
    for i in range(count):
        base_seed = seed_base + i
        assert base_seed not in sealed, f"Seed {base_seed} is sealed!"
        r = random.Random(base_seed ^ 0xA11CE)
        p_name = "shipped-r4.json" if r.random() < 0.55 else r.choice(league_names)
        z_name = "shipped-r4.json" if r.random() < 0.55 else r.choice(league_names)
        plant_profile = None
        if r.random() < meta_frac:
            # Strong-vs-strong pure r3 matchup (greedy/near-greedy top8) for balanced meta calibration
            stratum = "strong_meta"
            explore = 0.0 if r.random() < 0.5 else round(r.uniform(0.02, 0.08), 4)
            r3_boost = 0.0
        else:
            stratum = "diverse_explore"
            explore = round(r.uniform(0.15, 0.45), 4)
            r3_boost = 0.30 if (i % 3 == 0) else 0.10
            if lineup and r.random() < 0.78:
                plant_profile = r.choice(profiles)
                stratum = "plant_lineup_" + plant_profile
                explore = round(r.uniform(0.06, 0.20), 4)
        specs.append((i, base_seed, p_name, z_name, explore, r3_boost, stratum, plant_profile))

    t_start = time.time()
    flushed_chunks = set()
    completed = {}
    # Load any existing receipts for resume
    for i, *_ in specs:
        rp = receipt_dir / f"{i:05d}.json"
        if rp.exists():
            completed[i] = load_json(rp)

    print(f"COLLECT {run_name}: target={count} resumed={len(completed)} workers={workers} chunk={chunk_size}", flush=True)

    def try_flush_chunks():
        for c_idx in range(0, count, chunk_size):
            end_i = min(c_idx + chunk_size, count)
            if c_idx in flushed_chunks:
                continue
            if all(k in completed for k in range(c_idx, end_i)):
                prefix = f"{run_name}-c{c_idx:05d}-{end_i-1:05d}"
                existing = sorted(out_dir.glob(f"{prefix}-{end_i-c_idx}g-*.jsonl.gz"))
                if existing:
                    flushed_chunks.add(c_idx)
                    continue
                recs = [completed[k] for k in range(c_idx, end_i)]
                elapsed = max(time.time() - t_start, 1e-6)
                gz, meta = write_r3_shard(out_dir, prefix, recs, {
                    "source_run": run_name,
                    "chunk_start": c_idx,
                    "chunk_end": end_i - 1,
                    "workers": workers,
                    "release_version": EXPECTED_VERSION,
                    "release_exe_sha256": rel["exe_sha256"],
                    "elapsed_seconds": round(elapsed, 1),
                })
                flushed_chunks.add(c_idx)
                print(f"SHARD_FLUSHED {gz.name} games={meta['games']} res={meta['regular_counts']} r3_changed={meta['r3_changed_card_games']}", flush=True)
                try:
                    import sync_status as _ss
                    gph_now = done_new[0] / max(time.time() - t_start, 1e-6) * 3600.0 if done_new[0] else None
                    _ss.refresh(phase=f"collecting_{run_name}", notes=f"Flushed {gz.name}", r3_collect_rate_gph=round(gph_now, 1) if gph_now else None)
                except Exception as _se:
                    print(f"STATUS_SYNC_WARN: {_se}", flush=True)

    try_flush_chunks()
    pending = [sp for sp in specs if sp[0] not in completed]
    if not pending:
        print(f"COLLECT_DONE {run_name}: all {count} games already complete.", flush=True)
        return

    lock = threading.Lock()
    next_idx = [0]
    done_new = [0]
    errors = [0]

    def worker_loop(wid: int):
        room = NativeRoom(release_dir, LEAGUE_DIR / "shipped-r4.json")
        try:
            while True:
                ok, reason, ginfo = check_guardrails(limits)
                if not ok:
                    print(f"[w{wid}] guardrail pause ({reason}): {ginfo}", flush=True)
                    time.sleep(15)
                    continue
                with lock:
                    if next_idx[0] >= len(pending):
                        return
                    sp = pending[next_idx[0]]
                    next_idx[0] += 1
                i, base_seed, p_name, z_name, explore, r3_boost, stratum, plant_profile = sp
                try:
                    scene, out_hist, sampling = draft_r3_game(
                        room, keys, sides_map, models, base_seed, p_name, z_name, explore, r3_boost, plant_profile, roles, metal_zombies
                    )
                    assert scene["seed"] not in sealed
                    game = run_cold_battle(release_dir, scene, f"{run_name}-{i:05d}", limit_seconds=600,
                                           record_deployments=lineup)
                    rec = {
                        "seed": scene["seed"],
                        "decks": scene["decks"],
                        "bans": scene["bans"],
                        "history": out_hist,
                        "game": game,
                        "source_version": "pvp83-r4",
                        "source_run": run_name,
                        "split_role": "train",
                        "sample_kind": "collect",
                        "collect_stratum": stratum,
                        "explore": explore,
                        "policy_plant": p_name,
                        "policy_zombie": z_name,
                        "r3_boost": r3_boost,
                        "label": f"{run_name}-{i:05d}",
                    }
                    if lineup:
                        rec["plant_profile"] = plant_profile
                        rec["sampler_version"] = ("r4-functional-lineup-v4" if exploration_profile == "functional_lineup"
                                                  else "r4-lineup-metal-context-v2")
                        rec["sampling"] = sampling
                    atomic_json(receipt_dir / f"{i:05d}.json", rec)
                    with lock:
                        completed[i] = rec
                        done_new[0] += 1
                        if done_new[0] % 25 == 0 or len(completed) == count:
                            dt = time.time() - t_start
                            gph = done_new[0] / max(dt, 1e-6) * 3600.0
                            print(f"PROGRESS {run_name}: {len(completed)}/{count} (+{done_new[0]} in {dt:.0f}s, {gph:.0f} games/h, err={errors[0]}, {ginfo})", flush=True)
                        try_flush_chunks()
                except Exception as exc:
                    with lock:
                        errors[0] += 1
                    print(f"[w{wid}] ERROR i={i} seed={base_seed}: {exc}", flush=True)
        finally:
            room.close()

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(worker_loop, w) for w in range(workers)]
        for f in as_completed(futs):
            f.result()

    try_flush_chunks()
    dt = time.time() - t_start
    gph = done_new[0] / max(dt, 1e-6) * 3600.0
    print(f"COLLECT_DONE {run_name}: {len(completed)}/{count} (+{done_new[0]} in {dt:.1f}s, {gph:.1f} games/h, errors={errors[0]})", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("verify", "collect"), required=True)
    ap.add_argument("--run-name", default="pvp83r3-smoke100")
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--seed-base", type=int, default=520000000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--chunk-size", type=int, default=100)
    ap.add_argument("--out-subdir", default="r3-smoke")
    ap.add_argument("--meta-frac", type=float, default=0.30)
    ap.add_argument("--exploration-profile", choices=("legacy", "plant_lineup", "functional_lineup"), default="legacy")
    args = ap.parse_args()
    if args.mode == "verify":
        do_verify()
    else:
        do_collect(args.run_name, args.count, args.seed_base, args.workers, args.chunk_size, args.out_subdir,
                   args.meta_frac, args.exploration_profile)


if __name__ == "__main__":
    main()
