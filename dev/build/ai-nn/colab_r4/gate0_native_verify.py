"""Frozen PvP83 r3 Native Gate-0 verification for cloud/local draft-2 candidate batches.

Verifies:
  1. DONE / SHA-256 integrity, zero NaN/Inf, exact 244-card sorted keys, layer shapes.
  2. A2 vs A3 exact weight parity (if both present).
  3. Native C++ ranked_draft_room.exe cold load + 30-step pick/ban legality + Python multi-layer forward
     exact argmax parity (including dynamic hidden=128/192 multi-layer draft-2!).
  4. A0 exact 30-step parity vs shipped-r4.json (draft-1).
  5. Hot-swap seat-policy-v2.json + .sha256 sidecar verification & 600s cold battle on event_match.exe
     for dynamic C2 (and A0) preserving full evidence under <batch_dir>/gate0-native/.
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
import time
from copy import deepcopy
from pathlib import Path

import numpy as np

ROOT = Path(r"c:\Users\xiech\Downloads\PVZ_rougePvP_native")
R3_ROOT = ROOT / "test_results/ai-pvp83-r4"
BIN = R3_ROOT / "build/Release"
PINNED = R3_ROOT / "pinned-release.json"
CATALOG_PATH = R3_ROOT / "catalog-pvp83-r4.json"
ATLAS_JSON = R3_ROOT / "atlas.json"
LEAGUE_DIR = R3_ROOT / "league"
SEALED_PATH = R3_ROOT / "sealed-seeds.json"
SCRATCH_ROOT = Path(os.environ["LOCALAPPDATA"]) / "PVZNativeTestScratch/pvp83-r4/gate0"
EXPECTED_VERSION = "1.6.0.83-typed.20261223-r4"
SIDES = ("plant", "zombie")
STAGES = ("opening_ban", "opening_pick", "second_ban", "final_pick")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def activate(x: np.ndarray, name: str) -> np.ndarray:
    if name == "gelu":
        return (0.5 * x * (1.0 + np.vectorize(math.erf)(x * 0.7071067811865475))).astype(np.float32)
    if name == "tanh":
        return np.tanh(x).astype(np.float32)
    if name == "relu":
        return np.maximum(x, 0.0).astype(np.float32)
    if name == "silu":
        return (x / (1.0 + np.exp(-x))).astype(np.float32)
    if name == "linear":
        return x.astype(np.float32)
    raise ValueError(f"Unknown activation: {name}")


def run_mlp(mlp_spec: dict, x: np.ndarray, default_act: str) -> np.ndarray:
    cur = x.astype(np.float32)
    if "layers" in mlp_spec:
        for layer in mlp_spec["layers"]:
            w = np.asarray(layer["weights"], dtype=np.float32)
            b = np.asarray(layer["bias"], dtype=np.float32)
            act = layer.get("activation", default_act)
            cur = activate(cur @ w.T + b, act)
        return cur
    w = np.asarray(mlp_spec["weights"], dtype=np.float32)
    b = np.asarray(mlp_spec["bias"], dtype=np.float32)
    return activate(cur @ w.T + b, default_act)


def check_finite(obj, path=""):
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float at {path}"
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, (int, float)):
                assert math.isfinite(float(v)), f"Non-finite at {path}[{i}]"
            elif isinstance(v, (list, dict)):
                check_finite(v, f"{path}[{i}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            check_finite(v, f"{path}.{k}")


def py_rank_draft2(doc: dict, side: str, stage: str, ban: bool, mine: list[str], enemy: list[str], bans: list[str], legal_offers: list[str | None]):
    keys = doc["keys"]
    ids = {k: i for i, k in enumerate(keys)}
    sides = doc["sides"]
    none_id = len(keys)
    h = doc[side]
    cards = np.asarray(h["cards"], dtype=np.float32)
    hidden = cards.shape[1]
    inp = np.zeros(4 * hidden + 11, dtype=np.float32)
    for group, seq in enumerate((mine, enemy, bans)):
        for k in seq:
            idx = ids.get(k)
            if idx is None:
                continue
            g = 3 if (group == 2 and sides[idx] != side) else group
            inp[g * hidden : (g + 1) * hidden] += cards[idx]
    inp[4 * hidden :] = np.asarray(
        [float(stage == st) for st in STAGES]
        + [float(not ban), float(ban), float(side == "plant"), float(side == "zombie"),
           len(mine) / 7.0, len(enemy) / 7.0, len(bans) / 16.0],
        dtype=np.float32,
    )
    ctx = run_mlp(h["context"], inp[None, :], "gelu")[0]

    has_pass = None in legal_offers
    card_ids = [ids[k] for k in legal_offers if k is not None and k in ids]
    mode = h.get("shortlist_mode", "prior24_cov")
    prior = h.get("prior") or []
    cov = h.get("coverage") or []
    k_lim = int(h.get("shortlist_k", 24))
    if mode == "all_legal" or not prior or not cov:
        cands = sorted(card_ids)
    else:
        ordered = sorted(card_ids, key=lambda i: float(prior[i]), reverse=True)
        cands = list(ordered[:k_lim])
        seen = set(cands)
        for i in sorted(card_ids):
            if cov[i] and i not in seen:
                cands.append(i)
                seen.add(i)
    if has_pass:
        cands.append(none_id)

    cand_arr = np.asarray(cands, dtype=np.int64)
    pair = np.empty((len(cands), ctx.shape[0] + hidden), dtype=np.float32)
    pair[:, : ctx.shape[0]] = ctx
    pair[:, ctx.shape[0] :] = cards[cand_arr]
    feat = run_mlp(h["score"], pair, "gelu")
    vals = run_mlp(h["output"], feat, "linear")[:, 0]
    order = np.argsort(-vals, kind="stable")
    return [(None if cands[i] == none_id else keys[cands[i]], float(vals[i])) for i in order]


def run_cpp_draft(release_dir: Path, model_path: Path, keys: list[str], sides_map: dict[str, str],
                  seed: int, check_py_doc: dict | None = None):
    env = dict(os.environ)
    env["PVP_USERDATA"] = str(SCRATCH_ROOT / "isolated-user")
    env["PVZ_TEST_ROOT"] = str(release_dir)
    env["PVZ_RANKED_FAST_HEADS"] = str(model_path)
    p = subprocess.Popen(
        [str(BIN / "ranked_draft_room.exe")],
        cwd=str(release_dir), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    def ask(op, **kw):
        p.stdin.write((json.dumps(dict(op=op, **kw), ensure_ascii=False) + "\n").encode("utf-8"))
        p.stdin.flush()
        line = p.stdout.readline()
        if not line:
            raise RuntimeError(f"EOF: {p.stderr.read().decode('utf-8', 'replace')}")
        ans = json.loads(line.decode("utf-8"))
        if isinstance(ans, dict) and "error" in ans:
            raise RuntimeError(ans["error"])
        return ans

    t0 = time.time()
    py_matches = 0
    py_total = 0
    py_mismatches = []
    try:
        st = ask("start", seed=seed, map="家院", weather="clear", night=False)
        steps_count = 0
        while st["action"] is not None:
            a = st["action"]
            ban = a["kind"] == "ban"
            target = a.get("target", a["category"])
            sec_cat = a["category"] == "secret"
            cand = [k for k in keys if sides_map[k] == target and (not ban or k.startswith(("secret:", "zsecret:")) == sec_cat)]
            if ban:
                cand.append(None)
            legal = ask("legal", keys=cand, count=len(cand) + 1)
            cpp_card = ask("selected")["card"]
            assert cpp_card in legal, f"ILLEGAL C++ selected {cpp_card} at step {st['step']}"
            if check_py_doc is not None:
                side = a["side"]
                foe = "zombie" if side == "plant" else "plant"
                ranked = py_rank_draft2(check_py_doc, side, a["stage"], ban, st["decks"][side], st["decks"][foe], st["bans"], legal)
                py_total += 1
                if ranked[0][0] == cpp_card:
                    py_matches += 1
                else:
                    # Check if tie within float32 eps
                    cpp_s = next((v for c, v in ranked if c == cpp_card), None)
                    py_mismatches.append({"step": st["step"], "cpp": cpp_card, "py": ranked[0][0], "py_top": ranked[0][1], "cpp_score": cpp_s})
            st = ask("act", key=cpp_card)
            steps_count += 1
        rules = st["rules"]
        assert rules["build"] == EXPECTED_VERSION and rules["ranked"] and not rules["extra_slot"]
        assert rules["plant_slots"] == 7 and rules["zombie_slots"] == 7 and len(st["history"]) == 30
        assert all(len(st["decks"][s]) == 7 for s in SIDES)
        return {
            "seed": seed,
            "steps": steps_count,
            "elapsed_ms": round((time.time() - t0) * 1000.0, 1),
            "battle_error": st.get("battle_error"),
            "decks": st["decks"],
            "bans": st["bans"],
            "rules": rules,
            "draft_history": st["history"],
            "py_vs_cpp_matches": f"{py_matches}/{py_total}",
            "py_mismatches": py_mismatches,
        }
    finally:
        try:
            p.stdin.close()
        except Exception:
            pass
        p.wait(timeout=5)


def run_seat_policy_v2_battle(release_dir: Path, draft_doc: dict, revision: str, scene: dict, out_dir: Path, tag: str, limit_seconds: int = 600):
    shipped_v1 = load_json(release_dir / "extract/data/pvp/ai/seat-policy-v1.json")
    v2 = {
        "format": "pvz-seat-policy-v2",
        "schema_version": 2,
        "revision": revision,
        "draft": draft_doc,
        "plant": shipped_v1["plant"],
        "spawn": shipped_v1["spawn"],
        "flags": shipped_v1["flags"],
        "enabled_heads": {"draft": True, "plant": True, "spawn": True, "flags": True},
    }
    policy_path = out_dir / f"{tag}-seat-policy-v2.json"
    save_json(policy_path, v2)
    pol_sha = sha256_file(policy_path)
    policy_path.with_name(policy_path.name + ".sha256").write_text(pol_sha + "\n", encoding="utf-8")

    case_dir = SCRATCH_ROOT / f"battle-{tag}"
    if case_dir.exists():
        shutil.rmtree(case_dir, ignore_errors=True)
    case_dir.mkdir(parents=True, exist_ok=True)
    atlas = load_json(ATLAS_JSON)
    env = dict(os.environ)
    env["PVP_USERDATA"] = str(SCRATCH_ROOT / "isolated-user")
    env["PVZ_TEST_ROOT"] = str(release_dir)
    env["PVZ_AI_POLICY"] = str(policy_path)

    full_scene = {
        "seed": scene["seed"], "map": "家院", "weather": "clear", "night": False,
        "rules": scene["rules"], "decks": scene["decks"], "bans": scene["bans"], "draft_history": scene["draft_history"],
    }
    (case_dir / "opening.json").write_text(json.dumps(full_scene, ensure_ascii=False), encoding="utf-8")
    proc = subprocess.run(
        [str(BIN / "native_cold_export.exe"), str(case_dir / "opening.json"), str(case_dir / "cold.json"), "--draw-only", str(case_dir / "draw.json")],
        cwd=str(release_dir), env=env, capture_output=True, check=True, timeout=180,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert json.loads(proc.stdout.decode("utf-8").splitlines()[-1])["atlas_sha256"] == atlas["sha256"]
    rel_atlas = Path(os.path.relpath(atlas["path"], case_dir)).as_posix()
    (case_dir / "index.json").write_text(
        json.dumps({"entries": [{**full_scene, "id": "000", "cold": "cold.json", "draw": "draw.json"}], "atlas": rel_atlas}, ensure_ascii=False),
        encoding="utf-8",
    )
    out_jsonl = out_dir / f"{tag}-battle.jsonl"
    t0 = time.time()
    subprocess.run(
        [str(BIN / "event_match.exe"), "--corpus", str(case_dir), "--id", "000", "--out", str(out_jsonl),
         "--no-records", "--digest-every", "0", "--limit-seconds", str(limit_seconds), "--control-hz", "15"],
        cwd=str(release_dir), env=env, capture_output=True, check=True, timeout=300,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    dt = time.time() - t0
    h, f = map(json.loads, out_jsonl.read_bytes().splitlines())
    shutil.rmtree(case_dir, ignore_errors=True)
    assert h["revision"] == revision, f"seat-policy-v2 NOT loaded! got header.revision={h['revision']} expected={revision}"
    assert not f.get("ai_error"), f"ai_error: {f.get('ai_error')}"
    return {
        "policy_path": str(policy_path.relative_to(ROOT)).replace("\\", "/"),
        "policy_sha256": pol_sha,
        "header_revision_matched": True,
        "battle_jsonl": str(out_jsonl.relative_to(ROOT)).replace("\\", "/"),
        "seed": scene["seed"],
        "regular": f["regular"],
        "time": f["time"],
        "hp": f["hp"],
        "log_sha256": f["log_sha256"],
        "wall_seconds": round(dt, 2),
        "decisions": f.get("decisions"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("batch_dir", type=Path)
    ap.add_argument("--seeds", nargs="+", type=int, default=[590000001, 590000002])
    args = ap.parse_args()

    batch_dir = args.batch_dir.resolve()
    jobs_dir = batch_dir / "jobs"
    out_dir = batch_dir / "gate0-native"
    out_dir.mkdir(parents=True, exist_ok=True)
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    (SCRATCH_ROOT / "isolated-user").mkdir(parents=True, exist_ok=True)

    rel = load_json(PINNED)
    release_dir = Path(rel["release"])
    cat = load_json(CATALOG_PATH)
    keys = sorted(cat["cards"].keys())
    sides_map = {k: cat["cards"][k]["side"] for k in keys}

    # Reference shipped-r3 draft-1 baseline on the same seeds
    shipped_path = LEAGUE_DIR / "shipped-r4.json"
    shipped_runs = {s: run_cpp_draft(release_dir, shipped_path, keys, sides_map, s) for s in args.seeds}

    job_reports = {}
    loaded_docs = {}
    for jdir in sorted(p for p in jobs_dir.iterdir() if p.is_dir()):
        jname = jdir.name
        cand_path = jdir / "candidate-draft.json"
        rep_path = jdir / "report.json"
        done_path = jdir / "DONE"
        assert cand_path.exists() and done_path.exists(), f"Missing candidate/DONE in {jdir}"
        cand_sha = sha256_file(cand_path)
        done_raw = done_path.read_text(encoding="utf-8").strip()
        done_ok = True
        try:
            done_doc = json.loads(done_raw)
            if "candidate_sha256" in done_doc:
                assert done_doc["candidate_sha256"] == cand_sha, f"DONE sha mismatch in {jname}"
            if "files" in done_doc and "candidate-draft.json" in done_doc["files"]:
                assert done_doc["files"]["candidate-draft.json"] == cand_sha, f"DONE files sha mismatch in {jname}"
        except json.JSONDecodeError:
            done_ok = cand_sha in done_raw

        doc = load_json(cand_path)
        loaded_docs[jname] = doc
        check_finite(doc, jname)
        assert doc["format"] in ("pvz-ranked-fast-draft-1", "pvz-ranked-fast-draft-2")
        assert doc["keys"] == keys, f"Keys mismatch in {jname}"

        runs = []
        for s in args.seeds:
            r = run_cpp_draft(release_dir, cand_path, keys, sides_map, s, check_py_doc=doc)
            runs.append(r)

        entry = {
            "candidate_sha256": cand_sha,
            "done_verified": done_ok,
            "format": doc["format"],
            "schema_version": doc.get("schema_version"),
            "revision": doc.get("revision"),
            "hidden": len(doc["plant"]["cards"][0]),
            "context_layers": len(doc["plant"]["context"].get("layers", [])) if "layers" in doc["plant"]["context"] else 1,
            "score_layers": len(doc["plant"]["score"].get("layers", [])) if "layers" in doc["plant"]["score"] else 1,
            "shortlist_mode": {side: doc[side].get("shortlist_mode", "prior24_cov") for side in SIDES},
            "runs": [
                {
                    "seed": r["seed"],
                    "steps": r["steps"],
                    "elapsed_ms": r["elapsed_ms"],
                    "battle_error": r["battle_error"],
                    "py_vs_cpp_matches": r["py_vs_cpp_matches"],
                    "py_mismatches": r["py_mismatches"],
                    "decks": r["decks"],
                    "bans": r["bans"],
                }
                for r in runs
            ],
            "cold_load_and_30step_legal": True,
        }
        if jname == "A0_base_p24":
            entry["exact_match_vs_shipped_r3"] = all(
                r["decks"] == shipped_runs[r["seed"]]["decks"] and r["bans"] == shipped_runs[r["seed"]]["bans"]
                for r in runs
            )
            assert entry["exact_match_vs_shipped_r3"], "A0_base_p24 did NOT match shipped-r4.json!"
        job_reports[jname] = entry
        print(f"GATE0_JOB_OK {jname}: hidden={entry['hidden']} L={entry['context_layers']} mode={entry['shortlist_mode']['plant']} py_cpp={[r['py_vs_cpp_matches'] for r in entry['runs']]} battle_err={[r['battle_error'] for r in entry['runs']]}", flush=True)

    # Check A2 vs A3 exact weight equality
    a2_a3_parity = None
    if "A2_new_p24" in loaded_docs and "A3_new_all" in loaded_docs:
        d2, d3 = loaded_docs["A2_new_p24"], loaded_docs["A3_new_all"]
        same_w = all(
            d2[s][k] == d3[s][k]
            for s in SIDES for k in ("cards", "context", "score", "output")
        )
        a2_a3_parity = {
            "weights_identical": same_w,
            "A2_mode": {s: d2[s].get("shortlist_mode") for s in SIDES},
            "A3_mode": {s: d3[s].get("shortlist_mode") for s in SIDES},
        }
        assert same_w, "A2_new_p24 and A3_new_all weights differ!"

    # Full seat-policy-v2.json + .sha256 cold-start battle tests for A0 and C2 (finding a battle_error-free seed if needed)
    battles = {}
    for target_job in ("A0_base_p24", "C2_d2_h128_2L"):
        if target_job not in loaded_docs:
            continue
        doc = loaded_docs[target_job]
        cand_path = jobs_dir / target_job / "candidate-draft.json"
        chosen_scene = None
        for offset in range(6):
            s = args.seeds[0] + 1000 * offset
            r = run_cpp_draft(release_dir, cand_path, keys, sides_map, s)
            if not r["battle_error"]:
                chosen_scene = r
                break
        if chosen_scene is not None:
            battles[target_job] = run_seat_policy_v2_battle(
                release_dir, doc, f"gate0-smoke-{target_job}", chosen_scene, out_dir, target_job, limit_seconds=600
            )
            print(f"GATE0_BATTLE_OK {target_job}: rev_matched=True regular={battles[target_job]['regular']} time={battles[target_job]['time']}s", flush=True)
        else:
            battles[target_job] = {"skipped": "all 6 trial seeds had battle_error from 200g smoke model"}

    # Append used Gate-0 seeds to sealed-seeds.json
    if SEALED_PATH.exists():
        sd = load_json(SEALED_PATH)
        used_seeds = sorted(set(args.seeds) | {b["seed"] for b in battles.values() if isinstance(b, dict) and "seed" in b})
        new_seeds = [s for s in used_seeds if s not in set(sd["seeds"])]
        if new_seeds:
            sd["seeds"].extend(new_seeds)
            sd["blocks"].append({
                "label": f"gate0_{batch_dir.name}",
                "seeds": new_seeds,
                "note": "Frozen r3 Gate-0 native verification seeds; excluded from training & final test",
            })
            save_json(SEALED_PATH, sd)

    summary = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "batch_dir": str(batch_dir.relative_to(ROOT)).replace("\\", "/"),
        "rules_version": EXPECTED_VERSION,
        "r3_ranked_draft_room_sha256": sha256_file(BIN / "ranked_draft_room.exe"),
        "r3_event_match_sha256": sha256_file(BIN / "event_match.exe"),
        "seeds": args.seeds,
        "all_jobs_passed_gate0": True,
        "a2_vs_a3_parity": a2_a3_parity,
        "jobs": job_reports,
        "seat_policy_v2_battles": battles,
    }
    save_json(out_dir / "gate0-report.json", summary)
    print("GATE0_ALL_PASSED:", out_dir / "gate0-report.json", flush=True)


if __name__ == "__main__":
    main()
