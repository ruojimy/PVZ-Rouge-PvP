"""Attribute-encoded matchup value net (generalization step 2, feasibility on the PvP75 r22-vs-r22 corpus).

A card enters only through its catalog attributes (numbers, flags, behavior / economy / category
one-hots), optionally plus a learned per-card id embedding. A deck is a deep set; the head sees
both deck vectors and their product -> P(plant true win / timeout / zombie true win).

Tests
  split     random 10% of games held out: id-only vs attributes-only vs id+attributes
  holdout   new-card test: every game containing card K is removed from training and K is unseen;
            on those games compare attributes (K encoded from its catalog row), id+attr (K's id
            embedding untrained -> mean embedding), and "ignore K" (K's row zeroed)

  python deckvalue_attr.py RUN_DIR OUT_JSON [--cards N] [--epochs E]
"""
from pathlib import Path
import argparse
import json
import sqlite3
import zlib

import numpy as np
import torch
from torch import nn

import os
torch.set_num_threads(int(os.environ.get("DV_THREADS", "6")))
NUMERIC = ['cost', 'cooldown', 'hp', 'damage', 'interval', 'range', 'speed', 'armor', 'arm_time', 'burst', 'fuse', 'splash', 'reach',
           'yield_amount', 'first_production', 'period', 'mature_at', 'mature_yield', 'explosion_damage', 'explosion_size',
           'native_cost', 'native_cd', 'native_hp', 'native_armor_hp', 'native_speed', 'height', 'lifetime', 'heal_amount', 'squad_count']
SKIP_BOOL = {'ban_protected', 'selectable', 'pvp_added', 'native_cd_fallback', 'pvp_regular_unit'}
ONEHOT = ['side', 'category', 'economy', 'behavior', 'grave_surface', 'effect']
SIDES = ('plant', 'zombie')


def attributes(cards):
    keys = sorted(cards)
    bools = sorted({f for c in cards.values() for f, v in c.items() if isinstance(v, bool)} - SKIP_BOOL)
    vocab = {f: sorted({str(c.get(f)) for c in cards.values() if c.get(f) is not None}) for f in ONEHOT}
    cols = NUMERIC + ['dps'] + bools + [f'{f}={v}' for f in ONEHOT for v in vocab[f]]
    beh_cols = [i for i, c in enumerate(cols) if c.startswith('behavior=') or c.startswith('effect=')]
    A = np.zeros((len(keys), len(cols)), np.float32)
    for i, k in enumerate(keys):
        c = cards[k]
        for j, f in enumerate(NUMERIC):
            v = c.get(f)
            if isinstance(v, (int, float)) and not isinstance(v, bool):A[i, j] = np.log1p(max(0., float(v)))
        d, iv = c.get('damage') or 0, c.get('interval') or 0
        A[i, len(NUMERIC)] = np.log1p(d / iv) if iv else 0.
        for j, f in enumerate(bools):A[i, len(NUMERIC) + 1 + j] = 1. if c.get(f) else 0.
        base = len(NUMERIC) + 1 + len(bools)
        for f in ONEHOT:
            if c.get(f) is not None:A[i, base + vocab[f].index(str(c[f]))] = 1.
            base += len(vocab[f])
    mu, sd = A.mean(0), np.maximum(A.std(0), .05)
    return keys, cols, np.clip((A - mu) / sd, -5, 5).astype(np.float32), beh_cols


def load(run):
    if (Path(run) / 'openings.jsonl').exists():   # PvP82 draft corpus (draft_corpus.py): every game of the unified runs
        op = {r['seed']: r for r in map(json.loads, (Path(run) / 'openings.jsonl').read_text(encoding='utf8').splitlines())}
        out = []
        for g in map(json.loads, (Path(run) / 'games.jsonl').read_text(encoding='utf8').splitlines()):
            if g['seed'] not in op:continue
            w = g['regular'];y = 0 if w == 'plant' else 2 if w == 'zombie' else 1
            out.append((op[g['seed']]['decks'], y, g['seed']))
        return out
    db = sqlite3.connect(f'file:{Path(run) / "corpus.sqlite"}?mode=ro', uri=True)
    rows = [json.loads(zlib.decompress(b)) for (b,) in db.execute('select data from games order by id')]
    out = []
    for r in rows:
        if 'y' not in r or 'decks' not in r:continue
        res = r['result']
        y = 1 if res['timeout'] or res['winner'] in (None, 'draw') else 0 if res['winner'] == 'plant' else 2
        out.append((r['decks'], y, r.get('seed', len(out))))
    return out


class Net(nn.Module):
    def __init__(self, attr, n_cards, use_attr=True, use_id=True, dim=16, hidden=64):
        super().__init__()
        self.register_buffer('attr', torch.tensor(attr))
        self.use_attr, self.use_id = use_attr, use_id
        self.embed = nn.Parameter(torch.zeros(n_cards, dim))
        self.unknown = nn.Parameter(torch.zeros(1, dim))      # what an unseen card looks like (trained by id dropout)
        nin = (attr.shape[1] if use_attr else 0) + (dim if use_id else 0)
        self.card = nn.ModuleList([nn.Sequential(nn.Linear(nin, hidden), nn.GELU(), nn.Linear(hidden, hidden)) for _ in SIDES])
        self.deck = nn.ModuleList([nn.Sequential(nn.GELU(), nn.Linear(hidden, hidden), nn.GELU()) for _ in SIDES])
        self.head = nn.Sequential(nn.Linear(3 * hidden, hidden), nn.GELU(), nn.Dropout(.1), nn.Linear(hidden, 3))

    def forward(self, X, attr=None, embed=None):
        a = self.attr if attr is None else attr
        e = self.embed if embed is None else embed
        parts = ([a] if self.use_attr else []) + ([e] if self.use_id else [])
        c = torch.cat(parts, 1)
        p, z = (self.deck[j](X[:, j] @ self.card[j](c)) for j in range(2))
        return self.head(torch.cat([p, z, p * z], 1))


def train(net, X, y, Xv, yv, epochs, beh_cols, seed, device=None, w=None, wv=None):
    dev = torch.device(device) if device is not None else X.device
    net = net.to(dev); X = X.to(dev); y = y.to(dev); Xv = Xv.to(dev); yv = yv.to(dev)
    wt = None if w is None else w.to(dev)
    wtv = None if wv is None else wv.to(dev)
    torch.manual_seed(seed)
    if dev.type == 'cuda':
        torch.cuda.manual_seed_all(seed)
    opt = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=1e-3)
    ce = nn.CrossEntropyLoss(reduction='none' if wt is not None else 'mean')
    beh_mask = None
    if net.use_attr and beh_cols:
        beh_mask = torch.zeros(net.attr.shape[1], dtype=torch.bool, device=dev)
        beh_mask[torch.tensor(beh_cols, dtype=torch.long, device=dev)] = True
    best = (1e9, None); n = len(y)
    for ep in range(epochs):
        net.train(); perm = torch.randperm(n, device=dev)
        for b in range(0, n, 256):
            idx = perm[b:b + 256]
            attr = None
            if beh_mask is not None:   # behavior dropout: the net must also read the numbers
                drop = torch.rand(len(net.attr), device=dev) < .15
                attr = torch.where(drop[:, None] & beh_mask[None, :], 0., net.attr)
            embed = None
            if net.use_id:   # id dropout: 15% of cards look unknown, so the unknown vector learns a sensible default
                drop = (torch.rand(len(net.embed), device=dev) < .15)[:, None]
                embed = torch.where(drop, net.unknown.expand_as(net.embed), net.embed)
            per = ce(net(X[idx], attr, embed), y[idx])
            loss = (per * wt[idx]).sum() / wt[idx].sum() if wt is not None else per
            opt.zero_grad(); loss.backward(); opt.step()
        if ep % 4 == 3 or ep == epochs - 1:
            v = logloss(net, Xv, yv, w=wtv)
            if v < best[0]: best = (v, {k: t.detach().clone() for k, t in net.state_dict().items()})
    net.load_state_dict(best[1]); return net


@torch.no_grad()
def probs(net, X, attr=None, embed=None):
    net.eval(); return torch.softmax(net(X, attr, embed), -1)


def logloss(net, X, y, attr=None, embed=None, w=None):
    p = probs(net, X, attr, embed).clamp(1e-5, 1)
    nll = -p[torch.arange(len(y), device=y.device), y].log()
    if w is not None:
        wt = w.to(nll.device)
        return float((nll * wt).sum() / wt.sum())
    return float(nll.mean())


def main():
    ap = argparse.ArgumentParser();ap.add_argument('run');ap.add_argument('out')
    ap.add_argument('--cards', type=int, default=8);ap.add_argument('--epochs', type=int, default=40)
    a = ap.parse_args()
    cat = json.loads((Path(a.run) / 'catalog.json').read_text(encoding='utf8'))['cards']
    data = load(a.run)
    used = sorted({k for d, _, _ in data for s in SIDES for k in d[s]})
    cards = {k: cat[k] for k in used if k in cat}
    keys, cols, A, beh_cols = attributes(cards);index = {k: i for i, k in enumerate(keys)}
    data = [(d, y, g) for d, y, g in data if all(k in index for s in SIDES for k in d[s])]
    groups = np.asarray([g for _, _, g in data])
    X = torch.zeros(len(data), 2, len(keys))
    for i, (d, _, _) in enumerate(data):
        for j, s in enumerate(SIDES):
            for k in d[s]:X[i, j, index[k]] = 1.
    y = torch.tensor([t for _, t, _ in data])
    rng = np.random.default_rng(0)
    report = dict(games=len(data), cards=len(keys), attributes=len(cols), class_rates=(torch.bincount(y, minlength=3) / len(y)).tolist())
    freq = torch.bincount(y, minlength=3).float() / len(y)
    const = lambda yy: float(-freq.clamp(1e-5, 1)[yy].log().mean())
    # --- random split
    ug = np.unique(groups);vg = set(rng.choice(ug, max(1, len(ug) // 10), replace=False).tolist())
    val = torch.tensor([g in vg for g in groups]);tr = ~val
    ig = set(rng.choice(sorted(set(groups[~val.numpy()].tolist())), max(1, len(ug) // 10), replace=False).tolist())
    inner = torch.tensor([g in ig for g in groups[~val.numpy()]])
    Xt, yt = X[tr], y[tr]
    split = dict(constant=const(y[val]))
    for name, ua, ui in (('id_only', False, True), ('attr_only', True, False), ('id_attr', True, True)):
        net = train(Net(A, len(keys), ua, ui), Xt[~inner], yt[~inner], Xt[inner], yt[inner], a.epochs, beh_cols if ua else [], 0)
        split[name] = logloss(net, X[val], y[val])
        print('split', name, split[name], flush=True)
    report['split'] = split
    # --- new-card holdouts: regular units in 5..25% of games
    share = X.amax(1).mean(0)
    cand = [k for k in keys if cards[k].get('category') in ('plant', 'zombie') and .05 <= share[index[k]] <= .25]
    rng.shuffle(cand)
    picks = [k for k in cand if cards[k]['side'] == 'plant'][:a.cards // 2] + [k for k in cand if cards[k]['side'] == 'zombie'][:a.cards // 2]
    hold = {}
    for k in picks:
        j = index[k];has = X[:, :, j].amax(1) > 0
        Xtr, ytr = X[~has], y[~has];gtr = groups[~has.numpy()]
        ig = set(rng.choice(np.unique(gtr), max(1, len(np.unique(gtr)) // 10), replace=False).tolist())
        inner = torch.tensor([g in ig for g in gtr])
        res = dict(games=int(has.sum()), constant=const(y[has]), behavior=cards[k].get('behavior'))
        att = train(Net(A, len(keys), True, False), Xtr[~inner], ytr[~inner], Xtr[inner], ytr[inner], a.epochs, beh_cols, 1)
        res['attr'] = logloss(att, X[has], y[has])
        A0 = att.attr.clone();A0[j] = 0.;res['attr_ignore_card'] = logloss(att, X[has], y[has], attr=A0)
        Xi = X[has].clone();Xi[:, :, j] = 0.;res['attr_drop_card'] = logloss(att, Xi, y[has])
        idn = train(Net(A, len(keys), True, True), Xtr[~inner], ytr[~inner], Xtr[inner], ytr[inner], a.epochs, beh_cols, 1)
        E = idn.embed.detach().clone();seen = X[~has].amax((0, 1)) > 0;E[j] = E[seen].mean(0)
        res['id_attr_mean_embed'] = logloss(idn, X[has], y[has], embed=E)
        E2 = idn.embed.detach().clone();E2[j] = idn.unknown.detach()[0];res['id_attr_unknown'] = logloss(idn, X[has], y[has], embed=E2)
        hold[k] = res;print('holdout', k, res, flush=True)
    report['holdout'] = hold
    agg = {m: float(np.mean([r[m] for r in hold.values()])) for m in ('constant', 'attr', 'attr_ignore_card', 'attr_drop_card', 'id_attr_mean_embed', 'id_attr_unknown')}
    report['holdout_mean'] = agg
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf8')
    print(json.dumps(dict(split=split, holdout_mean=agg), indent=1))


if __name__ == '__main__':
    main()
