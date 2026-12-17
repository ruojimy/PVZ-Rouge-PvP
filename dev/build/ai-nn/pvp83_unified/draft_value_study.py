"""Full-layer draft-head training from a deck-value model (PvP82 r3, 胜率模式 7+7, 家院, native ranked rules).

Supervisor study module (PVP80_STUDY_MODULE=draft_value_study, pvp80_r1/night_until_ten.py). Each round:
  collect  DV_COLLECT new diverse drafts (exploration x~U(DV_EXPLORE_LO,HI) uniform-legal steps, other steps
           top8 of the latest candidate head), shipped battle AI on both seats, 600 s -> corpus grows on-policy
  refit    1) value net P(plant win / timeout / zombie win | both final decks) on the whole corpus
              (draft-diverse-20261208 + this run's collects), deckvalue_attr.Net with id + catalog attributes
           2) every non-builtin pick decision of the corpus: candidates of the pick's owner/category not banned,
              not already held; Q(a) = V_side(final deck - chosen + a) (win - loss, other decks fixed)
              target  pi*(a) ~ pi_shipped(a) * exp(Q(a)/TAU); bans: target = shipped distribution (keep)
           3) the whole shipped draft head (card rows, context, score, output; both seats) is trained from
              its shipped weights on those targets, L2 pull to shipped; 10% of games held out for metrics
  blind    DV_BLIND pairs per seat: focal seat drafts with the candidate (arm 1) or shipped head (arm 0),
           the other seat always shipped head; 'coupled' Gumbel sampling so both arms share every random draw;
           both games shipped battle AI, 600 s regular result.
"""
from pathlib import Path
from collections import Counter
from copy import deepcopy
import glob
import gzip
import json
import os
import random
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import unified_study as u  # noqa: E402
from unified_study import e, SIDES, sha  # noqa: E402
import numpy as np  # noqa: E402

STUDY = u.STUDY
CORPUS = [Path(p) for p in os.environ.get('DV_CORPUS', str(STUDY / 'draft-diverse-20261208')).split(';') if p]
CATALOG = Path(os.environ.get('DV_CATALOG', str(STUDY.parent.parent / 'ai-pvp82-r2/unified/draft-corpus/catalog.json')))
N_COLLECT = int(os.environ.get('DV_COLLECT', '24'))
N_BLIND = int(os.environ.get('DV_BLIND', '16'))
LO = float(os.environ.get('DV_EXPLORE_LO', '.1'))
HI = float(os.environ.get('DV_EXPLORE_HI', '.4'))
TAUS = [float(x) for x in os.environ.get('DV_TAUS', '.05,.15').split(',')]
TAU = TAUS[0]
L2 = float(os.environ.get('DV_L2', '1e-3'))
EPOCHS = int(os.environ.get('DV_EPOCHS', '6'))
VALUE_EPOCHS = int(os.environ.get('DV_VALUE_EPOCHS', '40'))
LIMIT = 600
FROZEN = os.environ.get('DV_FROZEN', '')   # frozen gate: refit copies this head, no training
BOTH = os.environ.get('DV_BOTH', '') == '1'  # extra panel: both seats candidate vs both shipped
ANCHOR = os.environ.get('DV_ANCHOR', '')      # iteration 2: this head replaces the shipped head as prior, opponent and blind arm 0
CORPUS_BLIND = os.environ.get('DV_CORPUS_BLIND', '') == '1'   # also learn from the corpus runs' blind games
BAN_Q = os.environ.get('DV_BAN_Q', '') == '1'
BLIND_DRAFT = os.environ.get('DV_BLIND_DRAFT', 'coupled')  # 'greedy' = the in-game AI (argmax of the native shortlist); 'focal' = focal seat greedy, other seat coupled ('both' panel coupled)  # ban targets from Q (enemy final deck - banned candidate + actual ban)
# iteration 3: battles run the build-plan simulator with BP_BASE plan offsets (r4: plant fixed theta)
PLAN = os.environ.get('DV_PLAN', '') == '1'
# Q = win - loss - T_PENALTY * P(timeout) for the deciding seat (timeouts count as a partial loss for both)
T_PENALTY = float(os.environ.get('DV_T_PENALTY', '0'))
BLIND_SIDES = tuple(os.environ.get('DV_BLIND_SIDES', 'plant,zombie').split(','))
WEIGHTS = [.29, .20, .15, .12, .09, .07, .05, .03]
D = REC = None
SEEDS = {'collect': 991000000, 'blind': 993000000}
BLIND_STYLE = ANCHOR_DRIFT = PARENT = None
_SCORER = None


# ------------------------------------------------------------------ heads
def scorer():
    global _SCORER
    if _SCORER is None:
        from gpu_draft import DraftScorer
        _SCORER = DraftScorer()
    return _SCORER


def load(path):
    return Path(path), e.games.prepare.load_heads(Path(path))


_ANCHOR = None


def anchor():
    global _ANCHOR
    if not ANCHOR:return e.BASE
    if _ANCHOR is None:_ANCHOR = load(ANCHOR)
    return _ANCHOR


def latest_candidate(folder):
    done = [f / 'candidate-draft.json' for f in sorted(folder.parent.glob('round-*')) if f.name < folder.name and (f / 'candidate-draft.json').exists()]
    return done[-1] if done else None


def offers(heads, a):
    keys, ids, owners = heads[1:]
    target = a.get('target', a['category']);ban = a['kind'] == 'ban'
    return [k for k, o in zip(keys, owners) if o == target and (not ban or (a['category'] == 'secret') == k.startswith(('secret:', 'zsecret:')))]


def coupled_pick(seed, step, top, scores):
    return e.draft_api.coupled_pick(seed, step, top, scores)


def draft(seed, policy, style, explore=0.):
    """policy: side -> (bundle_path, heads). style 'explore' (uniform-legal with prob explore, else top8) or 'coupled'."""
    from build_fast_room import EXE as ROOM
    jd = e.draft_api;sc_ = scorer()
    env = {**os.environ, 'PVZ_RANKED_FAST_HEADS': str(e.BASE[0])}
    rng = random.Random(seed)
    with jd.games.native_popen([ROOM], cwd=jd.RELEASE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as room:
        def ask(op, **args):
            room.stdin.write(json.dumps(dict(op=op, **args), ensure_ascii=False).encode() + b'\n');room.stdin.flush()
            line = room.stdout.readline()
            if not line:raise RuntimeError(room.stderr.read().decode('utf8', 'replace'))
            ans = json.loads(line)
            if isinstance(ans, dict) and 'error' in ans:raise RuntimeError(ans['error'])
            return ans
        try:
            st = ask('start', seed=seed, map='家院', night=False, weather='clear');trace = []
            while (a := st['action']) is not None:
                side = a['side'];ban = a['kind'] == 'ban';bundle, heads = policy[side]
                sty = dict(t.split(':') for t in style.split(',')).get(side, 'coupled') if ':' in style else style  # 'plant:greedy,zombie:coupled'
                opts = sc_.options(ask, bundle, heads, st, a, len(WEIGHTS), [])
                top = opts['top'];first = top[0];how = sty
                if sty == 'greedy':
                    key = first
                elif sty == 'coupled':
                    key = coupled_pick(seed, len(trace), top, opts.get('scores') or [-float(r) for r in range(len(top))])
                elif rng.random() < explore:
                    cand = offers(heads, a)
                    legal = ask('legal', keys=cand, count=len(cand)) if cand else []
                    pool = list(legal) + ([None] if ban and None in top else [])
                    key = pool[rng.randrange(len(pool))] if pool else first;how = 'uniform'
                else:
                    level = np.cumsum(WEIGHTS[:len(top)]);x = rng.random() * level[-1]
                    key = top[int(np.searchsorted(level, x, side='right'))];how = 'top8'
                trace.append(dict(side=side, kind=a['kind'], stage=a['stage'], first=first, rank=top.index(key) + 1 if key in top else None,
                                  card=key, how=how))
                st = ask('act', key=key)
            rules = st['rules'];hist = st['history']
            assert rules['build'] == jd.VERSION and rules['ranked'] and not rules['extra_slot'] and rules['plant_slots'] == rules['zombie_slots'] == 7
            if st.get('battle_error'):return None, st['battle_error']
            assert len(hist) == 30 and all(r['card'] == trace[i]['card'] for i, r in enumerate(hist))
            return dict(seed=seed, map='家院', weather='clear', night=False, rules=rules, decks=st['decks'], bans=st['bans'],
                        draft_history=hist, sampling=trace), None
        finally:room.stdin.close()


def opening(seed, policy, style, explore=0.):
    rejected = []
    for offset in range(12):
        s = seed + 1000000 * offset
        sc, err = draft(s, policy, style, explore)
        if not err:return sc, rejected
        rejected.append([s, str(err)[:200]])
    raise ValueError((seed, rejected))


def play(sc):
    if PLAN:
        import battle_plan_study as bp
        g = bp.play(sc, {})
        return {k: g[k] for k in ('regular', 'extended', 'end', 'hp', 'digest')}
    with e.games.corpus(sc) as p:
        g = u.game(p, sc, None, '', LIMIT)
    return {k: g[k] for k in ('regular', 'extended', 'end', 'hp', 'digest')}


# ------------------------------------------------------------------ phases
def collect(workdir, folder):
    pool = u.pool_setup(workdir, 'collect');r = u.round_index(folder)
    cand = latest_candidate(folder)
    pol = load(cand) if cand else anchor()
    policy = {s: pol for s in SIDES}

    def run(j):
        label = f'collect-{j:03}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        seed = SEEDS['collect'] + r * 1000 + j
        explore = random.Random(seed ^ 0x5EED).uniform(LO, HI)
        sc, rejected = opening(seed, policy, 'explore', explore)
        row = dict(label=label, seed=sc['seed'], explore=explore, policy=str(pol[0].name), decks=sc['decks'], bans=sc['bans'],
                   history=sc['draft_history'], sampling=sc['sampling'])
        try:row['game'] = play(sc)
        except Exception as exc:row['error'] = str(exc)[-600:]
        e.write_receipt(receipt, row)
        return row

    rows = pool.collect(run, [(j,) for j in range(N_COLLECT)], 8) if N_COLLECT else []
    e.write_receipt(folder / 'collect.gz', sorted(rows, key=lambda x: x['label']))


def blind(workdir, folder):
    pool = u.pool_setup(workdir, 'blind');r = u.round_index(folder)
    cand = load(folder / 'candidate-draft.json')

    def run(side, i, arm):
        label = f'blind-{side}-{i}-{arm}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        seed = SEEDS['blind'] + r * 1000 + (2 if side == 'both' else SIDES.index(side)) * 100 + i
        policy = {s: (cand if ((s == side or side == 'both') and arm == 1) else anchor()) for s in SIDES}
        style = BLIND_DRAFT
        if style == 'focal':style = 'coupled' if side == 'both' else f'{side}:greedy'  # seats not named draft coupled
        sc, rejected = opening(seed, policy, style)
        row = dict(label=label, side=side, i=i, arm=arm, seed=sc['seed'], decks=sc['decks'], bans=sc['bans'], history=sc['draft_history'])
        try:row['game'] = play(sc)
        except Exception as exc:row['error'] = str(exc)[-600:]
        e.write_receipt(receipt, row)
        return row

    jobs = [(s, i, a) for s in BLIND_SIDES + (('both',) if BOTH else ()) for i in range(N_BLIND) for a in (0, 1)]
    rows = pool.collect(run, jobs, int(os.environ.get('PVP80_LANES', '8')))
    e.write_receipt(folder / 'blind.gz', sorted(rows, key=lambda x: x['label']))


def round_result(folder):
    rows = e.get(folder / 'blind.gz');ref = e.read(folder / 'refit.json')
    pairs = {}
    for x in rows:pairs.setdefault((x['side'], x['i']), {})[x['arm']] = x
    panels = {}
    for side in SIDES:
        ps = [p for (s, _), p in pairs.items() if s == side and 0 in p and 1 in p and 'game' in p[0] and 'game' in p[1] and p[0]['seed'] == p[1]['seed']]
        win = lambda x: x['game']['regular'] == side
        panels[side] = dict(pairs=len(ps), shipped=sum(win(p[0]) for p in ps), candidate=sum(win(p[1]) for p in ps),
                            candidate_only=sum(win(p[1]) and not win(p[0]) for p in ps), shipped_only=sum(win(p[0]) and not win(p[1]) for p in ps),
                            same_deck=sum(p[0]['decks'] == p[1]['decks'] for p in ps),
                            timeouts=[sum(p[a]['game']['regular'] == 'T' for p in ps) for a in (0, 1)])
    ps = [p for (s, _), p in pairs.items() if s == 'both' and 0 in p and 1 in p and 'game' in p[0] and 'game' in p[1]]
    if ps:
        res = lambda a, k: sum(p[a]['game']['regular'] == k for p in ps)
        panels['both'] = dict(pairs=len(ps), shipped={k: res(0, k) for k in ('plant', 'zombie', 'T')},
                              candidate={k: res(1, k) for k in ('plant', 'zombie', 'T')})
    e.save(folder / 'result.json', dict(at=e.timestamp(), round=u.round_index(folder), blind=panels,
                                        refit={k: v for k, v in ref.items() if k != 'history'}))


# ------------------------------------------------------------------ learning
def corpus_rows(folder=None):
    files = [f for c in CORPUS for f in sorted(c.glob('round-*/collect.gz'))]
    if CORPUS_BLIND:files += [f for c in CORPUS for f in sorted(c.glob('round-*/blind.gz'))]
    if folder is not None:files += [f for f in sorted(folder.parent.glob('round-*/collect.gz')) if f.parent.name <= folder.name]
    return [x for f in files for x in json.loads(gzip.decompress(f.read_bytes())) if 'game' in x]


def fit(rows, base_path, out_path, seed=0, log=print, tau=None):
    global TAU
    TAU = TAUS[0] if tau is None else tau
    import torch
    import deckvalue_attr as dva
    torch.set_num_threads(int(os.environ.get('DV_THREADS', '1')))
    t0 = time.time()
    base = json.loads(Path(base_path).read_text(encoding='utf8'))
    keys, owners = base['keys'], base['sides'];ids = {k: i for i, k in enumerate(keys)};n = len(keys)
    cat = json.loads(CATALOG.read_text(encoding='utf8'))['cards']
    cards = {k: cat[k] for k in keys if k in cat}
    akeys, cols, A, beh = dva.attributes(cards)
    # attribute rows in head-key order (cards missing from the catalog get zeros)
    Arow = np.zeros((n, A.shape[1]), np.float32);ai = {k: i for i, k in enumerate(akeys)}
    for k in keys:
        if k in ai:Arow[ids[k]] = A[ai[k]]
    y = np.asarray([0 if x['game']['regular'] == 'plant' else 2 if x['game']['regular'] == 'zombie' else 1 for x in rows])
    X = np.zeros((len(rows), 2, n), np.float32)
    for i, x in enumerate(rows):
        for j, s in enumerate(SIDES):
            for k in x['decks'][s]:X[i, j, ids[k]] = 1.
    rng = np.random.default_rng(seed)
    hold = rng.random(len(rows)) < .1;inner = rng.random(len(rows)) < .1
    tr = ~hold & ~inner
    Xt = torch.tensor(X);yt = torch.tensor(y)
    vnet = dva.train(dva.Net(Arow, n, True, True), Xt[tr], yt[tr], Xt[inner & ~hold], yt[inner & ~hold], VALUE_EPOCHS, beh, seed)
    freq = np.bincount(y[~hold], minlength=3) / (~hold).sum()
    value = dict(holdout_logloss=float(dva.logloss(vnet, Xt[hold], yt[hold])), constant=float(-np.log(freq[y[hold]]).mean()),
                 games=len(rows), seconds=round(time.time() - t0))
    log('value', value)
    # refit the value net on all non-holdout games for Q (holdout kept out for the head metrics)
    vnet.eval()
    with torch.no_grad():
        c = torch.cat([vnet.attr, vnet.embed], 1)
        H = [vnet.card[j](c) for j in range(2)]          # per-seat card hidden rows (n, 64)

        def V(Sp, Sz):                                    # deck sums -> P(plant, T, zombie)
            p, z = vnet.deck[0](Sp), vnet.deck[1](Sz)
            return torch.softmax(vnet.head(torch.cat([p, z, p * z], 1)), -1)

    # ---------------- decisions
    head0 = {s: {k: torch.tensor(np.asarray(v, np.float32)) for k, v in (('cards', base[s]['cards']),
             ('cw', base[s]['context']['weights']), ('cb', base[s]['context']['bias']), ('sw', base[s]['score']['weights']),
             ('sb', base[s]['score']['bias']), ('ow', base[s]['output']['weights']), ('ob', base[s]['output']['bias']))} for s in SIDES}
    dec = {s: [] for s in SIDES};fin_all = []
    for gi, x in enumerate(rows):
        decks = {s: [] for s in SIDES};bans = []
        fin = {s: [ids[k] for k in x['decks'][s]] for s in SIDES};fin_all.append(fin)
        for t, step in enumerate(x['history']):
            side = step['side'];ban = step['kind'] == 'ban';enemy = 'zombie' if side == 'plant' else 'plant'
            target = enemy if ban else side
            if not step.get('automatic') and (step['card'] is not None or ban):
                secret = step['category'] == 'secret'
                gone = set(bans) | set(decks[target])
                cand = [ids[k] for k in keys if owners[ids[k]] == target and k not in gone and k.startswith(('secret:', 'zsecret:')) == secret]
                ch = n if step['card'] is None else ids[step['card']]
                if not ban:
                    later = set(fin[side]) - {ch}
                    cand = [a for a in cand if a not in later]
                if ban:cand = cand + [n]
                if ch in cand and len(cand) > 1:
                    flags = [float(step['stage'] == k) for k in ('opening_ban', 'opening_pick', 'second_ban', 'final_pick')] + \
                            [float(not ban), float(ban), float(side == 'plant'), float(side == 'zombie'),
                             len(decks[side]) / 7, len(decks[enemy]) / 7, len(bans) / 16]
                    own_b = [ids[k] for k in bans if owners[ids[k]] == side];en_b = [ids[k] for k in bans if owners[ids[k]] != side]
                    dec[side].append(dict(g=gi, ban=ban, own=[ids[k] for k in decks[side]], en=[ids[k] for k in decks[enemy]],
                                          ob=own_b, eb=en_b, flags=flags, cand=cand, ch=ch))
            if step['card'] is not None:
                (bans if ban else decks[side]).append(step['card'])
    log('decisions', {s: len(v) for s, v in dec.items()})

    def batch(ds):
        B = len(ds);C = max(len(d['cand']) for d in ds)
        M = torch.zeros(4, B, n + 1)
        for b, d in enumerate(ds):
            for g, key in enumerate(('own', 'en', 'ob', 'eb')):
                for i in d[key]:M[g, b, i] += 1.
        cand = torch.full((B, C), n, dtype=torch.long);mask = torch.zeros(B, C, dtype=torch.bool)
        for b, d in enumerate(ds):cand[b, :len(d['cand'])] = torch.tensor(d['cand']);mask[b, :len(d['cand'])] = True
        return M, torch.tensor([d['flags'] for d in ds]), cand, mask

    def forward(h, M, F, cand):
        pools = torch.einsum('gbn,nd->bgd', M, h['cards']).reshape(M.shape[1], -1)
        z = torch.cat([pools, F], 1) @ h['cw'].T + h['cb'];ctx = torch.nn.functional.gelu(z)
        hid = (ctx @ h['sw'][:, :96].T + h['sb'])[:, None, :] + (h['cards'] @ h['sw'][:, 96:].T)[cand]
        return torch.nn.functional.gelu(hid) @ h['ow'][0] + h['ob'][0]

    # Q targets for picks (value of swapping the chosen card for each candidate in the final deck)
    with torch.no_grad():
        Sfin = {s: torch.tensor(X[:, j]) @ H[j] for j, s in enumerate(SIDES)}
        for s in SIDES:
            j = SIDES.index(s);other = 1 - j;sign = 1. if s == 'plant' else -1.
            for d in dec[s]:
                if d['ban']:continue
                cand = torch.tensor(d['cand']);g = d['g']
                S = Sfin[s][g][None, :] - H[j][d['ch']][None, :] + H[j][cand]
                So = Sfin[SIDES[other]][g][None, :].expand(len(cand), -1)
                P = V(S, So) if s == 'plant' else V(So, S)
                q = sign * (P[:, 0] - P[:, 2]) - T_PENALTY * P[:, 1]
                d['q'] = q.numpy()
            if BAN_Q:
                # ban a instead of the actual ban ch: if a ended in the enemy deck, the enemy holds ch in its place
                for d in dec[s]:
                    if not d['ban'] or d['ch'] >= n:continue
                    g = d['g'];E = set(fin_all[g][SIDES[other]]);ch = d['ch']
                    cand = torch.tensor(d['cand']);hit = torch.tensor([a < n and a in E for a in d['cand']])
                    Se = Sfin[SIDES[other]][g][None, :].expand(len(cand), -1).clone()
                    safe = cand.clamp(max=n - 1)
                    Se[hit] = Se[hit] - H[other][safe[hit]] + H[other][ch][None, :]
                    Sw = Sfin[s][g][None, :].expand(len(cand), -1)
                    P = V(Sw, Se) if s == 'plant' else V(Se, Sw)
                    d['q'] = (sign * (P[:, 0] - P[:, 2]) - T_PENALTY * P[:, 1]).numpy()
    # ---------------- train the head (both seats, all layers)
    gid_hold = set(np.nonzero(hold)[0].tolist())
    params = {s: {k: v.clone().requires_grad_(True) for k, v in head0[s].items()} for s in SIDES}
    report = dict(value=value, tau=TAU, l2=L2, epochs=EPOCHS, t_penalty=T_PENALTY, plan=PLAN)
    for s in SIDES:
        tr_d = [d for d in dec[s] if d['g'] not in gid_hold];ho_d = [d for d in dec[s] if d['g'] in gid_hold]
        # shipped distributions (targets for bans, prior for picks)
        with torch.no_grad():
            for part in (tr_d, ho_d):
                for b0 in range(0, len(part), 512):
                    ds = part[b0:b0 + 512];M, F, cand, mask = batch(ds)
                    lg = forward(head0[s], M, F, cand).masked_fill(~mask, -1e9)
                    for b, d in enumerate(ds):d['l0'] = lg[b, :len(d['cand'])].numpy()
        for d in tr_d + ho_d:
            t = d['l0'] + (d['q'] / TAU if 'q' in d else 0.)
            t = np.exp(t - t.max());d['t'] = t / t.sum()
        opt = torch.optim.Adam(params[s].values(), lr=3e-4)
        rngs = np.random.default_rng(seed + 7)
        for ep in range(EPOCHS):
            order = rngs.permutation(len(tr_d));tot = 0.
            for b0 in range(0, len(order), 256):
                ds = [tr_d[i] for i in order[b0:b0 + 256]];M, F, cand, mask = batch(ds)
                lg = forward(params[s], M, F, cand).masked_fill(~mask, -1e9)
                T = torch.zeros_like(lg)
                for b, d in enumerate(ds):T[b, :len(d['cand'])] = torch.tensor(d['t'])
                loss = -(T * torch.log_softmax(lg, -1)).sum(-1).mean()
                reg = sum(((params[s][k] - head0[s][k]) ** 2).sum() for k in params[s])
                (loss + L2 * reg).backward();opt.step();opt.zero_grad();tot += loss.item() * len(ds)
            log(s, 'epoch', ep, round(tot / len(order), 4), round(time.time() - t0))
        # metrics on held-out games (picks): expected Q under top8-like policy proxies
        with torch.no_grad():
            top1 = Counter();m = dict(picks=0, q_ship_top1=0., q_cand_top1=0., q_ship_soft=0., q_cand_soft=0., agree=0, q_best=0.)
            picks = [d for d in ho_d if not d['ban']]
            for b0 in range(0, len(picks), 512):
                ds = picks[b0:b0 + 512];M, F, cand, mask = batch(ds)
                lg = forward(params[s], M, F, cand).masked_fill(~mask, -1e9)
                for b, d in enumerate(ds):
                    l1 = lg[b, :len(d['cand'])].numpy();l0 = d['l0'];q = d['q']
                    p0 = np.exp(l0 - l0.max());p0 /= p0.sum();p1 = np.exp(l1 - l1.max());p1 /= p1.sum()
                    m['picks'] += 1;m['q_ship_top1'] += q[l0.argmax()];m['q_cand_top1'] += q[l1.argmax()]
                    m['q_ship_soft'] += float(p0 @ q);m['q_cand_soft'] += float(p1 @ q);m['agree'] += int(l0.argmax() == l1.argmax())
                    m['q_best'] += float(q.max());top1[keys[d['cand'][int(l1.argmax())]] if d['cand'][int(l1.argmax())] < n else None] += 1
            report[s] = {k: (float(v) / max(1, m['picks']) if k != 'picks' else v) for k, v in m.items()}
            report[s]['train_decisions'] = len(tr_d);report[s]['top1_cards'] = top1.most_common(8)
            bq = [d for d in ho_d if 'q' in d and d['ban']]
            if bq:
                b = dict(bans=len(bq), q_ship_top1=0., q_cand_top1=0., agree=0, q_best=0.);btop = Counter()
                for b0 in range(0, len(bq), 512):
                    ds = bq[b0:b0 + 512];M, F, cand, mask = batch(ds)
                    lg = forward(params[s], M, F, cand).masked_fill(~mask, -1e9)
                    for j, d in enumerate(ds):
                        l1 = lg[j, :len(d['cand'])].numpy();l0 = d['l0'];q = d['q']
                        b['q_ship_top1'] += q[l0.argmax()];b['q_cand_top1'] += q[l1.argmax()];b['agree'] += int(l0.argmax() == l1.argmax())
                        b['q_best'] += float(q.max());a1 = d['cand'][int(l1.argmax())];btop[keys[a1] if a1 < n else None] += 1
                report[s]['ban'] = {k: (float(v) / len(bq) if k != 'bans' else v) for k, v in b.items()}
                report[s]['ban']['top1_cards'] = btop.most_common(6)
        log(s, report[s])
    out = deepcopy(base)
    for s in SIDES:
        p = {k: v.detach().numpy().astype(np.float64) for k, v in params[s].items()}
        out[s]['cards'] = p['cards'].tolist()
        out[s]['context'] = dict(weights=p['cw'].tolist(), bias=p['cb'].tolist())
        out[s]['score'] = dict(weights=p['sw'].tolist(), bias=p['sb'].tolist())
        out[s]['output'] = dict(weights=p['ow'].tolist(), bias=p['ob'].tolist())
    out['revision'] = 'draft-value-' + Path(out_path).parent.name
    Path(out_path).write_text(json.dumps(out, ensure_ascii=False), encoding='utf8')
    report['seconds'] = round(time.time() - t0)
    return report


def refit(folder):
    if FROZEN:
        import shutil
        shutil.copyfile(FROZEN, folder / 'candidate-draft.json')
        e.save(folder / 'refit.json', dict(round=u.round_index(folder), candidate=sha(folder / 'candidate-draft.json'), frozen=FROZEN))
        return
    rows = corpus_rows(folder)
    r = u.round_index(folder)
    rep = fit(rows, anchor()[0], folder / 'candidate-draft.json', seed=r, log=lambda *a: print(*a, flush=True), tau=TAUS[r % len(TAUS)])
    e.save(folder / 'refit.json', dict(round=u.round_index(folder), candidate=sha(folder / 'candidate-draft.json'), **rep))


def worker(phase, workdir, *, count=4, rotation=None, fresh_files=None, revision=None, on_budget=None):
    import cool_pool as pool
    from native_budget import NativeBudget
    from build_fast_room import EXE as ROOM
    cfg = e.read(workdir / 'limits.json')
    pool.restrict_worker(cfg)
    e.WORK = workdir / 'scratch'
    programs = [e.BIN / (n + '.exe') for n in ('event_match', 'reference_match', 'native_cold_export', 'ranked_draft_room')]
    extra = []
    if PLAN:
        import battle_plan_study as bp
        extra = [bp.EXE]
    e.NATIVE_BUDGET = NativeBudget(cfg, [*programs, ROOM, u.EXE, *extra])
    if on_budget is not None:on_budget(e.NATIVE_BUDGET)
    e.games.native_popen = e.NATIVE_BUDGET.popen;e.games.native_run = e.NATIVE_BUDGET.run
    e.prepare()
    assert sha(u.EXE) == e.read(e.OUT / 'build-unified.json')['event_match']
    folder = workdir.parent
    global REC
    REC = folder / 'receipts';REC.mkdir(exist_ok=True);u.REC = REC
    if phase == 'collect':collect(workdir, folder)
    elif phase == 'refit':refit(folder)
    else:blind(workdir, folder)
