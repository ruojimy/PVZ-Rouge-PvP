"""Portable r3 offline draft teacher, cross-fitted distillation and batch runner."""

from __future__ import annotations

import argparse
import contextlib
from copy import deepcopy
import hashlib
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from dataclasses import fields
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from corpus import SIDES, load, pack_decisions, read_json, sha256, Decisions, write_json
from networks import DraftHead, ValueNet, convert_anchor, export_forward

STOP_AT = float("inf")
PERSIST_DIR = None
STOP_REASON = ""
REQUIRE_TEACHERS = False


class TimeBudgetReached(Exception):
    pass


def check_deadline():
    if STOP_REASON:
        raise TimeBudgetReached(STOP_REASON)
    if time.monotonic() >= STOP_AT:
        raise TimeBudgetReached("Wall-clock budget reached")


def durable_copy(source, target):
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    shutil.copyfile(source, tmp)
    if sha256(tmp) != sha256(source):
        raise IOError(f"Durable copy hash mismatch: {target}")
    os.replace(tmp, target)


def sync(device):
    if device.type == "cuda":
        torch.cuda.synchronize(device)


def set_seed(seed):
    np.random.seed(seed % (2**32 - 1))
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


class Telemetry:
    def __init__(self, device):
        self.device = device
        self.samples = []
        self.stop = threading.Event()
        self.thread = None

    def __enter__(self):
        if self.device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(self.device)
            self.thread = threading.Thread(target=self.poll, daemon=True)
            self.thread.start()
        return self

    def poll(self):
        global STOP_REASON
        while not self.stop.is_set():
            try:
                command = ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,temperature.gpu,power.draw",
                           "--format=csv,noheader,nounits"]
                kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
                out = subprocess.run(command, capture_output=True, text=True, check=True, timeout=4, **kwargs).stdout
                fields = out.splitlines()[0].split(",")
                sample = [float(x.strip()) for x in fields]
                self.samples.append(sample)
                if os.name == "nt" and sample[2] >= 95:
                    STOP_REASON = f"Local GPU thermal cutoff: {sample[2]} C"
            except (OSError, subprocess.SubprocessError, ValueError, IndexError):
                pass
            self.stop.wait(2)

    def __exit__(self, *args):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=5)

    def report(self):
        result = {"samples": len(self.samples)}
        if self.samples:
            arr = np.asarray(self.samples)
            for i, label in enumerate(("gpu_utilization_percent", "gpu_memory_mib", "gpu_temperature_c", "gpu_power_w")):
                result[label] = {"mean": float(arr[:, i].mean()), "peak": float(arr[:, i].max())}
        if self.device.type == "cuda":
            result["torch_peak_allocated_mib"] = torch.cuda.max_memory_allocated(self.device) / 2**20
        return result


def autocast(device, precision):
    if precision == "bf16" and device.type == "cuda":
        return torch.autocast("cuda", dtype=torch.bfloat16)
    return contextlib.nullcontext()


FIRE = {"shoot","laser","cannon","mortar","reed61","flying56","spring","spike"}
AREA = {"laser","reed61","mortar","cannon"}
SUPPORT = {"wind","umbrella","lantern","gravebuster","support","torch","marigold","reflect_peas"}


def distinct(options):
    assigned = {}
    def assign(i, visited):
        for role in options[i]:
            if role in visited: continue
            visited.add(role)
            if role not in assigned or assign(assigned[role], visited):
                assigned[role] = i
                return True
        return False
    return sum(assign(i, set()) for i in range(len(options)))


def public_adjust(data, pack, anchor):
    # Distillation only. No later selections, terminal lineup or outcome is read here.
    out = anchor.copy()
    info = np.zeros((len(data.keys)+2,7), dtype=bool)
    for i,key in enumerate(data.keys):
        m = data.catalogs[-1].get(key,{})
        b = m.get("behavior")
        cost = m.get("cost") or 0
        info[i] = [b in FIRE and cost>=200, b in FIRE and cost<=175,
                   b in {"wall","taunt","spring","garlic","mine","chomp","squash"},
                   b in {"ash","doom","chili","ghost","freeze"}, b=="magnet", bool(m.get("metal")),
                   b in FIRE and (bool(m.get("splash")) or b in AREA)]
    for start in range(0,len(out),1024):
        sl = slice(start,start+1024)
        mine = info[pack.pools[sl,0]].sum(1)
        metal = info[pack.pools[sl,1],5].any(1)
        m = info[pack.candidates[sl]]
        ok = pack.mask[sl] & (~pack.ban[sl,None])
        penalty = np.minimum(1.7, .65 * mine[:,0]+.65*(mine[:,1]==0))*(mine[:,0]>0)
        score = out[sl]
        score -= m[:,:,0]*ok*penalty[:,None]
        for role,bonus in ((1,1.15),(2,.68),(3,.62),(6,.55),(4,1.2)):
            need = (mine[:,role]==0) & ((metal if role==4 else mine[:,0]>0))
            eligible = m[:,:,role] & ok & need[:,None]
            best = np.where(eligible,anchor[sl],-np.inf).argmax(1)
            ix = np.flatnonzero(eligible.any(1))
            j = best[ix]
            leader = np.where(ok,anchor[sl],-np.inf).max(1)[ix]
            prev = anchor[sl][ix,j]
            lift = np.maximum(prev+bonus,leader-(1.65 if role in (1,4) else 2.75))
            # Never stack role bonuses or undo an expensive duplicate penalty.
            ix2 = ~m[ix,j,0]
            score[ix[ix2],j[ix2]] = np.maximum(score[ix[ix2],j[ix2]],lift[ix2])
    return out


def plant_aux_targets(data, functional=False):
    """Learn early defeat and observed expensive-attacker use with a missing-data mask."""
    continuous = {"shoot", "laser", "cannon", "mortar", "reed61", "torch", "flying56", "chomp", "spike"}
    functions = {"wall", "spring", "ice_contact", "taunt", "mine", "squash", "garlic", "ash",
                 "doom", "chili", "croton", "wind", "umbrella", "lantern", "freeze", "charm", "gravebuster"}
    targets = np.zeros((len(data.rows), 3 if functional else 2), dtype=np.float32)
    masks = np.ones_like(targets)
    masks[:, 1:] = 0
    for i, row in enumerate(data.rows):
        game = row["game"]
        if game.get("end") is None and game["regular"] == "zombie":
            masks[i, 0] = 0
        else:
            targets[i, 0] = game["regular"] == "zombie" and game["end"] <= 120
        deployed = game.get("deployments", {}).get("plant")
        if deployed is None:
            continue
        catalog = data.catalogs[data.versions[i]]
        expensive = [k for k in row["decks"]["plant"] if catalog[k].get("behavior") in continuous
                     and (catalog[k].get("cost") or 0) >= 200]
        if functional:
            # Long-game exposure proxy, never label a missed legal action from a deck alone.
            if game.get("end") is not None and game["end"] >= 120:
                used = sum(k in deployed for k in expensive)
                targets[i, 1] = max(0, len(expensive)-max(1, used)) / 6
                masks[i, 1] = 1
            z_used = game.get("deployments",{}).get("zombie",{}) or {}
            metal = any(catalog.get(k,{}).get("metal") for k in z_used)
            # Match each actually deployed slot to at most one distinct function.
            choices = []
            for k in row["decks"]["plant"]:
                if k not in deployed: continue
                card = catalog[k]
                b = card.get("behavior")
                first = deployed[k].get("first")
                options = []
                if first is not None and first <= 60 and b in FIRE and (card.get("cost") or 0)<=175: options.append("early")
                if b in {"wall","taunt","garlic","spring","squash","chomp"}: options.append("block")
                if b == "mine": options.append("trap")
                if b in {"ash","doom","chili","ghost"}: options.append("burst")
                if b in {"freeze","charm","ice_contact","croton"}: options.append("control")
                if b in FIRE and (card.get("splash") or b in AREA): options.append("area")
                if b in SUPPORT or (b == "magnet" and metal): options.append("support")
                choices.append(options)
            if game.get("end") is not None and game["end"] >= 60:
                targets[i, 2] = distinct(choices) / 7
                masks[i, 2] = 1
        elif expensive:
            targets[i, 1] = sum(k in deployed for k in expensive) / len(expensive)
            masks[i, 1] = 1
    return targets, masks


def fit_value(data, training, weights, architecture, epochs, batch, precision, device, seed, plant_aux=False):
    set_seed(seed)
    model = ValueNet(data.attributes, architecture, plant_aux=plant_aux).to(device)
    optim = torch.optim.AdamW(model.parameters(), lr=.003, weight_decay=.001)
    decks = torch.as_tensor(data.decks, device=device)
    version = torch.as_tensor(data.versions, device=device)
    outcomes = torch.as_tensor(data.outcomes, device=device).long()
    ws = torch.as_tensor(weights, device=device)
    ids = torch.as_tensor(training, device=device)
    if plant_aux:
        labels = data.plant_aux_data[plant_aux]
        aux_targets, aux_masks = (torch.as_tensor(x, device=device) for x in labels)
        aux_weights = torch.tensor([.25, .16, .10] if plant_aux == "functional" else [.25, .10], device=device)
    losses = []
    sync(device)
    start = time.monotonic()
    with Telemetry(device) as telemetry:
        for _ in range(epochs):
            check_deadline()
            model.train()
            order = ids[torch.randperm(len(ids), device=device)]
            total = torch.zeros((), device=device)
            for indexes in order.split(batch):
                check_deadline()
                optim.zero_grad(set_to_none=True)
                with autocast(device, precision):
                    pred = model(decks[indexes], version[indexes], with_aux=plant_aux)
                    if plant_aux:
                        pred, auxiliary = pred
                    per = F.cross_entropy(pred.float(), outcomes[indexes], reduction="none")
                    if plant_aux:
                        aux_loss = F.binary_cross_entropy_with_logits(auxiliary.float(), aux_targets[indexes], reduction="none")
                        per = per + (aux_loss * aux_masks[indexes] * aux_weights).sum(1)
                    loss = (per * ws[indexes]).sum() / ws[indexes].sum()
                if not torch.isfinite(loss):
                    raise RuntimeError("Nonfinite value-net loss")
                loss.backward()
                optim.step()
                total += (per.detach() * ws[indexes]).sum()
            losses.append(float(total / ws[ids].sum()))
    sync(device)
    elapsed = time.monotonic() - start
    return model, {"train_games": len(training), "epochs": epochs, "seconds": elapsed,
                   "games_per_second": len(training) * epochs / max(elapsed, 1e-6),
                   "loss": losses, "telemetry": telemetry.report()}


@torch.inference_mode()
def probabilities(model, decks, versions, device, batch=4096, include_aux=False):
    model.eval()
    result = []
    for left in range(0, len(decks), batch):
        check_deadline()
        x = torch.as_tensor(decks[left:left + batch], device=device)
        v = torch.as_tensor(versions[left:left + batch], device=device)
        pred = model(x, v, with_aux=include_aux)
        if include_aux:
            outcome, aux = pred
            pred = torch.cat([torch.softmax(outcome.float(), dim=1), torch.sigmoid(aux.float())], dim=1)
        else:
            pred = torch.softmax(pred.float(), dim=1)
        result.append(pred.cpu().numpy())
    return np.concatenate(result, axis=0)


def metrics(prob, outcomes):
    actual = np.eye(3, dtype=np.float32)[outcomes]
    conf = prob.max(1)
    acc = prob.argmax(1) == outcomes
    ece = 0.
    for low in np.arange(0., 1., .1):
        mask = (conf >= low) & (conf <= low + .1 if low > .89 else conf < low + .1)
        if mask.any():
            ece += float(mask.mean() * abs(acc[mask].mean() - conf[mask].mean()))
    return {"games": len(outcomes), "logloss": float(-np.log(np.maximum(prob[np.arange(len(outcomes)), outcomes], 1e-9)).mean()),
            "brier": float(np.square(prob - actual).sum(1).mean()), "accuracy": float(acc.mean()), "ece10": ece}


def teacher_id(config):
    fields = {k: config[k] for k in ("architecture", "members", "blind_weight", "old_weight", "changed_weight",
                                      "value_epochs", "batch", "precision", "seed")}
    fields["batch"] = config.get("teacher_batch", config["batch"])
    if config.get("plant_aux"):
        fields["plant_aux"] = config["plant_aux"]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16]


def teacher_ensemble(data, config, device, path, manifest_sha):
    path.mkdir(parents=True, exist_ok=True)
    name = teacher_id(config)
    checkpoint = path / f"{name}.pt"
    report_path = path / f"{name}.json"
    weights = data.weights(config["blind_weight"], config["old_weight"], config["changed_weight"])
    members, train_report = [], []
    excluded_folds = []
    for k in range(config["members"]):
        # For the single-prediction baseline, two cross-fit models provide
        # one independent value estimate for every training group. An ensemble
        # excludes two adjacent folds, yielding two OOF estimates per group.
        if config["members"] == 2:
            excluded = [fold for fold in range(5) if fold % 2 == k]
        elif config["members"] == 5:
            excluded = [k, (k + 1) % 5]
        else:
            raise ValueError("Use 2 cross-fit or 5 ensemble members")
        excluded_folds.append(excluded)
    if checkpoint.exists() and report_path.exists():
        receipt = read_json(report_path)
        if receipt["input_sha256"] != manifest_sha or receipt["checkpoint_sha256"] != sha256(checkpoint):
            raise ValueError("Stale or incomplete teacher checkpoint")
        if receipt["teacher"] != name or len(receipt["members"]) != config["members"]:
            raise ValueError("Teacher configuration or member count differs from the requested ensemble")
        states = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if len(states) != config["members"]:
            raise ValueError("Teacher checkpoint has the wrong number of members")
        for state in states:
            model = ValueNet(data.attributes, config["architecture"], plant_aux=config.get("plant_aux", False)).to(device)
            model.load_state_dict(state)
            members.append(model.eval())
        return members, excluded_folds, weights, receipt
    if REQUIRE_TEACHERS:
        raise FileNotFoundError(f"Verified cloud teacher ensemble {name} is required before local head training")
    for k, excluded in enumerate(excluded_folds):
        check_deadline()
        training = np.flatnonzero((data.fold >= 0) & ~np.isin(data.fold, excluded) & (weights > 0))
        if len(training) < 10:
            raise RuntimeError("Insufficient group-isolated value training rows")
        print("teacher", name, "member", k, len(training), flush=True)
        member_file = path / f"{name}-member-{k}.pt"
        member_report = path / f"{name}-member-{k}.json"
        if member_file.exists() and member_report.exists():
            rep = read_json(member_report)
            if rep["input_sha256"] != manifest_sha or rep["checkpoint_sha256"] != sha256(member_file):
                raise ValueError("Stale teacher member checkpoint")
            model = ValueNet(data.attributes, config["architecture"], plant_aux=config.get("plant_aux", False)).to(device)
            model.load_state_dict(torch.load(member_file, map_location="cpu", weights_only=True))
        else:
            model, rep = fit_value(data, training, weights, config["architecture"], config["value_epochs"],
                                   config.get("teacher_batch", config["batch"]), config["precision"], device,
                                   config["seed"] + 101 * k, plant_aux=config.get("plant_aux", False))
            tmp = member_file.with_suffix(".tmp")
            torch.save({key: value.detach().cpu() for key, value in model.state_dict().items()}, tmp)
            os.replace(tmp, member_file)
            rep.update(input_sha256=manifest_sha, checkpoint_sha256=sha256(member_file))
            write_json(member_report, rep)
            if PERSIST_DIR is not None:
                for member_path in (member_file, member_report):
                    durable_copy(member_path, PERSIST_DIR / "teachers" / member_path.name)
        members.append(model.eval())
        train_report.append(rep)
    hold = np.flatnonzero((data.fold == -1) & (data.versions == 1))
    prob = np.mean([probabilities(m, data.decks[hold], data.versions[hold], device) for m in members], axis=0)
    pure_r3_metrics = metrics(prob, data.outcomes[hold])
    tmp = checkpoint.with_suffix(".tmp")
    torch.save([{k: v.detach().cpu() for k, v in model.state_dict().items()} for model in members], tmp)
    os.replace(tmp, checkpoint)
    receipt = {"teacher": name, "input_sha256": manifest_sha, "config": config, "members": train_report,
               "validation_r3": pure_r3_metrics, "validation_rules_version": data.base["build"],
               "excluded_folds": excluded_folds, "checkpoint_sha256": sha256(checkpoint)}
    write_json(report_path, receipt)
    if PERSIST_DIR is not None:
        for item in (checkpoint, report_path):
            durable_copy(item, PERSIST_DIR / "teachers" / item.name)
    return members, excluded_folds, weights, receipt


def base_logits(data, pack, side, device, batch):
    base = DraftHead(data.base[SIDES[side]]).to(device).eval()
    logits = np.zeros(pack.mask.shape, dtype=np.float32)
    with torch.inference_mode():
        for low in range(0, len(pack.row), batch):
            check_deadline()
            high = min(low + batch, len(pack.row))
            logits[low:high] = base(torch.as_tensor(pack.pools[low:high], device=device),
                                    torch.as_tensor(pack.flags[low:high], device=device),
                                    torch.as_tensor(pack.candidates[low:high], device=device)).cpu().numpy()
    return logits


def choose_counterfactuals(pack, anchor, cap, seed):
    valid = pack.comparable & (pack.replacement_pos >= 0)
    if cap <= 0 or cap >= valid.shape[1]:
        return valid
    selected = np.zeros_like(valid)
    rng = np.random.default_rng(seed)
    for i in range(len(valid)):
        avail = np.flatnonzero(valid[i])
        if len(avail) <= cap:
            selected[i, avail] = True
            continue
        top = avail[np.argsort(-anchor[i, avail], kind="stable")[:cap // 3]]
        random_pool = np.setdiff1d(avail, top, assume_unique=True)
        chosen = rng.choice(random_pool, cap - len(top), replace=False)
        selected[i, top] = True
        selected[i, chosen] = True
    return selected


def utility(prob, side, penalty, early_penalty=0., unused_penalty=0., complement_reward=0.):
    sign = 1 if side == 0 else -1
    value = sign * (prob[:, 0] - prob[:, 2]) - penalty * prob[:, 1]
    if side == 0 and early_penalty:
        value -= early_penalty * prob[:, 3]
    if side == 0 and (unused_penalty or complement_reward):
        value += complement_reward * prob[:, 5] - unused_penalty * prob[:, 4]
    return value


def finalize_q_moments(sums, squares, counts):
    """Compute the same FP32 mean and deviation while reusing the accumulators."""
    np.maximum(counts, 1, out=counts)
    np.divide(sums, counts, out=sums)
    np.divide(squares, counts, out=squares)
    for low in range(0, len(sums), 8192):
        high = min(low + 8192, len(sums))
        block = squares[low:high]
        block -= sums[low:high] * sums[low:high]
        np.maximum(block, 0, out=block)
        np.sqrt(block, out=block)
    return sums, squares


@torch.inference_mode()
def teacher_q(data, pack, anchor, members, exclusions, side, config, device, weights=None):
    selected = choose_counterfactuals(pack, anchor, config["q_cap"], config["seed"] + side)
    if weights is not None:
        # Head fitting consumes positive-weight training rows and pure-r3 holdout
        # rows. Avoid evaluating legacy or historical-gate rows with zero weight.
        fold = data.fold[pack.row]
        used = ((fold >= 0) & (weights[pack.row] > 0)) | ((fold == -1) & (data.versions[pack.row] == 1))
        selected &= used[:, None]
    sums = np.zeros(pack.mask.shape, dtype=np.float32)
    squares = np.zeros_like(sums)
    counts = np.zeros(pack.mask.shape, dtype=np.uint8)
    # For deep-set and attention teachers, evaluate distinct candidate matchups
    # in chunks. The actual match utility is subtracted as a local advantage.
    start = time.monotonic()
    include_aux = config.get("plant_aux", False)
    modifiers = (config.get("plant_early_penalty", 0.), config.get("plant_unused_penalty", 0.),
                 config.get("plant_complement_reward", 0.))
    for model, exclude in zip(members, exclusions):
        check_deadline()
        original = utility(probabilities(model, data.decks, data.versions, device, include_aux=include_aux),
                           side, config["timeout_penalty"], *modifiers)
        eligible = np.isin(data.fold[pack.row], exclude) | (data.fold[pack.row] == -1)
        for low in range(0, len(pack.row), 512):
            check_deadline()
            high = min(low + 512, len(pack.row))
            rr, cc = np.nonzero(selected[low:high] & eligible[low:high, None])
            if not len(rr):
                continue
            rr += low
            games = pack.row[rr]
            deck = data.decks[games].reshape(-1, 14).copy()
            deck[np.arange(len(deck)), pack.replacement_pos[rr, cc]] = pack.replacement_id[rr, cc]
            # Canonical order exploits repeated board/card states within a chunk;
            # both teachers are set-valued and ignore card ordering.
            deck = np.sort(deck.reshape(-1, 2, 7), axis=2)
            combined = np.concatenate([data.versions[games, None], deck.reshape(-1, 14)], 1)
            unique, inv = np.unique(combined, axis=0, return_inverse=True)
            pred = probabilities(model, unique[:, 1:].reshape(-1, 2, 7), unique[:, 0], device,
                                 batch=config.get("q_batch", 4096), include_aux=include_aux)
            adv = utility(pred, side, config["timeout_penalty"], *modifiers)[inv] - original[games]
            sums[rr, cc] += adv
            squares[rr, cc] += adv * adv
            counts[rr, cc] += 1
    if selected.any() and np.any(counts[selected] == 0):
        raise RuntimeError("Some counterfactuals have no out-of-fold teacher")
    mean, std = finalize_q_moments(sums, squares, counts)
    print("Q", SIDES[side], "selected", int(selected.sum()), "seconds", round(time.monotonic() - start, 1), flush=True)
    return mean, std, int(selected.sum())


def calibrate_anchor_for_all_legal(data, pack, anchor, side):
    """Clamp uncalibrated non-shortlist base.json logits to a neutral floor so masked-out legacy
    cards (e.g. 卷心菜投手/海盗鹦鹉/水上成长脑光墓碑) cannot hijack all_legal distillation targets."""
    base_side = data.base[SIDES[side]]
    prior = np.asarray(base_side.get("prior", []), dtype=np.float32)
    cov = np.asarray(base_side.get("coverage", []), dtype=np.bool_)
    n_cards = len(data.keys)
    if prior.size < n_cards or cov.size < n_cards:
        return anchor, np.ones(n_cards + 1, dtype=np.float32)
    adj = anchor.copy()
    cands = pack.candidates
    mask = pack.mask
    k_lim = int(base_side.get("shortlist_k", 24))
    seen_in_short = np.zeros(n_cards + 1, dtype=np.bool_)
    seen_in_short[n_cards] = True
    seen_in_short[:n_cards] = cov[:n_cards]
    for i in range(len(cands)):
        m = mask[i]
        idx = np.flatnonzero(m)
        if idx.size == 0:
            continue
        cids = cands[i, idx]
        real_mask = cids < n_cards
        real_idx = idx[real_mask]
        real_cids = cids[real_mask]
        in_short = np.zeros(idx.size, dtype=np.bool_)
        in_short[~real_mask] = True  # pass is always calibrated
        if real_cids.size > 0:
            pvals = prior[real_cids]
            if real_cids.size <= k_lim:
                top_local = np.arange(real_cids.size)
            else:
                top_local = np.argpartition(-pvals, k_lim - 1)[:k_lim]
            in_real = cov[real_cids].copy()
            in_real[top_local] = True
            in_short[real_mask] = in_real
            seen_in_short[real_cids[in_real]] = True
        if in_short.any() and (~in_short).any():
            short_vals = anchor[i, idx[in_short]]
            floor_cap = float(np.percentile(short_vals, 25)) - 1.5
            out_idx = idx[~in_short]
            adj[i, out_idx] = np.minimum(anchor[i, out_idx], floor_cap)
    card_l2_mask = np.where(seen_in_short, 1.0, 0.1).astype(np.float32)
    return adj, card_l2_mask


def fit_head(data, pack, anchor, mean, std, weights, side, job, device, calibration=None):
    set_seed(job["seed"] + 11 + side)
    layer = DraftHead(data.base[SIDES[side]], job["width"], job["depth"]).to(device)
    start_params = [p.detach().clone() for p in layer.parameters()]
    optimizer = torch.optim.AdamW(layer.parameters(), lr=0.0003, weight_decay=1e-5)
    training = np.flatnonzero((data.fold[pack.row] >= 0) & (weights[pack.row] > 0))
    valid = np.flatnonzero((data.fold[pack.row] == -1) & (data.versions[pack.row] == 1))
    conservative = np.empty_like(mean)
    for low in range(0, len(mean), 8192):
        high = min(low + 8192, len(mean))
        conservative[low:high] = mean[low:high] - job["lambda"] * std[low:high]
    if job["mode"] == "all_legal" and job.get("calibrate_unseen_anchor", True):
        adj_anchor, card_l2_np = calibration if calibration is not None else calibrate_anchor_for_all_legal(data, pack, anchor, side)
    else:
        adj_anchor = anchor
        card_l2_np = np.ones(len(data.keys) + 1, dtype=np.float32)
    if side == 0 and job.get("public_roles"):
        adj_anchor = public_adjust(data, pack, adj_anchor)
    card_l2_t = torch.as_tensor(card_l2_np, device=device)[:, None]
    pools = torch.as_tensor(pack.pools, device=device)
    flags = torch.as_tensor(pack.flags, device=device)
    cards = torch.as_tensor(pack.candidates, device=device)
    mask = torch.as_tensor(pack.mask, device=device)
    anchor_t = torch.as_tensor(adj_anchor, device=device)
    target_t = torch.as_tensor(conservative, device=device)
    row_weight = torch.as_tensor(weights[pack.row], device=device)
    train_ids = torch.as_tensor(training, device=device)
    losses = []
    with Telemetry(device) as telemetry:
        for epoch in range(job["head_epochs"]):
            check_deadline()
            order = train_ids[torch.randperm(len(train_ids), device=device)]
            total = torch.zeros((), device=device)
            for idx in order.split(job["batch"]):
                check_deadline()
                logits = layer(pools[idx], flags[idx], cards[idx]).masked_fill(~mask[idx], -1e9)
                adv = target_t[idx] / job["tau"]
                if job["depth"] > 1 and epoch == 0:
                    adv = adv * 0
                target = torch.softmax((anchor_t[idx] + adv).masked_fill(~mask[idx], -1e9), -1)
                per = -(target * torch.log_softmax(logits, -1)).sum(-1)
                w = row_weight[idx]
                reg = torch.zeros((), device=device)
                for p, before in zip(layer.parameters(), start_params):
                    diff2 = (p - before).square()
                    if p is layer.cards:
                        reg = reg + (diff2 * card_l2_t).sum()
                    else:
                        reg = reg + diff2.sum()
                loss = (per * w).sum() / w.sum() + job["l2"] * reg
                if not torch.isfinite(loss):
                    raise RuntimeError("Nonfinite head loss")
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()
                total += (per.detach() * w).sum()
            losses.append(float(total / row_weight[train_ids].sum()))
    layer.eval()
    pred = np.empty((len(valid), pack.candidates.shape[1]), dtype=np.float32)
    with torch.inference_mode():
        for lo in range(0, len(valid), job["batch"]):
            idx = valid[lo:lo + job["batch"]]
            pred[lo:lo + len(idx)] = layer(pools[idx], flags[idx], cards[idx]).cpu().numpy()
    legal = pack.mask[valid]
    base_choice = np.where(legal, adj_anchor[valid], -1e9).argmax(1)
    candidate_choice = np.where(legal, pred, -1e9).argmax(1)
    m = np.arange(len(valid))
    validated = {
        "r3_holdout_decisions": len(valid),
        "anchor_agreement": float((base_choice == candidate_choice).mean()),
        "q_advantage_anchor": float(conservative[valid][m, base_choice].mean()),
        "q_advantage_candidate": float(conservative[valid][m, candidate_choice].mean()),
        "training_decisions": len(training),
        "epochs": job["head_epochs"], "loss": losses, "telemetry": telemetry.report(),
    }
    exported = layer.export(data.base[SIDES[side]], job["mode"])
    # Independently execute the exported FP32 graph over a deterministic
    # sample of public states. The C++ native harness is a separate gate.
    sample = np.random.default_rng(job["seed"] + side).choice(len(pack.row), min(500, len(pack.row)), replace=False)
    ref = export_forward(exported, pack.pools[sample], pack.flags[sample], pack.candidates[sample])
    with torch.inference_mode():
        expected = layer(pools[sample], flags[sample], cards[sample]).cpu().numpy()
    error = float(np.abs(expected - ref).max())
    validated["export_max_abs_diff"] = error
    if not np.isfinite(error) or error > 1e-4:
        raise RuntimeError(f"Serialized draft numerical mismatch: {error}")
    return exported, validated


def base_job(data, config):
    model = convert_anchor(data.base, config["mode"])
    model["revision"] = config["id"]
    return model, {"base_conversion": True, "mode": config["mode"]}


def config_sha(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def save_job(folder, model, report, manifest_sha):
    folder.mkdir(parents=True, exist_ok=True)
    report.update(input_sha256=manifest_sha)
    write_json(folder / "candidate-draft.json", model)
    hash_model = sha256(folder / "candidate-draft.json")
    report["candidate_sha256"] = hash_model
    write_json(folder / "report.json", report)
    write_json(folder / "DONE", {"input_sha256": manifest_sha, "config_sha256": config_sha(report["config"]), "candidate_sha256": hash_model,
                                 "report_sha256": sha256(folder / "report.json")})


def complete_job(folder, manifest_sha, config):
    done = folder / "DONE"
    if not done.exists():
        return False
    info = read_json(done)
    return (info["input_sha256"] == manifest_sha and info["config_sha256"] == config_sha(config)
            and info["candidate_sha256"] == sha256(folder / "candidate-draft.json")
            and info["report_sha256"] == sha256(folder / "report.json"))


def job_config(name, mode, architecture="deepsets", members=2, blind_weight=1.5, lam=.5, width=96, depth=1,
               old_weight=.5):
    return {"id": name, "mode": mode, "architecture": architecture, "members": members, "blind_weight": blind_weight,
            "lambda": lam, "width": width, "depth": depth, "old_weight": old_weight, "changed_weight": old_weight / 2,
            "seed": 83261221, "value_epochs": 45, "head_epochs": 8, "tau": .10, "l2": .002, "timeout_penalty": .12,
            "q_cap": 0, "q_batch": 4096, "batch": 512, "precision": "fp32"}


def configs():
    return [
        job_config("A0_base_p24", "prior24_cov"),
        job_config("A1_base_all", "all_legal"),
        job_config("A2_new_p24", "prior24_cov"),
        job_config("A3_new_all", "all_legal"),
        job_config("B1_ds5_bw0_l05", "all_legal", members=5, blind_weight=0.),
        job_config("B2_ds5_bw15_l00", "all_legal", members=5, lam=0.),
        job_config("B3_ds5_bw15_l05", "all_legal", members=5),
        job_config("B4_ds5_bw15_l10", "all_legal", members=5, lam=1.),
        job_config("B5_st5_bw15_l05", "all_legal", architecture="set_transformer", members=5),
        job_config("B6_st5_bw15_l10", "all_legal", architecture="set_transformer", members=5, lam=1.),
        job_config("B7_st5_bw0_l05", "all_legal", architecture="set_transformer", members=5, blind_weight=0.),
        job_config("C1_d2_h96_2L", "all_legal", architecture="set_transformer", members=5, depth=2),
        job_config("C2_d2_h128_2L", "all_legal", architecture="set_transformer", members=5, width=128, depth=2),
        job_config("C3_d2_h192_2L", "all_legal", architecture="set_transformer", members=5, lam=1., width=192, depth=2),
        job_config("C4_d2_h128_p24", "prior24_cov", architecture="set_transformer", members=5, width=128, depth=2),
        job_config("C5_d2_h128_2L_l10", "all_legal", architecture="set_transformer", members=5, lam=1., width=128, depth=2),
        job_config("D1_r3_only", "all_legal", old_weight=0.),
        job_config("D2_r3_only_st5", "all_legal", architecture="set_transformer", members=5, old_weight=0.),
        dict(job_config("P0_lineup_control", "all_legal", architecture="set_transformer", members=5, old_weight=.20),
             plant_only=True),
        dict(job_config("P1_lineup_st5", "all_legal", architecture="set_transformer", members=5, old_weight=.20),
             plant_only=True, plant_aux=True, plant_early_penalty=.18),
        dict(job_config("P2_lineup_st5_p24", "prior24_cov", architecture="set_transformer", members=5,
                        old_weight=.20, width=128, depth=2), plant_only=True, plant_aux=True, plant_early_penalty=.18),
        dict(job_config("P3_r4_focus_st5", "all_legal", architecture="set_transformer", members=5, old_weight=.08),
             plant_only=True, plant_aux=True, plant_early_penalty=.18),
        dict(job_config("P4_r4_unused_slots", "all_legal", architecture="set_transformer", members=5, old_weight=.08),
             plant_only=True, plant_aux="functional", plant_early_penalty=.18, plant_unused_penalty=.24, plant_complement_reward=.12, exposure_v4=True),
        dict(job_config("P5_r4_functional_coverage", "all_legal", architecture="set_transformer", members=5, old_weight=.08),
             plant_only=True, plant_aux="functional", plant_early_penalty=.18, plant_unused_penalty=.24,
             plant_complement_reward=.12, exposure_v4=True, public_roles=True),
    ]


def packed(root, data, max_games):
    result = []
    manifest = read_json(root / "manifest.json")
    for side, name in enumerate(SIDES):
        path = root / f"decisions-{name}.npz"
        if not max_games and path.exists():
            if path.name not in manifest["files"]:
                cache = read_json(root / "local-decisions-receipt.json")
                if (cache["manifest_sha256"] != sha256(root / "manifest.json")
                        or cache["files"][path.name] != sha256(path)):
                    raise ValueError(f"Unverified local decision cache: {path.name}")
            with np.load(path, allow_pickle=False) as a:
                item = Decisions(**{field: a[field] for field in Decisions.__dataclass_fields__})
            if item.row.max() >= len(data.rows):
                raise ValueError("Decision cache has stale row IDs")
        else:
            item = pack_decisions(data, side)
        result.append(item)
    return result


def q_key(config):
    return (teacher_id(config), config["q_cap"], config["timeout_penalty"], config.get("plant_early_penalty", 0.),
            config.get("plant_unused_penalty", 0.), config.get("plant_complement_reward", 0.), config.get("plant_only", False))


def run_batch(data, packs, cfgs, output, device, manifest_sha, deadline):
    teacher_cache_dir = output / "teachers"
    anchors = [base_logits(data, pack, side, device, min(cfgs[0]["batch"], 1024)) for side, pack in enumerate(packs)]
    # Group variants by their teacher and Q settings. Preserve order within a
    # group so the A2/A3 exact ablation still uses its completed source model.
    groups = {}
    for config in cfgs:
        key = (config["id"],) if config["id"].startswith(("A0_", "A1_")) else q_key(config)
        groups.setdefault(key, []).append(config)
    cfgs = [config for group in groups.values() for config in group]
    # Persist finished models independently so interruption loses only the
    # currently incomplete configuration.
    last_key, q_cache, teacher_receipt = None, None, None
    calibration_cache = {}
    for config in cfgs:
        check_deadline()
        folder = output / "jobs" / config["id"]
        if complete_job(folder, manifest_sha, config):
            print("skip verified", config["id"], flush=True)
            continue
        if time.monotonic() >= deadline:
            break
        start = time.monotonic()
        print("job", config["id"], flush=True)
        if config["id"].startswith(("A0_", "A1_")):
            model, report = base_job(data, config)
        elif config["id"] == "A3_new_all" and (output / "jobs/A2_new_p24/DONE").exists():
            original = dict(config, id="A2_new_p24", mode="prior24_cov")
            source = output / "jobs/A2_new_p24"
            if not complete_job(source, manifest_sha, original):
                raise ValueError("A2/A3 ablation requires exactly matching training configuration")
            model = read_json(source / "candidate-draft.json")
            model["shortlist_mode"] = "all_legal"
            model["revision"] = "pvp83r3-A3_new_all"
            for side in SIDES:
                model[side]["shortlist_mode"] = "all_legal"
            report = {"ablation": "A2 weights unchanged; all_legal only",
                      "source_candidate_sha256": sha256(source / "candidate-draft.json")}
        else:
            plant_only = config.get("plant_only", False)
            key = q_key(config)
            if key != last_key:
                q_cache = None
                members, exclusions, weights, teacher_receipt = teacher_ensemble(
                    data, config, device, teacher_cache_dir, manifest_sha)
                q_cache = [teacher_q(data, p, a, members, exclusions, s, config, device, weights=weights)
                           for s, (p, a) in enumerate(zip(packs, anchors)) if not plant_only or s == 0]
                del members
                if device.type == "cuda":
                    torch.cuda.empty_cache()
                last_key = key
            model = convert_anchor(data.base, config["mode"])
            model["revision"] = data.base.get("build", "pvp83r3") + "-" + config["id"]
            report = {"teacher": teacher_receipt, "head": {}}
            for s, side in enumerate(SIDES):
                if plant_only and side == "zombie":
                    model[side] = deepcopy(data.base[side])
                    model[side].setdefault("shortlist_mode", data.base.get("shortlist_mode", "prior24_cov"))
                    report["head"][side] = {"retained_from_anchor": True}
                    continue
                mean, std, evaluated = q_cache[s]
                calibration = None
                if config["mode"] == "all_legal" and config.get("calibrate_unseen_anchor", True):
                    if s not in calibration_cache:
                        calibration_cache[s] = calibrate_anchor_for_all_legal(data, packs[s], anchors[s], s)
                    calibration = calibration_cache[s]
                model[side], report["head"][side] = fit_head(data, packs[s], anchors[s], mean, std,
                                                            weights, s, config, device, calibration=calibration)
                report["head"][side]["evaluated_counterfactuals"] = evaluated
        report.update(config=config, elapsed_seconds=time.monotonic() - start,
                      device=str(device), torch=torch.__version__)
        save_job(folder, model, report, manifest_sha)
        if PERSIST_DIR is not None:
            for name in ("candidate-draft.json", "report.json", "DONE"):
                durable_copy(folder / name, PERSIST_DIR / "jobs" / config["id"] / name)
    return [config["id"] for config in cfgs if complete_job(output / "jobs" / config["id"], manifest_sha, config)]


def benchmark(data, packs, output, device, budget_seconds, q_cap, quick=False):
    training = np.flatnonzero(data.fold >= 0)
    weight = data.weights(1.5, .5, .25)
    tests = []
    configurations = [(arch, size, precision)
                      for arch in ("deepsets", "set_transformer")
                      for size in (256, 512, 1024, 2048)
                      for precision in ("fp32", "bf16") if precision == "fp32" or device.type == "cuda"]
    deadline = time.monotonic() + budget_seconds
    for architecture, size, precision in configurations:
        if time.monotonic() >= deadline:
            break
        if quick and (size != 256 or precision != "fp32"):
            continue
        print("bench", architecture, size, precision, flush=True)
        model, rep = fit_value(data, training, weight, architecture, 1 if quick else 2, size,
                               precision, device, 83261221)
        rep.update(architecture=architecture, batch=size, precision=precision)
        # Export is FP32. Measure AMP evaluation drift, not a different training
        # trajectory's weight change, on exactly the same value model/states.
        if precision == "bf16":
            hold = np.flatnonzero((data.fold == -1) & (data.versions == 1))
            model.eval()
            with torch.inference_mode():
                x = torch.as_tensor(data.decks[hold], device=device)
                v = torch.as_tensor(data.versions[hold], device=device)
                fp = model(x, v).float()
                with autocast(device, "bf16"):
                    amp = model(x, v).float()
                rep["amp_value_max_abs_logit_diff"] = float((fp - amp).abs().max())
                rep["amp_outcome_agreement"] = float((fp.argmax(-1) == amp.argmax(-1)).float().mean())
        tests.append(rep)
        write_json(output / "stage0-bench.json", {"tests": tests, "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu"})
        del model
        if device.type == "cuda":
            torch.cuda.empty_cache()
    # Repeat the best FP32 configuration for each architecture. BF16 cannot
    # be chosen before the separate exported action-ranking contract passes.
    repeated = []
    for arch in ("deepsets", "set_transformer"):
        candidates = [v for v in tests if v["architecture"] == arch and v["precision"] == "fp32"]
        if not candidates:
            continue
        best = max(candidates, key=lambda v: v["games_per_second"])
        for seed in range(3 if not quick else 1):
            if time.monotonic() >= deadline:
                break
            model, rep = fit_value(data, training, weight, arch, 1 if quick else 2, best["batch"],
                                   "fp32", device, 83261221 + seed)
            if seed == 0:
                pack = packs[0]
                anchor = base_logits(data, pack, 0, device, min(best["batch"], 512))
                # Benchmark Q on a bounded set of actual decisions to estimate batch cost.
                size = min(256 if quick else 2048, len(pack.row))
                small = Decisions(**{f.name: getattr(pack, f.name)[:size] for f in fields(pack)})
                q_config = job_config("benchmark", "all_legal", architecture=arch)
                q_config["q_cap"] = q_cap
                start = time.monotonic()
                _, _, evaluated = teacher_q(data, small, anchor[:size], [model], [list(range(5))], 0, q_config, device)
                rep["q_sample"] = {"decisions": size, "candidate_evaluations": evaluated, "seconds": time.monotonic() - start}
            rep.update(architecture=arch, batch=best["batch"], precision="fp32", repeat=seed)
            repeated.append(rep)
            write_json(output / "stage0-bench.json", {"tests": tests, "repeats": repeated,
                         "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu"})
            del model
    return tests, repeated


def main():
    global STOP_AT, PERSIST_DIR, REQUIRE_TEACHERS
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=["benchmark", "batch", "smoke", "teachers"], required=True)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--max-games", type=int)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--batch", type=int, default=512)
    parser.add_argument("--teacher-batch", type=int, help="Value-network minibatch; defaults to --batch")
    parser.add_argument("--require-teachers", action="store_true", help="Require completed, verified teacher checkpoints")
    parser.add_argument("--q-cap", type=int, default=0)
    parser.add_argument("--jobs", nargs="*")
    parser.add_argument("--precision", choices=["fp32", "bf16"], default="fp32")
    parser.add_argument("--persist-dir", type=Path)
    args = parser.parse_args()
    REQUIRE_TEACHERS = args.require_teachers
    if REQUIRE_TEACHERS and args.mode not in ("batch", "smoke"):
        parser.error("--require-teachers applies to head training")
    if args.teacher_batch is not None and args.teacher_batch <= 0:
        parser.error("--teacher-batch must be positive")
    if args.mode == "teachers" and args.max_games is not None:
        parser.error("Teacher checkpoints require a frozen, complete input manifest")
    device = torch.device(args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    torch.set_num_threads(2)
    torch.set_float32_matmul_precision("highest")
    root = args.input.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    PERSIST_DIR = args.persist_dir.resolve() if args.persist_dir else None
    if PERSIST_DIR is not None:
        PERSIST_DIR.mkdir(parents=True, exist_ok=True)
        for folder in ("jobs", "teachers"):
            if (PERSIST_DIR / folder).exists():
                shutil.copytree(PERSIST_DIR / folder, output / folder, dirs_exist_ok=True)
    manifest_sha = sha256(root / "manifest.json")
    start = time.monotonic()
    STOP_AT = start + args.seconds
    verified_cache_available = not args.max_games and all(
        (root / f"decisions-{side}.npz").is_file() for side in SIDES)
    # Both the teacher-only path and complete decision caches need only the
    # validated final decks. Validate every raw row while streaming and avoid
    # keeping its full legal history in memory alongside the decision tensors.
    data = load(root, limit=args.max_games,
                retain_history=args.mode != "teachers" and not verified_cache_available)
    packs = [] if args.mode == "teachers" else packed(root, data, args.max_games)
    # Native histories have been checked during loading and decision packing.
    # Extract the compact auxiliary targets before dropping game histories.
    aux_modes = {job["plant_aux"] for job in configs()
                 if job.get("plant_aux") and (not args.jobs or job["id"] in args.jobs)}
    data.plant_aux_data = {mode: plant_aux_targets(data, mode == "functional") for mode in aux_modes}
    data.rows = [{"decks": row["decks"], "sample_kind": row["sample_kind"]} for row in data.rows]
    print("loaded", len(data.rows), "decisions", [len(p.row) for p in packs], "seconds", time.monotonic() - start, flush=True)
    if args.mode == "benchmark":
        try:
            tests, repeats = benchmark(data, packs, output, device, args.seconds, args.q_cap, quick=False)
        except TimeBudgetReached as exc:
            print(str(exc), flush=True)
            bench = read_json(output / "stage0-bench.json") if (output / "stage0-bench.json").exists() else {}
            tests, repeats = bench.get("tests", []), bench.get("repeats", [])
        write_json(output / "run-receipt.json", {"manifest_sha256": manifest_sha, "games": len(data.rows),
                   "device": str(device), "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu",
                   "mode": args.mode, "elapsed_seconds": time.monotonic() - start, "tests": len(tests), "repeats": len(repeats)})
        if PERSIST_DIR is not None:
            for name in ("stage0-bench.json", "run-receipt.json"):
                if (output / name).exists():
                    durable_copy(output / name, PERSIST_DIR / name)
        return
    jobs = configs()
    if args.jobs:
        jobs = [job for job in jobs if job["id"] in args.jobs]
    if not jobs:
        raise ValueError("Empty job selection")
    for job in jobs:
        job.update(batch=args.batch, q_cap=args.q_cap, precision=args.precision)
        if args.teacher_batch is not None:
            job["teacher_batch"] = args.teacher_batch
        if args.mode == "smoke":
            job.update(value_epochs=1, head_epochs=1, q_cap=min(4, args.q_cap or 4))
    if args.mode == "teachers":
        # Transfer these CPU checkpoint tensors to the head-training host.
        # Different head layouts and shortlist modes can share one value ensemble.
        unique = {teacher_id(job): job for job in jobs if not job["id"].startswith(("A0_", "A1_"))}
        if not unique:
            parser.error("Choose at least one learned teacher configuration")
        completed = []
        try:
            for name, config in unique.items():
                check_deadline()
                members, _, _, receipt = teacher_ensemble(data, config, device, output / "teachers", manifest_sha)
                completed.append({"teacher": name, "checkpoint_sha256": receipt["checkpoint_sha256"]})
                del members
                if device.type == "cuda":
                    torch.cuda.empty_cache()
        except TimeBudgetReached as exc:
            print(str(exc), flush=True)
        write_json(output / "run-receipt.json", {"manifest_sha256": manifest_sha, "games": len(data.rows),
                   "mode": args.mode, "device": str(device), "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu",
                   "teachers_requested": list(unique), "teachers_complete": completed,
                   "elapsed_seconds": time.monotonic() - start})
        if PERSIST_DIR is not None:
            durable_copy(output / "run-receipt.json", PERSIST_DIR / "run-receipt.json")
        return
    try:
        done = run_batch(data, packs, jobs, output, device, manifest_sha, start + args.seconds)
    except TimeBudgetReached as exc:
        print(str(exc), flush=True)
        done = [job["id"] for job in jobs if complete_job(output / "jobs" / job["id"], manifest_sha, job)]
    write_json(output / "run-receipt.json", {"manifest_sha256": manifest_sha, "games": len(data.rows),
                 "mode": args.mode, "device": str(device), "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu",
                 "platform": platform.platform(), "jobs_requested": [j["id"] for j in jobs], "jobs_complete": done,
                 "elapsed_seconds": time.monotonic() - start})
    if PERSIST_DIR is not None:
        durable_copy(output / "run-receipt.json", PERSIST_DIR / "run-receipt.json")


if __name__ == "__main__":
    main()
