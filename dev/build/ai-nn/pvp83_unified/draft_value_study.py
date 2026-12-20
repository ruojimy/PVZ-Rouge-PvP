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
PICK_SECRETS = os.environ.get('DV_PICK_SECRETS', '') == '1'
SECRET_WITHIN_CAT = os.environ.get('DV_SECRET_WITHIN_CAT', '') == '1'
UPDATE_PRIOR = os.environ.get('DV_UPDATE_PRIOR', '') == '1'
FULL_COVERAGE = os.environ.get('DV_FULL_COVERAGE', '') == '1'
EXTRA_COVERAGE_FILE = os.environ.get('DV_EXTRA_COVERAGE_FILE', '')
DEVICE_CFG = os.environ.get('DV_DEVICE', 'auto')
BATCH_SIZE = int(os.environ.get('DV_BATCH', '256'))
BLIND_WEIGHT = float(os.environ.get('DV_BLIND_WEIGHT', '2.5'))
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
                opts = sc_.options(ask, bundle, heads, st, a, len(WEIGHTS), [], allow_native_fallback=(str(bundle) == str(e.BASE[0])))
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

    rows = pool.collect(run, [(j,) for j in range(N_COLLECT)], int(os.environ.get('PVP80_LANES', '8'))) if N_COLLECT else []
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
def corpus_rows(folder=None, with_weights=False):
    files = [(f, 1.0) for c in CORPUS for f in sorted(c.glob('round-*/collect.gz'))]
    if CORPUS_BLIND:
        files += [(f, BLIND_WEIGHT) for c in CORPUS for f in sorted(c.glob('round-*/blind.gz'))]
    if folder is not None:
        files += [(f, 1.0) for f in sorted(folder.parent.glob('round-*/collect.gz')) if f.parent.name <= folder.name]
        if CORPUS_BLIND:
            files += [(f, BLIND_WEIGHT) for f in sorted(folder.parent.glob('round-*/blind.gz')) if f.parent.name < folder.name]
    rows, weights = [], []
    for f, w in files:
        for x in json.loads(gzip.decompress(f.read_bytes())):
            if 'game' in x:
                rows.append(x)
                weights.append(w)
    if with_weights:
        return rows, np.asarray(weights, dtype=np.float32)
    return rows


def _cuda_refit_lock(use_cuda):
    import contextlib, msvcrt
    @contextlib.contextmanager
    def _cm():
        if not use_cuda:
            yield
            return
        lp = STUDY / 'cuda-refit.lock'
        lp.parent.mkdir(parents=True, exist_ok=True)
        f = lp.open('a+b')
        try:
            while True:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.5)
            yield
        finally:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            f.close()
    return _cm()


def fit(rows, base_path, out_path, seed=0, log=print, tau=None, _already_locked=False, row_weights=None):
    global TAU
    TAU = TAUS[0] if tau is None else tau
    import torch
    import deckvalue_attr as dva
    torch.set_num_threads(int(os.environ.get('DV_THREADS', '1')))
    dev = torch.device('cuda' if (DEVICE_CFG == 'auto' and torch.cuda.is_available()) else ('cpu' if DEVICE_CFG == 'auto' else DEVICE_CFG))
    with _cuda_refit_lock(dev.type == 'cuda' and not _already_locked):
        return _fit_locked(rows, base_path, out_path, seed=seed, log=log, dev=dev, torch=torch, dva=dva, row_weights=row_weights)


def _fit_locked(rows, base_path, out_path, seed, log, dev, torch, dva, row_weights=None):
    t0 = time.time()
    base = json.loads(Path(base_path).read_text(encoding='utf8'))
    keys, owners = base['keys'], base['sides']; ids = {k: i for i, k in enumerate(keys)}; n = len(keys)
    cat = json.loads(CATALOG.read_text(encoding='utf8'))['cards']
    cards = {k: cat[k] for k in keys if k in cat}
    akeys, cols, A, beh = dva.attributes(cards)
    # attribute rows in head-key order (cards missing from the catalog get zeros)
    Arow = np.zeros((n, A.shape[1]), np.float32); ai = {k: i for i, k in enumerate(akeys)}
    for k in keys:
        if k in ai: Arow[ids[k]] = A[ai[k]]
    y = np.asarray([0 if x['game']['regular'] == 'plant' else 2 if x['game']['regular'] == 'zombie' else 1 for x in rows])
    X = np.zeros((len(rows), 2, n), np.float32)
    for i, x in enumerate(rows):
        for j, s in enumerate(SIDES):
            for k in x['decks'][s]: X[i, j, ids[k]] = 1.
    rng = np.random.default_rng(seed)
    hold = rng.random(len(rows)) < .1; inner = rng.random(len(rows)) < .1
    tr = ~hold & ~inner
    rw = np.ones(len(rows), dtype=np.float32) if row_weights is None else np.asarray(row_weights, dtype=np.float32)
    Xt = torch.tensor(X, device=dev); yt = torch.tensor(y, dtype=torch.long, device=dev); wt = torch.tensor(rw, device=dev)
    vnet = dva.train(dva.Net(Arow, n, True, True), Xt[tr], yt[tr], Xt[inner & ~hold], yt[inner & ~hold], VALUE_EPOCHS, beh, seed,
                     device=dev, w=wt[tr], wv=wt[inner & ~hold])
    freq = np.bincount(y[~hold], minlength=3) / (~hold).sum()
    value = dict(holdout_logloss=float(dva.logloss(vnet, Xt[hold], yt[hold], w=wt[hold])), constant=float(-np.log(freq[y[hold]]).mean()),
                 games=len(rows), blind_weight=BLIND_WEIGHT, seconds=round(time.time() - t0), device=str(dev))
    log('value', value)
    # refit the value net on all non-holdout games for Q (holdout kept out for the head metrics)
    vnet.eval()
    with torch.no_grad():
        c = torch.cat([vnet.attr, vnet.embed], 1)
        H = [vnet.card[j](c) for j in range(2)]          # per-seat card hidden rows (n, 64) on dev

        def V(Sp, Sz):                                    # deck sums -> P(plant, T, zombie)
            p, z = vnet.deck[0](Sp), vnet.deck[1](Sz)
            return torch.softmax(vnet.head(torch.cat([p, z, p * z], 1)), -1)

    # ---------------- decisions
    head0 = {s: {k: torch.tensor(np.asarray(v, np.float32), device=dev) for k, v in (('cards', base[s]['cards']),
             ('cw', base[s]['context']['weights']), ('cb', base[s]['context']['bias']), ('sw', base[s]['score']['weights']),
             ('sb', base[s]['score']['bias']), ('ow', base[s]['output']['weights']), ('ob', base[s]['output']['bias']))} for s in SIDES}
    is_sec = [k.startswith(('secret:', 'zsecret:')) for k in keys]
    deps = [(cat.get(k) or {}).get('dependency') or '' for k in keys]
    is_sg = [
        (cat.get(k) or {}).get('side') == 'zombie'
        and (cat.get(k) or {}).get('behavior') == 'grave'
        and bool((cat.get(k) or {}).get('producer'))
        and (cat.get(k) or {}).get('selectable', True)
        and ((cat.get(k) or {}).get('cost', 999) <= 100)
        for k in keys
    ]
    dec = {s: [] for s in SIDES}; fin_all = []
    for gi, x in enumerate(rows):
        decks = {s: [] for s in SIDES}; bans = []
        fin = {s: [ids[k] for k in x['decks'][s]] for s in SIDES}; fin_all.append(fin)
        for t, step in enumerate(x['history']):
            side = step['side']; ban = step['kind'] == 'ban'; enemy = 'zombie' if side == 'plant' else 'plant'
            target = enemy if ban else side
            if not step.get('automatic') and (step['card'] is not None or ban):
                secret = step['category'] == 'secret'
                gone = set(bans) | set(decks[target])
                ch = n if step['card'] is None else ids[step['card']]
                if ban:
                    cand = [ki for ki, k in enumerate(keys) if owners[ki] == target and k not in gone and is_sec[ki] == secret]
                    cand.append(n)
                elif SECRET_WITHIN_CAT:
                    ch_sec = is_sec[ch]
                    later_keys = set(x['decks'][side]) - {step['card']}
                    must_sg = (side == 'zombie' and not ch_sec and not any(is_sg[ids[ok]] for ok in later_keys))
                    if any(((cat.get(ok) or {}).get('dependency') or '') == step['card'] for ok in later_keys):
                        cand = []
                    else:
                        cand = []
                        for ki, k in enumerate(keys):
                            if owners[ki] != target or k in gone or is_sec[ki] != ch_sec:
                                continue
                            if must_sg and not is_sg[ki]:
                                continue
                            if ki != ch:
                                if k in later_keys:
                                    continue
                                if ch_sec and deps[ki] and deps[ki] not in later_keys:
                                    continue
                            cand.append(ki)
                elif PICK_SECRETS:
                    later_keys = set(x['decks'][side]) - ({step['card']} if step['card'] is not None else set())
                    if any(((cat.get(ok) or {}).get('dependency') or '') == step['card'] for ok in later_keys):
                        cand = []
                    else:
                        cand = []
                        for ki, k in enumerate(keys):
                            if owners[ki] != target or k in gone:
                                continue
                            if ki != ch:
                                if k in later_keys:
                                    continue
                                if deps[ki] and deps[ki] not in later_keys:
                                    continue
                            cand.append(ki)
                else:
                    later = set(fin[side]) - {ch}
                    cand = [ki for ki, k in enumerate(keys) if owners[ki] == target and k not in gone and is_sec[ki] == secret and ki not in later]
                if ch in cand and len(cand) > 1:
                    flags = [float(step['stage'] == k) for k in ('opening_ban', 'opening_pick', 'second_ban', 'final_pick')] + \
                            [float(not ban), float(ban), float(side == 'plant'), float(side == 'zombie'),
                             len(decks[side]) / 7, len(decks[enemy]) / 7, len(bans) / 16]
                    own_b = [ids[k] for k in bans if owners[ids[k]] == side]; en_b = [ids[k] for k in bans if owners[ids[k]] != side]
                    dec[side].append(dict(g=gi, ban=ban, sec=(not ban and ch < n and is_sec[ch]), own=[ids[k] for k in decks[side]],
                                          en=[ids[k] for k in decks[enemy]], ob=own_b, eb=en_b, flags=flags, cand=cand, ch=ch))
            if step['card'] is not None:
                (bans if ban else decks[side]).append(step['card'])
    log('decisions', {s: len(v) for s, v in dec.items()})

    def pack(ds):
        N = len(ds)
        C = max((len(d['cand']) for d in ds), default=1)
        K = max(8, max((len(d[k]) for d in ds for k in ('own', 'en', 'ob', 'eb')), default=8))
        P = np.full((N, 4, K), n + 1, dtype=np.int16)
        F = np.empty((N, 11), dtype=np.float32)
        cand = np.full((N, C), n, dtype=np.int16)
        mask = np.zeros((N, C), dtype=np.bool_)
        for b, d in enumerate(ds):
            for g, key in enumerate(('own', 'en', 'ob', 'eb')):
                seq = d[key]
                if seq: P[b, g, :len(seq)] = seq
            F[b] = d['flags']
            cs = d['cand']
            cand[b, :len(cs)] = cs
            mask[b, :len(cs)] = True
        return torch.from_numpy(P), torch.from_numpy(F), torch.from_numpy(cand), torch.from_numpy(mask)

    def forward_packed(h, P, F, cand):
        cards_pad = torch.cat([h['cards'], h['cards'].new_zeros(1, h['cards'].shape[1])], 0)
        pools = cards_pad[P.long()].sum(2).reshape(P.shape[0], -1)
        z = torch.cat([pools, F], 1) @ h['cw'].T + h['cb']; ctx = torch.nn.functional.gelu(z)
        card_proj = h['cards'] @ h['sw'][:, 96:].T
        hid = (ctx @ h['sw'][:, :96].T + h['sb'])[:, None, :] + card_proj[cand.long()]
        return torch.nn.functional.gelu(hid) @ h['ow'][0] + h['ob'][0]

    # Batched Q targets on dev (pick swaps + optional ban swaps)
    with torch.no_grad():
        Sfin = {s: Xt[:, j] @ H[j] for j, s in enumerate(SIDES)}
        for s in SIDES:
            j = SIDES.index(s); other = 1 - j; sign = 1. if s == 'plant' else -1.
            pick_ds = [d for d in dec[s] if not d['ban']]
            for b0 in range(0, len(pick_ds), 1024):
                chunk = pick_ds[b0:b0 + 1024]
                lens = [len(d['cand']) for d in chunk]
                g_rep = torch.tensor([d['g'] for d in chunk for _ in d['cand']], dtype=torch.long, device=dev)
                ch_rep = torch.tensor([d['ch'] for d in chunk for _ in d['cand']], dtype=torch.long, device=dev)
                a_flat = torch.tensor([a for d in chunk for a in d['cand']], dtype=torch.long, device=dev)
                S = Sfin[s][g_rep] - H[j][ch_rep] + H[j][a_flat]
                So = Sfin[SIDES[other]][g_rep]
                P = V(S, So) if s == 'plant' else V(So, S)
                qf = (sign * (P[:, 0] - P[:, 2]) - T_PENALTY * P[:, 1]).cpu().numpy()
                off = 0
                for d, L in zip(chunk, lens):
                    d['q'] = qf[off:off + L]; off += L
            if BAN_Q:
                ban_ds = [d for d in dec[s] if d['ban'] and d['ch'] < n]
                for b0 in range(0, len(ban_ds), 1024):
                    chunk = ban_ds[b0:b0 + 1024]
                    lens = [len(d['cand']) for d in chunk]
                    g_rep = torch.tensor([d['g'] for d in chunk for _ in d['cand']], dtype=torch.long, device=dev)
                    ch_rep = torch.tensor([d['ch'] for d in chunk for _ in d['cand']], dtype=torch.long, device=dev)
                    a_flat = torch.tensor([a for d in chunk for a in d['cand']], dtype=torch.long, device=dev)
                    hit_flat = torch.tensor([a < n and a in fin_all[d['g']][SIDES[other]] for d in chunk for a in d['cand']],
                                            dtype=torch.float32, device=dev)
                    safe = a_flat.clamp(max=n - 1)
                    Se = Sfin[SIDES[other]][g_rep] + hit_flat[:, None] * (H[other][ch_rep] - H[other][safe])
                    Sw = Sfin[s][g_rep]
                    P = V(Sw, Se) if s == 'plant' else V(Se, Sw)
                    qf = (sign * (P[:, 0] - P[:, 2]) - T_PENALTY * P[:, 1]).cpu().numpy()
                    off = 0
                    for d, L in zip(chunk, lens):
                        d['q'] = qf[off:off + L]; off += L
        del Xt, yt, Sfin, H, vnet
        if dev.type == 'cuda':
            torch.cuda.empty_cache()

    # ---------------- train the head (both seats, all layers) on dev
    gid_hold = set(np.nonzero(hold)[0].tolist())
    params = {s: {k: v.clone().requires_grad_(True) for k, v in head0[s].items()} for s in SIDES}
    report = dict(value=value, tau=TAU, l2=L2, epochs=EPOCHS, t_penalty=T_PENALTY, plan=PLAN,
                  device=str(dev), secret_within_cat=SECRET_WITHIN_CAT)
    for s in SIDES:
        tr_d = [d for d in dec[s] if d['g'] not in gid_hold]; ho_d = [d for d in dec[s] if d['g'] in gid_hold]
        tr_P, tr_F, tr_cand, tr_mask = pack(tr_d)
        ho_P, ho_F, ho_cand, ho_mask = pack(ho_d)
        # shipped distributions (prior for picks/bans)
        with torch.no_grad():
            for part, (pP, pF, pcand, pmask) in ((tr_d, (tr_P, tr_F, tr_cand, tr_mask)), (ho_d, (ho_P, ho_F, ho_cand, ho_mask))):
                for b0 in range(0, len(part), 2048):
                    b1 = min(len(part), b0 + 2048)
                    lg = forward_packed(head0[s], pP[b0:b1].to(dev), pF[b0:b1].to(dev), pcand[b0:b1].to(dev))
                    lg = lg.masked_fill(~pmask[b0:b1].to(dev), -1e9).cpu().numpy()
                    for b, d in enumerate(part[b0:b1]):
                        d['l0'] = lg[b, :len(d['cand'])]
        tr_T = np.zeros((len(tr_d), tr_cand.shape[1]), dtype=np.float32)
        for b, d in enumerate(tr_d):
            t = d['l0'] + (d['q'] / TAU if 'q' in d else 0.)
            t = np.exp(t - t.max()); t /= t.sum()
            tr_T[b, :len(d['cand'])] = t
        # Move packed training tensors to dev once
        d_P = tr_P.to(dev); d_F = tr_F.to(dev); d_cand = tr_cand.to(dev)
        d_mask = tr_mask.to(dev); d_T = torch.from_numpy(tr_T).to(dev)
        d_W = torch.tensor([rw[d['g']] for d in tr_d], dtype=torch.float32, device=dev)
        opt = torch.optim.Adam(params[s].values(), lr=3e-4)
        torch.manual_seed(seed + 7)
        if dev.type == 'cuda':
            torch.cuda.manual_seed_all(seed + 7)
        N_tr = len(tr_d); W_tot = float(d_W.sum().item())
        for ep in range(EPOCHS):
            order = torch.randperm(N_tr, device=dev); tot = 0.
            for b0 in range(0, N_tr, BATCH_SIZE):
                idx = order[b0:b0 + BATCH_SIZE]
                lg = forward_packed(params[s], d_P[idx], d_F[idx], d_cand[idx]).masked_fill(~d_mask[idx], -1e9)
                per_ex = -(d_T[idx] * torch.log_softmax(lg, -1)).sum(-1)
                wb = d_W[idx]
                loss = (per_ex * wb).sum() / wb.sum()
                reg = sum(((params[s][k] - head0[s][k]) ** 2).sum() for k in params[s])
                (loss + L2 * reg).backward(); opt.step(); opt.zero_grad(); tot += float((per_ex * wb).sum().item())
            log(s, 'epoch', ep, round(tot / max(1e-6, W_tot), 4), round(time.time() - t0))
        del d_P, d_F, d_cand, d_mask, d_T, d_W
        # metrics on held-out games (picks & bans)
        with torch.no_grad():
            ho_lg = np.empty((len(ho_d), ho_cand.shape[1]), dtype=np.float32)
            for b0 in range(0, len(ho_d), 2048):
                b1 = min(len(ho_d), b0 + 2048)
                lg = forward_packed(params[s], ho_P[b0:b1].to(dev), ho_F[b0:b1].to(dev), ho_cand[b0:b1].to(dev))
                ho_lg[b0:b1] = lg.masked_fill(~ho_mask[b0:b1].to(dev), -1e9).cpu().numpy()
            top1 = Counter(); m = dict(picks=0, q_ship_top1=0., q_cand_top1=0., q_ship_soft=0., q_cand_soft=0., agree=0, q_best=0.)
            sec_m = dict(picks=0, q_ship_top1=0., q_cand_top1=0., agree=0, q_best=0.); sec_top1 = Counter()
            bq_m = dict(bans=0, q_ship_top1=0., q_cand_top1=0., agree=0, q_best=0.); btop = Counter()
            for bi, d in enumerate(ho_d):
                l1 = ho_lg[bi, :len(d['cand'])]; l0 = d['l0']
                if not d['ban']:
                    q = d['q']
                    p0 = np.exp(l0 - l0.max()); p0 /= p0.sum(); p1 = np.exp(l1 - l1.max()); p1 /= p1.sum()
                    a1 = d['cand'][int(l1.argmax())]
                    m['picks'] += 1; m['q_ship_top1'] += float(q[l0.argmax()]); m['q_cand_top1'] += float(q[l1.argmax()])
                    m['q_ship_soft'] += float(p0 @ q); m['q_cand_soft'] += float(p1 @ q); m['agree'] += int(l0.argmax() == l1.argmax())
                    m['q_best'] += float(q.max()); top1[keys[a1] if a1 < n else None] += 1
                    if d.get('sec'):
                        sec_m['picks'] += 1; sec_m['q_ship_top1'] += float(q[l0.argmax()]); sec_m['q_cand_top1'] += float(q[l1.argmax()])
                        sec_m['agree'] += int(l0.argmax() == l1.argmax()); sec_m['q_best'] += float(q.max())
                        sec_top1[keys[a1] if a1 < n else None] += 1
                elif 'q' in d:
                    q = d['q']; a1 = d['cand'][int(l1.argmax())]
                    bq_m['bans'] += 1; bq_m['q_ship_top1'] += float(q[l0.argmax()]); bq_m['q_cand_top1'] += float(q[l1.argmax()])
                    bq_m['agree'] += int(l0.argmax() == l1.argmax()); bq_m['q_best'] += float(q.max())
                    btop[keys[a1] if a1 < n else None] += 1
            report[s] = {k: (float(v) / max(1, m['picks']) if k != 'picks' else v) for k, v in m.items()}
            report[s]['train_decisions'] = len(tr_d); report[s]['top1_cards'] = top1.most_common(8)
            if sec_m['picks']:
                report[s]['secret_pick'] = {k: (float(v) / sec_m['picks'] if k != 'picks' else v) for k, v in sec_m.items()}
                report[s]['secret_pick']['top1_cards'] = sec_top1.most_common(6)
            if bq_m['bans']:
                report[s]['ban'] = {k: (float(v) / bq_m['bans'] if k != 'bans' else v) for k, v in bq_m.items()}
                report[s]['ban']['top1_cards'] = btop.most_common(6)
        log(s, report[s])
    extra_cov = json.loads(Path(EXTRA_COVERAGE_FILE).read_text(encoding='utf8')) if EXTRA_COVERAGE_FILE else {}
    out = deepcopy(base)
    for s in SIDES:
        p = {k: v.detach().cpu().numpy().astype(np.float64) for k, v in params[s].items()}
        out[s]['cards'] = p['cards'].tolist()
        out[s]['context'] = dict(weights=p['cw'].tolist(), bias=p['cb'].tolist())
        out[s]['score'] = dict(weights=p['sw'].tolist(), bias=p['sb'].tolist())
        out[s]['output'] = dict(weights=p['ow'].tolist(), bias=p['ob'].tolist())
        if UPDATE_PRIOR:
            with torch.no_grad():
                lsum = np.zeros(n, np.float64); lcnt = np.zeros(n, np.int64)
                sample_d = dec[s] if len(dec[s]) <= 24000 else [dec[s][i] for i in np.linspace(0, len(dec[s]) - 1, 24000, dtype=int)]
                sP, sF, scand, _ = pack(sample_d)
                for b0 in range(0, len(sample_d), 2048):
                    b1 = min(len(sample_d), b0 + 2048)
                    lg = forward_packed(params[s], sP[b0:b1].to(dev), sF[b0:b1].to(dev), scand[b0:b1].to(dev)).cpu().numpy()
                    for b, d in enumerate(sample_d[b0:b1]):
                        for j, ci in enumerate(d['cand']):
                            if ci < n:
                                lsum[ci] += float(lg[b, j]); lcnt[ci] += 1
                old_prior = list(out[s]['prior'])
                out[s]['prior'] = [float(lsum[i] / lcnt[i]) if lcnt[i] > 0 else float(old_prior[i]) for i in range(n)]
        if FULL_COVERAGE:
            out[s]['coverage'] = [True] * n
        elif s in extra_cov:
            cov = list(out[s]['coverage'])
            for k in extra_cov[s]:
                if k in ids:
                    cov[ids[k]] = True
            out[s]['coverage'] = cov
    out['revision'] = 'draft-value-' + Path(out_path).parent.name
    Path(out_path).write_text(json.dumps(out, ensure_ascii=False), encoding='utf8')
    if dev.type == 'cuda':
        torch.cuda.empty_cache()
    report['seconds'] = round(time.time() - t0)
    return report


def refit(folder):
    if FROZEN:
        import shutil
        shutil.copyfile(FROZEN, folder / 'candidate-draft.json')
        e.save(folder / 'refit.json', dict(round=u.round_index(folder), candidate=sha(folder / 'candidate-draft.json'), frozen=FROZEN))
        return
    r = u.round_index(folder)
    use_cuda = (DEVICE_CFG == 'cuda' or DEVICE_CFG == 'auto')
    with _cuda_refit_lock(use_cuda):
        rows, row_w = corpus_rows(folder, with_weights=True)
        rep = fit(rows, anchor()[0], folder / 'candidate-draft.json', seed=r, log=lambda *a: print(*a, flush=True),
                  tau=TAUS[r % len(TAUS)], _already_locked=use_cuda, row_weights=row_w)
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
