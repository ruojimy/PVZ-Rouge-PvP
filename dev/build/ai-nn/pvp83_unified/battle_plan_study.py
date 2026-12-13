"""In-battle strategy-plan training on the new draft distribution (PvP82 r3, 胜率模式 7+7, 家院).

Supervisor study module (PVP80_STUDY_MODULE=battle_plan_study, pvp80_r1/night_until_ten.py).
The battle runs the research event_match built with UNIFIED_BUILD_NAME=build-plan UNIFIED_PLAN_SCALE=1:
each seat's r22 strategy plan (every 1.5 s) is scaled knob by knob by exp(theta) (PVZ_PLAN_SCALE_*);
unset = the shipped plan, byte-identical games. Decks: both seats drafted by the frozen candidate draft
head (BP_DRAFT, coupled Gumbel sampling), so the battle AI trains against the decks it will meet.

theta has 3 x knobs values: one scale vector per phase (0-150 s, 150-420 s, deathmatch 420 s+).

Each round:
  collect  BP_COLLECT antithetic pairs: one focal seat per pair (alternating), same opening, theta = clip(pi(decks) +/- eps),
           eps ~ N(0, BP_SIGMA); the other seat plays the shipped plan (theta 0)
  refit    1) deck value net (deckvalue_attr.Net, id + attributes) on every game (draft corpora + this run)
           2) frozen deck embeddings p, z; per seat a residual net r_side([p, z, theta_side]) -> 3 logits added to the
              deck logits, trained on this run's games (theta of the other seat is 0 by construction)
           3) policy pi(decks) = argmax_theta E[win - loss] - BP_LAMBDA |theta|^2, theta in [-1, 1]^d (gradient ascent)
  blind    BP_BLIND pairs per seat: same opening (candidate drafts), focal seat pi(decks) vs shipped plan, other seat shipped
"""
from pathlib import Path
import gzip
import json
import os
import random
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import unified_study as u  # noqa: E402
from unified_study import e, SIDES, sha  # noqa: E402
import draft_value_study as dv  # noqa: E402
import numpy as np  # noqa: E402

STUDY = u.STUDY
BUILD_NAME = os.environ.get('BP_BUILD', 'build-plan')
EXE = e.OUT / BUILD_NAME / 'Release/event_match.exe'
MANIFEST = e.OUT / (BUILD_NAME + '.json')
DRAFT = Path(os.environ.get('BP_DRAFT', str(STUDY / 'draft-gate-20261209/frozen-r61-draft.json')))
N_COLLECT = int(os.environ.get('BP_COLLECT', '16'))       # antithetic pairs per round (32 games)
N_BLIND = int(os.environ.get('BP_BLIND', '12'))           # pairs per seat
SIGMA = float(os.environ.get('BP_SIGMA', '.35'))
LAMBDA = float(os.environ.get('BP_LAMBDA', '.05'))
EPOCHS = int(os.environ.get('BP_EPOCHS', '300'))
FIXED = os.environ.get('BP_FIXED', '')   # frozen gate: json {side: flat theta} used for every deck, no training
# iteration 2: every seat always plays BASE[side] + theta (theta = the learned delta, 0 = base plan);
# blind arm 0 = base plan. BP_BASE json {side: flat theta} (e.g. the shipped r4 plant theta).
BASE_THETA = json.loads(Path(os.environ['BP_BASE']).read_text(encoding='utf8')) if os.environ.get('BP_BASE') else {}
BLIND_SIDES = tuple(os.environ.get('BP_BLIND_SIDES', 'plant,zombie').split(','))
TRAIN_SIDES = tuple(os.environ.get('BP_TRAIN_SIDES', 'plant,zombie').split(','))  # collect focal seats
LIMIT = 600
KNOBS = None
SEEDS = {'collect': 1001000000, 'blind': 1003000000}
D = REC = None
BLIND_STYLE = ANCHOR_DRIFT = PARENT = None
_LOCK = threading.Lock()
_POLICY = {}


PHASES = 3   # theta per phase: opening (<150 s), middle (<420 s), deathmatch


def dim(side):
    return PHASES * len(knobs()[side])


def knobs():
    global KNOBS
    if KNOBS is None:KNOBS = e.read(MANIFEST)['plan_knobs']
    return KNOBS


# ------------------------------------------------------------------ games
def play(sc, theta):
    """theta: side -> list (or None = shipped plan)."""
    e.disk()
    with e.games.corpus(sc) as p:
        dest = p / 'out.jsonl'
        cmd = [EXE, '--corpus', p, '--id', '000', '--out', dest, '--no-records', '--digest-every', '0',
               '--limit-seconds', str(LIMIT), '--control-hz', '15']
        env = dict(os.environ, PVZ_AI_POLICY=str(e.SHIPPED), PVZ_STUDY_PURE_R22='')
        env.pop('PVZ_UNIFIED_POLICY', None)
        for s in SIDES:
            name = 'PVZ_PLAN_SCALE_' + s.upper();env.pop(name, None)
            full = full_theta(theta, s)
            if full is not None:env[name] = ','.join(f'{x:.6f}' for x in full)
        proc = e.games.native_run(cmd, cwd=e.RELEASE, env=env, capture_output=True, timeout=1500)
        if proc.returncode:raise RuntimeError((sc['seed'], proc.returncode, proc.stderr.decode('utf8', 'replace')[-600:]))
        h, f = map(json.loads, dest.read_bytes().splitlines())
        dest.unlink()
    assert (h['decks'], h['bans'], h['seed']) == (sc['decks'], sc['bans'], sc['seed']) and not f['ai_error']
    from run_games import result_at
    return dict(regular=result_at(f['regular']), extended=result_at(f), end=f['time'], hp=f['hp'], digest=f['log_sha256'],
                deploy=f['deploy'])


def full_theta(theta, s):
    base = BASE_THETA.get(s);delta = theta.get(s)
    if base is None:return delta
    if delta is None:return list(base)
    assert len(base) == len(delta), (s, len(base), len(delta))
    return np.clip(np.asarray(base) + np.asarray(delta), -1, 1).tolist()


def draft_opening(seed):
    cand = dv.load(DRAFT)
    sc, rejected = dv.opening(seed, {s: cand for s in SIDES}, os.environ.get('BP_DRAFT_STYLE', 'coupled'))  # 'greedy' = in-game AI draft
    return sc


# ------------------------------------------------------------------ policy
def latest(folder, name):
    done = [f / name for f in sorted(folder.parent.glob('round-*')) if f.name < folder.name and (f / name).exists()]
    return done[-1] if done else None


class Model:
    def __init__(self, path):
        import torch
        import deckvalue_attr as dva
        blob = torch.load(path, weights_only=False)
        self.keys = blob['keys'];self.ids = {k: i for i, k in enumerate(self.keys)}
        self.vnet = dva.Net(blob['Arow'], len(self.keys), True, True);self.vnet.load_state_dict(blob['vnet']);self.vnet.eval()
        self.res = {}
        for s in SIDES:
            r = residual(blob['emb'], dim(s), s, blob.get('arch', 'mlp'));r.load_state_dict(blob['res'][s]);r.eval();self.res[s] = r
        self.meta = blob.get('meta', {})

    def embed(self, decks):
        import torch
        X = torch.zeros(1, 2, len(self.keys))
        for j, s in enumerate(SIDES):
            for k in decks[s]:X[0, j, self.ids[k]] = 1.
        return deck_parts(self.vnet, X)

    def theta(self, decks, side):
        import torch
        torch.set_num_threads(1)
        p, z, base = self.embed(decks)
        return optimise(self.res[side], p, z, base, side, dim(side), lam=shrink(self.meta.get('rows', {}).get(side, 0)))


def residual(emb, d, side=None, arch='lin'):
    import torch
    import torch.nn as nn
    if arch == 'mlp':   # 11:47 replaced: overfit (holdout logloss 1.4-8.4 vs deck-only .4-.8)
        net = nn.Sequential(nn.Linear(2 * emb + d, 64), nn.GELU(), nn.Linear(64, 64), nn.GELU(), nn.Linear(64, 3))
        nn.init.zeros_(net[-1].weight);nn.init.zeros_(net[-1].bias)
        return net

    class Lin(nn.Module):
        # scalar shift of the seat's (win - loss) logit, linear in theta with a deck-dependent slope:
        # s = theta . (w0 + W tanh(A [p, z])); logits += s * (+1, 0, -1) for the plant (mirrored for the zombie)
        def __init__(self):
            super().__init__()
            self.emb, self.d = emb, d
            self.h = nn.Sequential(nn.Linear(2 * emb, 8), nn.Tanh())
            self.w0 = nn.Parameter(torch.zeros(d));self.W = nn.Parameter(torch.zeros(8, d))
            self.register_buffer('dirv', torch.tensor([1., 0., -1.] if side == 'plant' else [-1., 0., 1.]))

        def forward(self, x):
            pz, th = x[:, :2 * self.emb], x[:, 2 * self.emb:]
            sl = self.w0 + self.h(pz) @ self.W
            return (th * sl).sum(1, keepdim=True) * self.dirv
    return Lin()


def deck_parts(vnet, X):
    import torch
    with torch.no_grad():
        c = torch.cat([vnet.attr, vnet.embed], 1)
        H = [vnet.card[j](c) for j in range(2)]
        p = vnet.deck[0](X[:, 0] @ H[0]);z = vnet.deck[1](X[:, 1] @ H[1])
        base = vnet.head(torch.cat([p, z, p * z], 1))
    return p, z, base


def shrink(rows):
    # fewer games -> stronger pull to the shipped plan (lambda x max(1, 600/rows))
    return LAMBDA * max(1., 600. / max(rows, 1))


def margin(logits, side):
    import torch
    pr = torch.softmax(logits, -1)
    return (pr[:, 0] - pr[:, 2]) if side == 'plant' else (pr[:, 2] - pr[:, 0])


def optimise(res, p, z, base, side, d, steps=80, lam=None):
    lam = LAMBDA if lam is None else lam
    import torch
    th = torch.zeros(p.shape[0], d, requires_grad=True)
    opt = torch.optim.Adam([th], lr=.05)
    for _ in range(steps):
        out = base + res(torch.cat([p, z, th], 1))
        loss = -(margin(out, side) - lam * (th ** 2).sum(1)).sum()
        opt.zero_grad();loss.backward();opt.step()
        with torch.no_grad():th.clamp_(-1, 1)
    return th.detach()


def policy(folder):
    if FIXED:return json.loads(Path(FIXED).read_text(encoding='utf8'))
    path = latest(folder, 'candidate-plan.pt') if not (folder / 'candidate-plan.pt').exists() else folder / 'candidate-plan.pt'
    if path is None:return None
    with _LOCK:
        if str(path) not in _POLICY:_POLICY.clear();_POLICY[str(path)] = Model(path)
        return _POLICY[str(path)]


def theta_for(model, decks, side):
    if model is None:return [0.] * dim(side)
    if isinstance(model, dict):return [float(x) for x in model.get(side) or [0.] * dim(side)]
    with _LOCK:
        return [float(x) for x in model.theta(decks, side)[0]]


# ------------------------------------------------------------------ phases
def collect(workdir, folder):
    pool = u.pool_setup(workdir, 'collect');r = u.round_index(folder)
    model = policy(folder)

    def run(j, sign):
        label = f'collect-{j:03}-{"+-"[sign]}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        side = TRAIN_SIDES[(r + j) % len(TRAIN_SIDES)]
        seed = SEEDS['collect'] + r * 1000 + j
        sc = draft_opening(seed)
        center = theta_for(model, sc['decks'], side)
        rng = np.random.default_rng(seed)
        eps = rng.normal(0, SIGMA, len(center))
        th = np.clip(np.asarray(center) + (eps if sign == 0 else -eps), -1, 1).tolist()
        row = dict(label=label, pair=j, sign=sign, side=side, seed=sc['seed'], decks=sc['decks'], bans=sc['bans'],
                   theta={side: th}, center=center)
        try:row['game'] = play(sc, {side: th})
        except Exception as exc:row['error'] = str(exc)[-600:]
        e.write_receipt(receipt, row)
        return row

    rows = pool.collect(run, [(j, s) for j in range(N_COLLECT) for s in (0, 1)], int(os.environ.get('PVP80_LANES', '8')))
    e.write_receipt(folder / 'collect.gz', sorted(rows, key=lambda x: x['label']))


def blind(workdir, folder):
    pool = u.pool_setup(workdir, 'blind');r = u.round_index(folder)
    model = policy(folder)

    def run(side, i, arm):
        label = f'blind-{side}-{i}-{arm}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        seed = SEEDS['blind'] + r * 1000 + SIDES.index(side) * 100 + i
        sc = draft_opening(seed)
        th = theta_for(model, sc['decks'], side) if arm == 1 else None
        row = dict(label=label, side=side, i=i, arm=arm, seed=sc['seed'], decks=sc['decks'], bans=sc['bans'], theta={side: th})
        try:row['game'] = play(sc, {side: th})
        except Exception as exc:row['error'] = str(exc)[-600:]
        e.write_receipt(receipt, row)
        return row

    jobs = [(s, i, a) for s in BLIND_SIDES for i in range(N_BLIND) for a in (0, 1)]
    rows = pool.collect(run, jobs, int(os.environ.get('PVP80_LANES', '8')))
    e.write_receipt(folder / 'blind.gz', sorted(rows, key=lambda x: x['label']))


def round_result(folder):
    rows = e.get(folder / 'blind.gz');ref = e.read(folder / 'refit.json')
    pairs = {}
    for x in rows:pairs.setdefault((x['side'], x['i']), {})[x['arm']] = x
    panels = {}
    for side in SIDES:
        ps = [p for (s, _), p in pairs.items() if s == side and 0 in p and 1 in p and 'game' in p[0] and 'game' in p[1]]
        win = lambda x: x['game']['regular'] == side
        th = np.asarray([p[1]['theta'][side] for p in ps]) if ps else np.zeros((0, 1))
        panels[side] = dict(pairs=len(ps), shipped=sum(win(p[0]) for p in ps), candidate=sum(win(p[1]) for p in ps),
                            candidate_only=sum(win(p[1]) and not win(p[0]) for p in ps), shipped_only=sum(win(p[0]) and not win(p[1]) for p in ps),
                            same_game=sum(p[0]['game']['digest'] == p[1]['game']['digest'] for p in ps),
                            timeouts=[sum(p[a]['game']['regular'] == 'T' for p in ps) for a in (0, 1)],
                            theta_mean=th.mean(0).round(3).tolist() if len(th) else [], theta_abs=float(np.abs(th).mean()) if len(th) else 0.)
    e.save(folder / 'result.json', dict(at=e.timestamp(), round=u.round_index(folder), blind=panels,
                                        refit={k: v for k, v in ref.items() if k != 'history'}))


# ------------------------------------------------------------------ learning
def all_rows(folder):
    """(corpus rows without theta, this run's rows with theta)."""
    base = [x for f in [f for c in dv.CORPUS + [STUDY / 'draft-value-20261208'] for f in sorted(c.glob('round-*/collect.gz'))]
            for x in json.loads(gzip.decompress(f.read_bytes())) if 'game' in x]
    own = [x for f in sorted(folder.parent.glob('round-*/collect.gz')) if f.parent.name <= folder.name
           for x in json.loads(gzip.decompress(f.read_bytes())) if 'game' in x]
    return base, own


def fit(base_rows, own_rows, out_path, seed=0, log=print):
    import torch
    import deckvalue_attr as dva
    torch.set_num_threads(int(os.environ.get('DV_THREADS', '1')))
    torch.manual_seed(seed)
    t0 = time.time()
    head = json.loads(Path(e.BASE[0]).read_text(encoding='utf8'))
    keys = head['keys'];ids = {k: i for i, k in enumerate(keys)};n = len(keys)
    cat = json.loads(dv.CATALOG.read_text(encoding='utf8'))['cards']
    cards = {k: cat[k] for k in keys if k in cat}
    akeys, cols, A, beh = dva.attributes(cards)
    Arow = np.zeros((n, A.shape[1]), np.float32);ai = {k: i for i, k in enumerate(akeys)}
    for k in keys:
        if k in ai:Arow[ids[k]] = A[ai[k]]
    rows = base_rows + own_rows
    lab = lambda x: 0 if x['game']['regular'] == 'plant' else 2 if x['game']['regular'] == 'zombie' else 1
    y = np.asarray([lab(x) for x in rows])
    X = np.zeros((len(rows), 2, n), np.float32)
    for i, x in enumerate(rows):
        for j, s in enumerate(SIDES):
            for k in x['decks'][s]:X[i, j, ids[k]] = 1.
    rng = np.random.default_rng(seed)
    inner = rng.random(len(rows)) < .1
    Xt = torch.tensor(X);yt = torch.tensor(y)
    vnet = dva.train(dva.Net(Arow, n, True, True), Xt[~inner], yt[~inner], Xt[inner], yt[inner], dv.VALUE_EPOCHS, beh, seed)
    vnet.eval()
    # residual per seat on this run's games (pairs kept together in train/holdout)
    off = len(base_rows)
    p, z, base = deck_parts(vnet, Xt[off:])
    rep = dict(games=dict(corpus=len(base_rows), own=len(own_rows)), seconds_value=round(time.time() - t0))
    res = {}
    pair_key = [(x['seed'], x['side']) for x in own_rows]
    hold_pairs = {k for k in set(pair_key) if random.Random(f'{seed}|{k}').random() < .15}
    for s in SIDES:
        d = dim(s)
        idx = [i for i, x in enumerate(own_rows) if x['side'] == s]
        th = torch.tensor([own_rows[i]['theta'][s] for i in idx], dtype=torch.float32) if idx else torch.zeros(0, d)
        ys = yt[off:][idx] if idx else torch.zeros(0, dtype=torch.long)
        hold = torch.tensor([pair_key[i] in hold_pairs for i in idx], dtype=torch.bool) if idx else torch.zeros(0, dtype=torch.bool)
        ps, zs, bs = p[idx], z[idx], base[idx]
        net = residual(p.shape[1], d, s, 'lin')
        opt = torch.optim.AdamW(net.parameters(), lr=1e-2, weight_decay=1e-2)
        tr = ~hold
        val = torch.tensor([random.Random(f'v{seed}|{pair_key[i]}').random() < .2 for i in idx], dtype=torch.bool) & tr if idx else tr
        fit_ = tr & ~val
        lossf = torch.nn.CrossEntropyLoss()
        best, best_state, best_ep = float('inf'), {k: v.clone() for k, v in net.state_dict().items()}, 0
        for ep in range(EPOCHS if len(idx) else 0):
            out = bs[fit_] + net(torch.cat([ps[fit_], zs[fit_], th[fit_]], 1))
            loss = lossf(out, ys[fit_])
            opt.zero_grad();loss.backward();opt.step()
            with torch.no_grad():
                vl = float(lossf(bs[val] + net(torch.cat([ps[val], zs[val], th[val]], 1)), ys[val])) if val.any() else 0.
            if vl < best - 1e-5:best, best_state, best_ep = vl, {k: v.clone() for k, v in net.state_dict().items()}, ep + 1
        net.load_state_dict(best_state);net.eval()
        with torch.no_grad():
            m = dict(rows=len(idx), holdout=int(hold.sum()), best_epoch=best_ep if len(idx) else 0)
            if hold.any():
                m['holdout_base'] = float(lossf(bs[hold], ys[hold]))
                m['holdout_res'] = float(lossf(bs[hold] + net(torch.cat([ps[hold], zs[hold], th[hold]], 1)), ys[hold]))
            if tr.any():
                m['train_base'] = float(lossf(bs[tr], ys[tr]))
                m['train_res'] = float(lossf(bs[tr] + net(torch.cat([ps[tr], zs[tr], th[tr]], 1)), ys[tr]))
            # antithetic pairs whose results differ: does the residual rank the winning arm higher?
            by = {}
            for k, i in enumerate(idx):by.setdefault(pair_key[i], {})[own_rows[i]['sign']] = k
            agree = tot = hagree = htot = 0
            for key, arms in by.items():
                if len(arms) < 2:continue
                a, b = arms[0], arms[1]
                ra, rb = (1 if ys[a] == (0 if s == 'plant' else 2) else -1 if ys[a] == (2 if s == 'plant' else 0) else 0), \
                         (1 if ys[b] == (0 if s == 'plant' else 2) else -1 if ys[b] == (2 if s == 'plant' else 0) else 0)
                if ra == rb:continue
                ma = margin(bs[a:a + 1] + net(torch.cat([ps[a:a + 1], zs[a:a + 1], th[a:a + 1]], 1)), s)
                mb = margin(bs[b:b + 1] + net(torch.cat([ps[b:b + 1], zs[b:b + 1], th[b:b + 1]], 1)), s)
                ok = int((ma > mb).item() == (ra > rb));tot += 1;agree += ok
                if key in hold_pairs:htot += 1;hagree += ok
            m['split_pairs'] = tot;m['split_agree'] = agree;m['split_hold'] = [hagree, htot]
        # policy over this run's decks of seat s (or all own decks)
        if len(idx):
            opt_th = optimise(net, ps, zs, bs, s, d, lam=shrink(len(idx)))
            with torch.no_grad():
                gain = (margin(bs + net(torch.cat([ps, zs, opt_th], 1)), s) - margin(bs + net(torch.cat([ps, zs, torch.zeros_like(opt_th)], 1)), s))
            m['theta_mean'] = opt_th.mean(0).reshape(PHASES, -1).round(decimals=3).tolist();m['theta_abs'] = float(opt_th.abs().mean())
            m['pred_gain'] = float(gain.mean())
        rep[s] = m;res[s] = net.state_dict()
        log(s, m)
    torch.save(dict(arch='lin', keys=keys, Arow=Arow, vnet=vnet.state_dict(), emb=p.shape[1], res=res, meta=dict(knobs=knobs(), rows={s: rep[s]['rows'] for s in SIDES})), out_path)
    rep['seconds'] = round(time.time() - t0)
    return rep


def refit(folder):
    if FIXED:
        import shutil
        shutil.copyfile(FIXED, folder / 'candidate-plan.json')
        e.save(folder / 'refit.json', dict(round=u.round_index(folder), candidate=sha(folder / 'candidate-plan.json'), fixed=FIXED))
        return
    base, own = all_rows(folder)
    r = u.round_index(folder)
    rep = fit(base, own, folder / 'candidate-plan.pt', seed=r, log=lambda *a: print(*a, flush=True))
    e.save(folder / 'refit.json', dict(round=r, candidate=sha(folder / 'candidate-plan.pt'), sigma=SIGMA, lam=LAMBDA, **rep))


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
    assert sha(EXE) == e.read(MANIFEST)['event_match']
    folder = workdir.parent
    global REC
    REC = folder / 'receipts';REC.mkdir(exist_ok=True);u.REC = REC;dv.REC = REC
    if phase == 'collect':collect(workdir, folder)
    elif phase == 'refit':refit(folder)
    else:blind(workdir, folder)
