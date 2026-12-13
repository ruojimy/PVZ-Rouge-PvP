"""Unified per-seat battle networks: conversion, paired-perturbation training, blind panel.

Phases (driven by pvp80_r1/night_until_ten.py with PVP80_STUDY_MODULE=unified_study):
  collect  antithetic +/- perturbations of each seat's trainable vector on shared openings,
           opponents rotated through a pool (pure r22, shipped, current and past self-play centers)
  refit    evolution-strategy update of both seats' centers -> refit.json + center.json
  blind    deterministic candidate center vs shipped-equivalent on fresh seeds (same opening,
           same opponent), versus pure r22 and versus the shipped AI
"""
from pathlib import Path
from copy import deepcopy
import hashlib
import json
import os
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'pvp80_r1'))
import experiment as e  # noqa: E402
import numpy as np  # noqa: E402

STUDY = e.OUT / 'unified'
D = STUDY / 'scratch-round'
REC = D / 'receipts'
SEEDS = {'collect': int(os.environ.get('UNIFIED_COLLECT_SEED', '731000000')), 'blind': int(os.environ.get('UNIFIED_BLIND_SEED', '831000000'))}
UBIN = e.OUT / 'build-unified/Release'
EXE = UBIN / 'event_match.exe'
SIDES = ('plant', 'zombie')
E_DIM, H_DIM = 8, 8
DIRECTIONS = int(os.environ.get('UNIFIED_DIRECTIONS', '10'))
BLIND_PAIRS = int(os.environ.get('UNIFIED_BLIND_PAIRS', '3'))
LIMIT = float(os.environ.get('UNIFIED_LIMIT', '600'))
ALPHA = float(os.environ.get('UNIFIED_ALPHA', '0.35'))
# Final evaluation: stop updating, keep the last center, only play the blind panel.
FREEZE = os.environ.get('UNIFIED_FREEZE', '0') == '1'
PRIOR = [-1.0, -0.4, -0.3, -0.6, -1.0, -0.6, 0., 0., -0.3, 0.4, 0.15, -0.3, 0.]
MOVE_NAMES = ['front_row', 'front_near', 'behind', 'lob', 'melee', 'step', 'foe_dist', 'own_dist', 'resource_dist',
              'r22_align', 'current', 'crowd', 'foe_side']
# Trainable vector layout per seat: (path, shape, sigma)
LAYOUT = [(('move', 'lin'), (13,), .25), (('move', 'v'), (H_DIM,), .40), (('move', 'margin'), (), .25),
          (('cross_event',), (E_DIM, 3), .30)]
# UNIFIED_LAYOUT=cross: the hero moves by the learned danger map over every reachable spot (ladders
# included); ES only tunes the few mixing weights of the move cost (danger + travel + position terms).
CROSS = os.environ.get('UNIFIED_LAYOUT', '') == 'cross'
# Optional plant floor gate (move.cross.floor_gate): the plant leaves its floor only when the predicted danger
# at its own spot exceeds the gate. Only the plant base gets the key, so the zombie is unchanged.
PLANT_GATE = os.environ.get('UNIFIED_PLANT_GATE')
# Seats whose center is trained (others stay at their starting center and only play blind panels).
TRAIN_SIDES = tuple(os.environ.get('UNIFIED_TRAIN_SIDES', 'plant,zombie').split(','))
# Starting centers for a fresh run directory (a center.json of an earlier run).
INIT_CENTER = os.environ.get('UNIFIED_INIT_CENTER')
CROSS_INIT = dict(threshold=.15, travel=.02, climb=0., w=[0.] * 5, reach=8., radius=10., decide=True)
if CROSS:
    LAYOUT = [(('move', 'cross', 'w'), (5,), .25), (('move', 'cross', 'threshold'), (), .10),
              (('move', 'cross', 'travel'), (), .02)]
    if PLANT_GATE is not None:LAYOUT.append((('move', 'cross', 'floor_gate'), (), .15))
# UNIFIED_LAYOUT=event: wider per-seat layout on a fixed starting bundle (UNIFIED_BASE). Each entry may name its
# seat (the other seat ignores those coordinates) and a selector into the base array. Trains the deploy decision
# head's output layer, hidden biases and margin; the zombie also fine-tunes its cross-floor mover.
EVENT = os.environ.get('UNIFIED_LAYOUT', '') == 'event'
BASE_FILE = os.environ.get('UNIFIED_BASE')
BLIND_REF = os.environ.get('UNIFIED_BLIND_REF', 'shipped')   # 'base': blind arm 0 is the starting bundle
if EVENT:
    LAYOUT = [(('event', 'w2'), (10, 3), .12, 'plant'), (('event', 'b2'), (3,), .08, 'plant'),
              (('event', 'margin'), (), .08, 'plant'), (('event', 'b1'), (10,), .15, 'plant'),
              (('event', 'w2'), (6,), .12, 'zombie', (slice(None), 0)), (('event', 'b2'), (), .08, 'zombie', 0),
              (('event', 'margin'), (), .08, 'zombie'), (('event', 'b1'), (6,), .15, 'zombie'),
              (('move', 'cross', 'w'), (5,), .12, 'zombie'), (('move', 'cross', 'threshold'), (), .05, 'zombie'),
              (('move', 'cross', 'travel'), (), .01, 'zombie')]
    # cadence knobs of the deploy event head (gen_header knob(); present in the base bundle at production values)
    for _s in SIDES:
        LAYOUT += [(('event', 'max_decisions'), (), .8, _s), (('event', 'until'), (), 60., _s),
                   (('event', 'gap'), (), 4., _s), (('event', 'threat_tiles'), (), 1., _s)]
    LAYOUT.append((('event', 'quiet_gap'), (), 8., 'plant'))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ------------------------------------------------------------------ conversion
def convert(v1, revision, seed=8306):
    rng = np.random.default_rng(seed)
    battle = {}
    for side, key in (('plant', 'plant'), ('zombie', 'spawn')):
        net = dict(event=deepcopy(v1[key]),
                   trunk=dict(mean=[0.] * 20, scale=[1.] * 20, w=(rng.normal(0, .35, (20, E_DIM))).tolist(), b=[0.] * E_DIM),
                   cross_event=np.zeros((E_DIM, 3)).tolist(),
                   move=dict(mean=[0.] * 13, scale=[1.] * 13, lin=list(PRIOR), A=rng.normal(0, .5, (13, H_DIM)).tolist(),
                             B=rng.normal(0, .5, (E_DIM, H_DIM)).tolist(), c=[0.] * H_DIM, v=[0.] * H_DIM,
                             margin=.1, period=.5, reach=6, names=MOVE_NAMES))
        if side == 'zombie':
            net['flags'] = deepcopy(v1['flags'])
            net['cross_flags'] = {k: np.zeros((E_DIM, len(v1['flags'][k]['mean']))).tolist() for k in v1['flags']}
        battle[side] = net
    return {'format': 'pvz-seat-policy-v2', 'revision': revision, 'origin_sha256': hashlib.sha256(
        json.dumps(v1, sort_keys=True).encode()).hexdigest(), 'battle': battle}


def base_bundle():
    if BASE_FILE:return e.read(Path(BASE_FILE))
    path = STUDY / 'base-v2.json'
    if not path.exists():
        STUDY.mkdir(parents=True, exist_ok=True)
        e.save(path, convert(e.read(e.SHIPPED), 'unified-base'))
    if CROSS:
        cpath = STUDY / ('base-cross.json' if PLANT_GATE is None else f'base-cross-gate{PLANT_GATE}.json')
        if not cpath.exists():
            b = e.read(path)
            for s in SIDES:b['battle'][s]['move']['margin'] = 1e9;b['battle'][s]['move']['cross'] = deepcopy(CROSS_INIT)
            if PLANT_GATE is not None:b['battle']['plant']['move']['cross']['floor_gate'] = float(PLANT_GATE)
            b['revision'] = 'unified-base-cross' + ('' if PLANT_GATE is None else f'-gate{PLANT_GATE}');e.save(cpath, b)
        return e.read(cpath)
    return e.read(path)


def _size(shape):
    return int(np.prod(shape)) if shape else 1


def dims():
    return sum(_size(x[1]) for x in LAYOUT)


def sigmas():
    return np.concatenate([np.full(_size(x[1]), x[2]) for x in LAYOUT])


def side_mask(side):
    """1 on the coordinates this seat uses (entries without a seat tag belong to both)."""
    return np.concatenate([np.full(_size(x[1]), float(len(x) < 4 or x[3] == side)) for x in LAYOUT])


def net_side(net):
    return 'zombie' if 'flags' in net else 'plant'


def apply(net, theta):
    """theta is in sigma units on top of the base network."""
    net = deepcopy(net);i = 0;step = sigmas() * theta;me = net_side(net)
    for entry in LAYOUT:
        path, shape = entry[0], entry[1];n = _size(shape)
        seat = entry[3] if len(entry) > 3 else None;sel = entry[4] if len(entry) > 4 else None
        parent = net
        for k in path[:-1]: parent = parent.get(k, {}) if isinstance(parent, dict) else {}
        if path[-1] not in parent or (seat is not None and seat != me):   # unused coordinate for this seat
            i += n;continue
        base = np.asarray(parent[path[-1]], float)
        if sel is not None:
            base = base.copy();base[sel] = base[sel] + (step[i:i + n].reshape(shape) if shape else step[i])
            parent[path[-1]] = base.tolist()
        else:
            parent[path[-1]] = (base + step[i:i + n].reshape(shape)).tolist() if shape else float(base + step[i])
        i += n
    return net


def shipped_net(base, side):
    net = deepcopy(base['battle'][side]);net['move']['margin'] = 1e9
    net['move'].pop('cross', None);net['move'].pop('danger', None)
    return net


def bundle_for(base, nets, revision):
    return {'format': 'pvz-seat-policy-v2', 'revision': revision, 'battle': nets}


# ------------------------------------------------------------------ state
def centers_before(folder):
    """Latest finished centers strictly before this round folder (theta per side, history)."""
    base = folder.parent
    done = [f for f in sorted(base.glob('round-*')) if f.name < folder.name and (f / 'center.json').exists()]
    if not done:
        if INIT_CENTER:
            th = e.read(Path(INIT_CENTER))['theta']
            return {s: np.pad(np.asarray(th[s], float), (0, dims() - len(th[s]))) for s in SIDES}, []
        return {s: np.zeros(dims()) for s in SIDES}, []
    hist = [e.read(f / 'center.json') for f in done]
    return {s: np.asarray(hist[-1]['theta'][s]) for s in SIDES}, hist


def round_index(folder):
    return int(folder.name.split('-')[1])


# ------------------------------------------------------------------ games
def game(p, sc, bundle_path, pure, limit):
    e.disk()
    dest = p / 'out.jsonl'
    cmd = [EXE, '--corpus', p, '--id', '000', '--out', dest, '--no-records', '--digest-every', '0',
           '--limit-seconds', str(limit), '--control-hz', '15']
    env = dict(os.environ, PVZ_AI_POLICY=str(e.SHIPPED), PVZ_STUDY_PURE_R22=pure)
    if bundle_path is not None:env['PVZ_UNIFIED_POLICY'] = str(bundle_path)
    else:env.pop('PVZ_UNIFIED_POLICY', None)
    proc = e.games.native_run(cmd, cwd=e.RELEASE, env=env, capture_output=True, timeout=1500)
    if proc.returncode:raise RuntimeError((sc['seed'], proc.returncode, proc.stderr.decode('utf8', 'replace')[-600:]))
    h, f = map(json.loads, dest.read_bytes().splitlines())
    dest.unlink()
    assert (h['decks'], h['bans'], h['seed']) == (sc['decks'], sc['bans'], sc['seed']) and not f['ai_error']
    assert h['rules'] == sc['rules']
    from run_games import result_at
    return dict(regular=result_at(f['regular']), extended=result_at(f), end=f['time'], hp=f['hp'], digest=f['log_sha256'],
                deploy=f['deploy'], decisions=f['decisions'], mover=f.get('mover', {}), unified=h.get('unified_revision'), pure=pure)


def reward(g, side):
    other = 'zombie' if side == 'plant' else 'plant'
    w = g['regular']
    base = 1. if w == side else -1. if w == other else -.35 if w == 'D' else -.55
    hp = g['hp'] if isinstance(g['hp'], dict) else {}
    diff = float(hp.get(side, 0) or 0) - float(hp.get(other, 0) or 0)
    return base + .3 * float(np.clip(diff / 60., -1, 1))


_RANKER = None


import threading
_RANKER_LOCK = threading.Lock()


def ranker():
    global _RANKER
    with _RANKER_LOCK:
        if _RANKER is None:
            from live_batch_draft import LiveBatchDraft
            _RANKER = LiveBatchDraft(*e.BASE, temperature_limit=85)
    return _RANKER


def close_ranker():
    global _RANKER
    if _RANKER is not None:_RANKER.close();_RANKER = None


def opening(seed):
    from build_fast_room import EXE as ROOM
    rejected = []
    for offset in range(12):
        s = seed + 1000000 * offset
        sc, err = e.draft_api.draft(s, *e.BASE, [], 'top8', fast_room=ROOM, gpu_ranker=ranker())
        if not err:return sc, rejected
        rejected.append([s, err])
    raise ValueError((seed, rejected))


# ------------------------------------------------------------------ phases
def pool_setup(workdir, name):
    import cool_pool as pool
    pool.DIR = workdir;pool.LIMITS = workdir / 'limits.json'
    e.save(workdir / 'active.json', dict(name=name))
    return pool


def collect(workdir, folder):
    if FREEZE:
        e.write_receipt(folder / 'collect.gz', []);return
    pool = pool_setup(workdir, 'collect');ranker()
    base = base_bundle();centers, hist = centers_before(folder);r = round_index(folder)
    rng = np.random.default_rng(1000 + r)
    eps = {s: rng.standard_normal((DIRECTIONS, dims())) * side_mask(s) for s in SIDES}
    e.save(folder / 'directions.json', {s: eps[s].tolist() for s in SIDES})
    past = {s: (np.asarray(hist[max(0, len(hist) - 6)]['theta'][s]) if hist else centers[s]) for s in SIDES}
    pool_names = ['r22', 'shipped', 'self', 'past']
    bundles = folder / 'bundles';bundles.mkdir(exist_ok=True)

    def run(side, k, sign):
        label = f'collect-{side}-{k}-{sign}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        other = 'zombie' if side == 'plant' else 'plant'
        foe = pool_names[(r + k) % 4]
        seed = SEEDS['collect'] + r * 1000 + SIDES.index(side) * 100 + k
        sc, rejected = opening(seed)
        me = apply(base['battle'][side], centers[side] + (1 if sign == 'plus' else -1) * eps[side][k])
        them = (shipped_net(base, other) if foe in ('r22', 'shipped') else
                apply(base['battle'][other], centers[other] if foe == 'self' else past[other]))
        path = bundles / f'{side}-{k}-{sign}.json'
        e.save(path, bundle_for(base, {side: me, other: them}, f'unified-r{r}-{side}-{k}-{sign}'))
        with e.games.corpus(sc) as p:
            g = game(p, sc, path, other if foe == 'r22' else '', LIMIT)
        path.unlink()
        row = dict(label=label, side=side, k=k, sign=sign, foe=foe, seed=sc['seed'], rejected=rejected, game=g,
                   reward=reward(g, side))
        e.write_receipt(receipt, row)
        return row

    jobs = [(s, k, sg) for s in TRAIN_SIDES for k in range(DIRECTIONS) for sg in ('plus', 'minus')]
    rows = pool.collect(run, jobs, int(os.environ.get('PVP80_LANES', '8')))
    e.write_receipt(folder / 'collect.gz', sorted(rows, key=lambda x: x['label']))


def refit(folder):
    centers, hist = centers_before(folder);r = round_index(folder)
    rows = e.get(folder / 'collect.gz')
    out = {};stats = {}
    if FREEZE:
        assert not rows
        base = base_bundle()
        e.save(folder / 'center.json', dict(round=r, theta={s: centers[s].tolist() for s in SIDES}, frozen=True))
        e.save(folder / 'candidate-v2.json', bundle_for(base, {s: apply(base['battle'][s], centers[s]) for s in SIDES}, f'unified-frozen-r{r}'))
        e.save(folder / 'refit.json', dict(round=r, frozen=True, stats={}, candidate=sha(folder / 'candidate-v2.json')))
        return
    eps = e.read(folder / 'directions.json')
    for s in SIDES:
        if s not in TRAIN_SIDES:
            out[s] = centers[s];continue
        by = {(x['k'], x['sign']): x for x in rows if x['side'] == s}
        d = np.asarray([by[(k, 'plus')]['reward'] - by[(k, 'minus')]['reward'] for k in range(DIRECTIONS)])
        E = np.asarray(eps[s])
        grad = (d[:, None] * E).mean(0) / 2.
        step = ALPHA * grad
        norm = float(np.linalg.norm(step));cap = .6 * np.sqrt(side_mask(s).sum()) / 4.
        if norm > cap:step *= cap / norm
        out[s] = np.clip(centers[s] + step, -3, 3)
        stats[s] = dict(differences=d.tolist(), nonzero=int(np.count_nonzero(d)), step_norm=float(np.linalg.norm(step)),
                        center_norm=float(np.linalg.norm(out[s])),
                        margin=float(apply(base_bundle()['battle'][s], out[s])['move']['margin']),
                        foes={f: [float(np.mean([by[(k, sg)]['reward'] for k in range(DIRECTIONS) for sg in ('plus', 'minus')
                                                 if by[(k, sg)]['foe'] == f]) if any(by[(k, 'plus')]['foe'] == f for k in range(DIRECTIONS)) else None)]
                              for f in ('r22', 'shipped', 'self', 'past')},
                        mover_seconds=float(np.mean([x['game']['mover'].get(s, {}).get('seconds', 0) for x in by.values()])))
    e.save(folder / 'center.json', dict(round=r, theta={s: out[s].tolist() for s in SIDES}))
    base = base_bundle()
    e.save(folder / 'candidate-v2.json', bundle_for(base, {s: apply(base['battle'][s], out[s]) for s in SIDES}, f'unified-center-r{r}'))
    e.save(folder / 'refit.json', dict(round=r, stats=stats, candidate=sha(folder / 'candidate-v2.json')))


def blind(workdir, folder):
    pool = pool_setup(workdir, 'blind');ranker()
    base = base_bundle();r = round_index(folder)
    cand = e.read(folder / 'candidate-v2.json')
    bundles = folder / 'bundles';bundles.mkdir(exist_ok=True)

    def run(side, i, arm):
        label = f'blind-{side}-{i}-{arm}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        other = 'zombie' if side == 'plant' else 'plant'
        foe = ('r22', 'shipped')[(r + i) % 2]
        seed = SEEDS['blind'] + r * 1000 + SIDES.index(side) * 100 + i
        sc, rejected = opening(seed)
        me = cand['battle'][side] if arm == 1 else (base['battle'][side] if BLIND_REF == 'base' else shipped_net(base, side))
        path = bundles / f'blind-{side}-{i}-{arm}.json'
        e.save(path, bundle_for(base, {side: me, other: shipped_net(base, other)}, f'unified-blind-r{r}-{side}-{i}-{arm}'))
        with e.games.corpus(sc) as p:
            g = game(p, sc, path, other if foe == 'r22' else '', 1200)
        path.unlink()
        row = dict(label=label, side=side, i=i, arm=arm, foe=foe, seed=sc['seed'], game=g)
        e.write_receipt(receipt, row)
        return row

    jobs = [(s, i, a) for s in SIDES for i in range(BLIND_PAIRS) for a in (0, 1)]
    rows = pool.collect(run, jobs, int(os.environ.get('PVP80_LANES', '8')))
    e.write_receipt(folder / 'blind.gz', sorted(rows, key=lambda x: x['label']))


def round_result(folder):
    rows = e.get(folder / 'blind.gz');ref = e.read(folder / 'refit.json')
    panels = {}
    for side in SIDES:
        for foe in ('r22', 'shipped'):
            pairs = {}
            for x in rows:
                if x['side'] == side and x['foe'] == foe:pairs.setdefault(x['i'], {})[x['arm']] = x['game']
            win = lambda g: g['regular'] == side
            ps = [p for p in pairs.values() if len(p) == 2]
            panels[f'{side}-{foe}'] = dict(pairs=len(ps), shipped=sum(win(p[0]) for p in ps), candidate=sum(win(p[1]) for p in ps),
                candidate_only=sum(win(p[1]) and not win(p[0]) for p in ps), shipped_only=sum(win(p[0]) and not win(p[1]) for p in ps),
                timeouts=[sum(p[a]['regular'] == 'T' for p in ps) for a in (0, 1)],
                same_digest=sum(p[0]['digest'] == p[1]['digest'] for p in ps),
                mover_seconds=[float(np.mean([p[a]['mover'].get(side, {}).get('seconds', 0) for p in ps])) if ps else 0 for a in (0, 1)])
    e.save(folder / 'result.json', dict(at=e.timestamp(), round=ref['round'], blind=panels, refit=ref['stats']))


def worker(phase, workdir, *, count=4, rotation=None, fresh_files=None, revision=None, on_budget=None):
    import cool_pool as pool
    from native_budget import NativeBudget
    from build_fast_room import EXE as ROOM
    cfg = e.read(workdir / 'limits.json')
    pool.restrict_worker(cfg)
    e.WORK = workdir / 'scratch'
    programs = [e.BIN / (n + '.exe') for n in ('event_match', 'reference_match', 'native_cold_export', 'ranked_draft_room')]
    e.NATIVE_BUDGET = NativeBudget(cfg, [*programs, ROOM, EXE])
    if on_budget is not None:on_budget(e.NATIVE_BUDGET)
    e.games.native_popen = e.NATIVE_BUDGET.popen;e.games.native_run = e.NATIVE_BUDGET.run
    e.prepare()
    assert sha(EXE) == e.read(e.OUT / 'build-unified.json')['event_match']
    folder = workdir.parent
    globals()['REC'] = folder / 'receipts';REC.mkdir(exist_ok=True)
    try:
        if phase == 'collect':collect(workdir, folder)
        elif phase == 'refit':refit(folder)
        else:blind(workdir, folder)
    finally:close_ranker()
