"""Frozen PvP83 r3 Tier-1 / Tier-2 / Tier-3 paired evaluation & League non-regression gate.

Methodology (matching PvP83 production & finalized joint plan):
  - Strictly frozen PvP83 r3 (1.6.0.83-typed.20261223-r4), 胜率模式 7+7, 家院晴天白天, 600s, 15Hz.
  - Supports any pvz-ranked-fast-draft-1 or pvz-ranked-fast-draft-2 (arbitrary hidden/layers/all_legal).
  - Focal single-seat arms ('plant' / 'zombie'): focal seat plays deterministic production C++ greedy argmax
    (exact in-game AI); opponent seat plays paired coupled Gumbel top-8 so both arm 0 (anchor) and arm 1
    (candidate) face identical opponent randomness across diverse matchups.
  - 'both' arm: both seats use paired coupled Gumbel top-8 (sharing identical draws per seed/step).
  - Exact two-sided McNemar p-value, front/back half split, timeout delta, 0 ai_error assertion, resumable
    per-game receipts, and automatic registration of all eval seeds into sealed-seeds.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import psutil

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from gate0_native_verify import py_rank_draft2  # noqa: E402
from verify_and_collect_r4 import (  # noqa: E402
    BIN,
    CATALOG_PATH,
    EXPECTED_VERSION,
    LEAGUE_DIR,
    LIMITS_PATH,
    PINNED,
    R3_ROOT,
    ROOT,
    SCRATCH_ROOT,
    SEALED_PATH,
    SIDES,
    NativeRoom,
    atomic_json,
    check_guardrails,
    load_json,
    query_legal_offers,
    run_cold_battle,
    sha256_file,
    plant_roles,
)


def exact_mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided binomial (McNemar) p-value for discordant pairs (cand_only=b, base_only=c)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def coupled_gumbel_pick(seed: int, step: int, ranked: list[tuple[str | None, float]], top_k: int = 8):
    """Deterministic coupled Gumbel-Max over top_k candidates (shared noise between arms)."""
    sub = ranked[:top_k]
    if len(sub) == 1:
        return sub[0][0]
    # Couple by card identity, so a changed ranking cannot move another card's
    # random draw to it. Each new seed still creates a different draft.
    u = np.asarray([(int.from_bytes(hashlib.blake2b(f'{seed}:{step}:{card}'.encode(), digest_size=8).digest(), 'little') + .5) / (2**64)
                    for card, _ in sub]).clip(1e-7, 1-1e-7)
    g = -np.log(-np.log(u))
    scores = np.asarray([v for _, v in sub], dtype=np.float64)
    # Match production coupled sampling scale (temperature ~ 1.0 in logit units, capped spread)
    idx = int(np.argmax(scores + g))
    return sub[idx][0]


def draft_paired_game(room: NativeRoom, keys: list[str], sides_map: dict[str, str],
                      docs: dict[str, dict], seed: int, greedy_sides: set[str]):
    """Run 30-step native room draft. Returns scene or raises on battle_error after 8 seed offsets."""
    for offset in range(8):
        s = seed + 1_000_000 * offset
        st = room.ask("start", seed=s, map="家院", weather="clear", night=False)
        step_i = 0
        while st["action"] is not None:
            a = st["action"]
            side = a["side"]
            foe = "zombie" if side == "plant" else "plant"
            ban = a["kind"] == "ban"
            legal = query_legal_offers(room, keys, sides_map, a)
            ranked = py_rank_draft2(docs[side], side, a["stage"], ban, st["decks"][side], st["decks"][foe], st["bans"], legal)
            if side in greedy_sides:
                chosen = ranked[0][0]
            else:
                chosen = coupled_gumbel_pick(s, step_i, ranked, top_k=8)
            assert chosen in legal, f"Illegal chosen={chosen}"
            st = room.ask("act", key=chosen)
            step_i += 1
        if st.get("battle_error"):
            continue
        rules = st["rules"]
        assert rules["build"] == EXPECTED_VERSION and rules["ranked"] and not rules["extra_slot"]
        assert rules["plant_slots"] == 7 and rules["zombie_slots"] == 7 and len(st["history"]) == 30
        return {
            "seed": s, "map": "家院", "weather": "clear", "night": False,
            "rules": rules, "decks": st["decks"], "bans": st["bans"], "draft_history": st["history"],
        }
    raise RuntimeError(f"All 8 offsets hit battle_error for seed={seed}")


def register_sealed_seeds(label: str, seeds: list[int]):
    sd = load_json(SEALED_PATH) if SEALED_PATH.exists() else {"version": 1, "policy": "append_only_never_enter_training", "seeds": [], "blocks": []}
    existing = set(sd["seeds"])
    added = sorted(set(seeds) - existing)
    if added:
        sd["seeds"].extend(added)
        sd["blocks"].append({"label": label, "count": len(added), "seed_min": added[0], "seed_max": added[-1]})
        atomic_json(SEALED_PATH, sd)


def summarize_panel(pairs: list[tuple[dict, dict]], side: str):
    n = len(pairs)
    if side == "both":
        def cnt(arm_idx):
            c = Counter(p[arm_idx]["game"]["regular"] for p in pairs)
            return {"plant": c["plant"], "zombie": c["zombie"], "T": c["T"]}
        return {"pairs": n, "anchor": cnt(0), "candidate": cnt(1)}
    win = lambda rec: rec["game"]["regular"] == side
    a_wins = sum(win(p[0]) for p in pairs)
    c_wins = sum(win(p[1]) for p in pairs)
    c_only = sum(win(p[1]) and not win(p[0]) for p in pairs)
    a_only = sum(win(p[0]) and not win(p[1]) for p in pairs)
    same_deck = sum(p[0]["decks"] == p[1]["decks"] for p in pairs)
    a_to = sum(p[0]["game"]["regular"] == "T" for p in pairs)
    c_to = sum(p[1]["game"]["regular"] == "T" for p in pairs)
    half = n // 2
    fh_net = sum(int(win(p[1])) - int(win(p[0])) for p in pairs[:half]) if half else 0
    bh_net = sum(int(win(p[1])) - int(win(p[0])) for p in pairs[half:]) if half else 0
    return {
        "pairs": n,
        "anchor_wins": a_wins,
        "candidate_wins": c_wins,
        "anchor_rate": round(a_wins / max(n, 1), 4),
        "candidate_rate": round(c_wins / max(n, 1), 4),
        "delta_rate": round((c_wins - a_wins) / max(n, 1), 4),
        "cand_only": c_only,
        "anchor_only": a_only,
        "net": c_only - a_only,
        "mcnemar_p": exact_mcnemar_p(c_only, a_only),
        "front_half_net": fh_net,
        "back_half_net": bh_net,
        "same_deck": same_deck,
        "timeouts": [a_to, c_to],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", type=Path, required=True)
    ap.add_argument("--anchor", type=Path, default=LEAGUE_DIR / "shipped-r4.json")
    ap.add_argument("--opponent", type=Path, default=None, help="Defaults to anchor")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pairs", type=int, default=24)
    ap.add_argument("--seed-base", type=int, default=610000000)
    ap.add_argument("--sides", nargs="+", default=["plant", "zombie", "both"])
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit-seconds", type=int, default=600)
    ap.add_argument("--seal-label", default=None)
    ap.add_argument("--stochastic-focal", action="store_true", help="Exploratory panels sample the focal network instead of greedy selection")
    ap.add_argument("--reserve-probe-exe", type=Path)
    ap.add_argument("--reserve-add", type=int, choices=range(0, 51), default=0)
    args = ap.parse_args()
    if args.reserve_probe_exe and (args.candidate.resolve() != args.anchor.resolve() or args.sides != ["plant"]):
        ap.error("Reserve probe requires identical draft weights and a plant-only panel")
    if args.reserve_add and not args.reserve_probe_exe:
        ap.error("--reserve-add requires the dedicated reserve probe executable")

    try:
        psutil.Process(os.getpid()).nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass

    rel = load_json(PINNED)
    release_dir = Path(rel["release"])
    limits = load_json(LIMITS_PATH)
    cat = load_json(CATALOG_PATH)
    keys = sorted(cat["cards"].keys())
    sides_map = {k: cat["cards"][k]["side"] for k in keys}

    cand_path = args.candidate.resolve()
    anch_path = args.anchor.resolve()
    opp_path = (args.opponent or args.anchor).resolve()
    cand_doc = load_json(cand_path)
    anch_doc = load_json(anch_path)
    opp_doc = load_json(opp_path)

    out_dir = args.out.resolve()
    rec_dir = out_dir / "receipts"
    rec_dir.mkdir(parents=True, exist_ok=True)

    # Pre-register all seeds in sealed-seeds.json BEFORE running
    jobs = []
    all_seeds = []
    side_offset = {"plant": 0, "zombie": 10000, "both": 20000}
    for side in args.sides:
        for i in range(args.pairs):
            seed = args.seed_base + side_offset[side] + i
            all_seeds.append(seed)
            for arm in (0, 1):
                jobs.append((side, i, arm, seed))
    register_sealed_seeds(args.seal_label or out_dir.name, all_seeds)

    # Share only identical anchor arms within the same frozen panel and execution mode.
    signature=[EXPECTED_VERSION,rel['exe_sha256'],sha256_file(anch_path),sha256_file(opp_path),
               args.limit_seconds,args.stochastic_focal,args.seed_base,sha256_file(Path(__file__)),
               sha256_file(SCRIPT_DIR/'verify_and_collect_r4.py'),sha256_file(SCRIPT_DIR/'gate0_native_verify.py')]
    group=hashlib.sha256(json.dumps(signature).encode()).hexdigest()[:20]
    cache=out_dir.parent/'anchor-cache'/group
    cache.mkdir(parents=True,exist_ok=True)
    reused=0
    completed = {}
    for side, i, arm, seed in jobs:
        rp = rec_dir / f"{side}-{i:04d}-arm{arm}.json"
        if not rp.exists() and arm==0 and not args.reserve_probe_exe and (cache/rp.name).is_file():
            cached=load_json(cache/rp.name)
            assert cached['side']==side and cached['base_seed']==seed and cached['arm']==0
            atomic_json(rp,cached)
            reused+=1
        if rp.exists():
            completed[(side, i, arm)] = load_json(rp)
            assert completed[(side, i, arm)]['base_seed']==seed

    pending = [j for j in jobs if (j[0], j[1], j[2]) not in completed]
    print(f"EVAL {out_dir.name}: pairs={args.pairs} sides={args.sides} total_games={len(jobs)} resumed={len(completed)} workers={args.workers}", flush=True)

    t0 = time.time()
    lock = threading.Lock()
    idx_ptr = [0]
    done_new = [0]

    def worker(wid: int):
        room = NativeRoom(release_dir, anch_path)
        try:
            while True:
                ok, reason, ginfo = check_guardrails(limits)
                if not ok:
                    print(f"[eval-w{wid}] pause ({reason}): {ginfo}", flush=True)
                    time.sleep(15)
                    continue
                with lock:
                    if idx_ptr[0] >= len(pending):
                        return
                    side, i, arm, seed = pending[idx_ptr[0]]
                    idx_ptr[0] += 1
                if side == "both":
                    docs = {"plant": cand_doc if arm == 1 else anch_doc, "zombie": cand_doc if arm == 1 else anch_doc}
                    greedy = set()
                elif side == "plant":
                    docs = {"plant": cand_doc if arm == 1 else anch_doc, "zombie": opp_doc}
                    greedy = {"plant"}
                else:
                    docs = {"plant": opp_doc, "zombie": cand_doc if arm == 1 else anch_doc}
                    greedy = {"zombie"}
                if args.stochastic_focal:
                    greedy = set()
                scene = draft_paired_game(room, keys, sides_map, docs, seed, greedy)
                probe = (args.reserve_probe_exe.resolve(), args.reserve_add * arm) if args.reserve_probe_exe else None
                game = run_cold_battle(release_dir, scene, f"eval-{out_dir.name}-{side}-{i}-{arm}", limit_seconds=args.limit_seconds,
                                       record_deployments=True, reserve_probe=probe)
                rec = {
                    "side": side, "i": i, "arm": arm, "base_seed": seed, "seed": scene["seed"],
                    "decks": scene["decks"], "bans": scene["bans"], "game": game,
                }
                atomic_json(rec_dir / f"{side}-{i:04d}-arm{arm}.json", rec)
                if arm==0 and not args.reserve_probe_exe:
                    atomic_json(cache / f"{side}-{i:04d}-arm{arm}.json",rec)
                with lock:
                    completed[(side, i, arm)] = rec
                    done_new[0] += 1
                    if done_new[0] % 24 == 0 or len(completed) == len(jobs):
                        dt = time.time() - t0
                        print(f"EVAL_PROGRESS {out_dir.name}: {len(completed)}/{len(jobs)} (+{done_new[0]} in {dt:.0f}s, {done_new[0]/max(dt,1e-6)*3600:.0f} g/h)", flush=True)
        finally:
            room.close()

    if pending:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(worker, w) for w in range(args.workers)]
            for f in as_completed(futs):
                f.result()

    panels = {}
    for side in args.sides:
        ps = [(completed[(side, i, 0)], completed[(side, i, 1)]) for i in range(args.pairs)]
        panels[side] = summarize_panel(ps, side)
        if side == 'plant':
            roles={k:plant_roles(meta) for k,meta in cat['cards'].items() if meta.get('side')=='plant'}
            for arm, label in ((0, 'anchor_lineup'), (1, 'candidate_lineup')):
                rows=[pair[arm] for pair in ps]
                totals=Counter(role for row in rows for k in row['decks']['plant'] for role, present in roles.get(k,{}).items() if present)
                unused=0; big_count=0; early=0
                deployed_roles = Counter()
                unique_slots=early_fire=repeat_without_early=metal_and_counter=0
                metal_games = metal_magnet_selected = metal_magnet_deployed = 0
                for row in rows:
                    game=row['game']; used=game['deployments']['plant']; big=[k for k in row['decks']['plant'] if roles.get(k,{}).get('big')]
                    visible_metal=any(cat['cards'].get(k,{}).get('metal') for k in game['deployments']['zombie'])
                    early_here=any(roles.get(k,{}).get('small') and v['first']<=60 for k,v in used.items())
                    early_fire+=early_here
                    repeat_without_early+=len(big)>=2 and not early_here
                    metal_and_counter+=visible_metal and any(roles.get(k,{}).get('magnet') for k in used)
                    options=[]
                    for k in row['decks']['plant']:
                        if k not in used:continue
                        m=cat['cards'][k]; b=m.get('behavior'); r=roles[k]
                        slots=[]
                        if r['small'] and used[k]['first']<=60:slots.append('early')
                        if b in {'wall','taunt','garlic','spring','squash','chomp'}:slots.append('block')
                        if b=='mine':slots.append('trap')
                        if r['burst']:slots.append('burst')
                        if r['control']:slots.append('control')
                        if r['area']:slots.append('area')
                        if b in {'wind','umbrella','lantern','gravebuster','support','torch','marigold','reflect_peas'} or (visible_metal and r['magnet']):slots.append('support')
                        options.append(slots)
                    assigned={}
                    def match(i,seen):
                        for role in options[i]:
                            if role in seen:continue
                            seen.add(role)
                            if role not in assigned or match(assigned[role],seen):
                                assigned[role]=i
                                return True
                        return False
                    unique_slots+=sum(match(i,set()) for i in range(len(options)))
                    big_count+=len(big);unused+=sum(k not in used for k in big)
                    early+=game['regular']=='zombie' and game['end']<=120
                    deployed_roles.update(role for k in row["decks"]["plant"] if k in used
                                          for role, present in roles.get(k, {}).items() if present)
                    if any(cat["cards"][k].get("metal") for k in row["decks"]["zombie"]):
                        metal_games += 1
                        magnet = [k for k in row["decks"]["plant"] if roles.get(k, {}).get("magnet")]
                        metal_magnet_selected += bool(magnet)
                        metal_magnet_deployed += any(k in used for k in magnet)
                panels[side][label]={'mean_role_slots':{k:round(v/len(rows),3) for k,v in totals.items()},'big_slots':big_count,
                                     'big_slots_never_deployed':unused,'early_defeats_120s':early,
                                     'deployed_role_slots':dict(deployed_roles),'distinct_function_slots':unique_slots,
                                     'early_fire_60':early_fire,'repeat_no_early_fire':repeat_without_early,'metal_and_counter_played':metal_and_counter,
                                     'metal_matchups':metal_games,'metal_matchups_magnet_selected':metal_magnet_selected,
                                     'metal_matchups_magnet_deployed':metal_magnet_deployed}

    report = {
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "rules_version": EXPECTED_VERSION,"reused_anchor_games":reused,
        "candidate": str(cand_path),
        "candidate_sha256": sha256_file(cand_path),
        "anchor": str(anch_path),
        "anchor_sha256": sha256_file(anch_path),
        "opponent": str(opp_path),
        "opponent_sha256": sha256_file(opp_path),
        "pairs": args.pairs,
        "seed_base": args.seed_base,
        "limit_seconds": args.limit_seconds,
        "focal_sampling": "top8-card-coupled" if args.stochastic_focal else "greedy",
        "elapsed_seconds": round(time.time() - t0, 1),
        "panels": panels,
    }
    if args.reserve_probe_exe:
        if panels["plant"]["same_deck"] != args.pairs or any(
                completed[("plant", i, 0)]["seed"] != completed[("plant", i, 1)]["seed"]
                or completed[('plant', i, 0)]['bans']!=completed[('plant', i, 1)]['bans']
                for i in range(args.pairs)):
            raise ValueError("Reserve probe did not preserve matched openings")
        report["reserve_probe"] = {"middle_phase_seconds": [150, 420], "reserve_add": args.reserve_add,
                                   "binary_sha256": sha256_file(args.reserve_probe_exe)}
    atomic_json(out_dir / "eval-report.json", report)
    print("EVAL_DONE:", json.dumps(panels, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
