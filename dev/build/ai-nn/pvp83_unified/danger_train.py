"""Train the danger map (deep set over attribute-encoded hostile units + terrain context).

  python danger_train.py DATA_DIR [--holdout-behavior NAME] [--epochs N] [--out NAME]

Splits by game (80/20). Reports Poisson deviance, AUC of "any damage in the next 2 s",
calibration by predicted decile, against a constant and a context-only baseline. With
--holdout-behavior, games containing that behavior are kept out of training and the behavior
is mapped to the unknown embedding at test time: the new-card test.
Writes DATA_DIR/<out>.json in the pvz-danger-v1 format danger.inc loads, and <out>-report.json.
"""
from pathlib import Path
import argparse
import json

import numpy as np
import torch
from torch import nn

EMB = 4
U, C = 34, 12


class DeepSet(nn.Module):
    def __init__(self, vocab, use_units=True, ctx_mask=None):
        super().__init__()
        self.use_units = use_units
        self.register_buffer('mask', torch.tensor(ctx_mask if ctx_mask is not None else [1.] * C, dtype=torch.float32))
        self.embed = nn.Embedding(vocab + 1, EMB)          # last index = unknown
        self.phi = nn.Sequential(nn.Linear(U + EMB, 32), nn.ReLU(), nn.Linear(32, 16), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(16 + C, 32), nn.ReLU(), nn.Linear(32, 1))

    def forward(self, rows, beh, owner, ctx):
        pool = torch.zeros(len(ctx), 16)
        if self.use_units and len(rows):
            h = self.phi(torch.cat([rows, self.embed(beh)], 1))
            pool = pool.index_add(0, owner, h)
        return nn.functional.softplus(self.head(torch.cat([pool, ctx * self.mask], 1)).squeeze(1))


def batches(idx, owner_sorted_starts, bs, rng):
    idx = rng.permutation(idx)
    for i in range(0, len(idx), bs):yield idx[i:i + bs]


def gather(d, samples, unknown_map=None):
    """Rows of the given samples, re-indexed 0..len(samples)-1."""
    starts, counts = d['starts'], d['counts']
    take = np.concatenate([np.arange(starts[s], starts[s] + counts[s]) for s in samples]) if len(samples) else np.zeros(0, int)
    owner = np.repeat(np.arange(len(samples)), counts[samples])
    beh = d['behavior'][take].copy()
    if unknown_map is not None:beh[np.isin(beh, unknown_map)] = d['vocab_n']
    return (torch.tensor(d['rows_n'][take]), torch.tensor(beh, dtype=torch.long), torch.tensor(owner, dtype=torch.long),
            torch.tensor(d['ctx_n'][samples]))


def deviance(y, p):
    p = np.maximum(p, 1e-6)
    return float(np.mean(2 * (np.where(y > 0, y * np.log(np.maximum(y, 1e-9) / p), 0) - (y - p))))


def auc(y, p):
    pos = p[y > 0];neg = p[y <= 0]
    if not len(pos) or not len(neg):return float('nan')
    from scipy.stats import rankdata
    ranks = rankdata(np.concatenate([pos, neg]))
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data');ap.add_argument('--holdout-behavior');ap.add_argument('--epochs', type=int, default=12)
    ap.add_argument('--out', default='danger-v1');ap.add_argument('--no-behavior', action='store_true');ap.add_argument('--seed', type=int, default=0)
    a = ap.parse_args()
    torch.manual_seed(a.seed);rng = np.random.default_rng(a.seed)
    z = np.load(Path(a.data) / 'data.npz')
    head, ctx, rows, beh, owner, y, game = (z[k] for k in ('head', 'ctx', 'rows', 'behavior', 'owner', 'y', 'game'))
    vocab = [str(v) for v in z['vocab']]
    counts = np.bincount(owner, minlength=len(y));starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    assert (np.diff(owner) >= 0).all()
    games = np.unique(game);perm = rng.permutation(games);test_games = set(perm[:max(1, len(games) // 5)].tolist())
    ok = ~np.isnan(y)
    held = None
    if a.holdout_behavior:
        held = vocab.index(a.holdout_behavior)
        with_b = set(game[owner[beh == held]].tolist())
        train_mask = ok & ~np.isin(game, list(with_b | test_games))
        test_mask = ok & np.isin(game, list(with_b))
    else:
        train_mask = ok & ~np.isin(game, list(test_games));test_mask = ok & np.isin(game, list(test_games))
    tr = np.flatnonzero(train_mask);te = np.flatnonzero(test_mask)
    # normalisation from training rows / samples
    tr_rows = np.concatenate([np.arange(starts[s], starts[s] + counts[s]) for s in tr])
    # scale floor + clipping: an attribute that is constant in training (e.g. only the held-out
    # card has an arming time) must not blow up when a new card brings a nonzero value
    rmean = rows[tr_rows].mean(0);rscale = np.maximum(rows[tr_rows].std(0), .05)
    cmean = ctx[tr].mean(0);cscale = np.maximum(ctx[tr].std(0), .05)
    if a.no_behavior:beh = np.full_like(beh, len(vocab))   # attributes only: every unit uses the unknown embedding
    d = dict(starts=starts, counts=counts, behavior=beh, vocab_n=len(vocab),
             rows_n=np.clip((rows - rmean) / rscale, -5, 5).astype(np.float32), ctx_n=np.clip((ctx - cmean) / cscale, -5, 5).astype(np.float32))
    yt = torch.tensor(y.astype(np.float32))
    report = dict(samples_train=int(len(tr)), samples_test=int(len(te)), games=int(len(games)), vocab=vocab,
                  holdout_behavior=a.holdout_behavior, hit_rate_train=float((y[tr] > 0).mean()), hit_rate_test=float((y[te] > 0).mean()))
    models = {}
    # position-invariant context: identical for every candidate spot at one moment (deathmatch, own hp,
    # time, seat, foe hp) -> what can be predicted without knowing where the hero stands
    invariant = [1. if i in (0, 5, 6, 9, 11) else 0. for i in range(C)]
    for name, use_units, mask in (('invariant_only', False, invariant), ('context_only', False, None), ('full', True, None)):
        m = DeepSet(len(vocab), use_units, mask);opt = torch.optim.Adam(m.parameters(), 2e-3, weight_decay=1e-5)
        # early stopping on a by-game validation slice of the training games
        tr_games = np.unique(game[tr]);val_games = rng.permutation(tr_games)[:max(1, len(tr_games) // 8)]
        va = tr[np.isin(game[tr], val_games)];fit = tr[~np.isin(game[tr], val_games)]
        best = (np.inf, None)
        for ep in range(a.epochs):
            m.eval()
            with torch.no_grad():
                pv = np.concatenate([m(*gather(d, va[i:i + 4096])).numpy() for i in range(0, len(va), 4096)])
            v = deviance(y[va], pv)
            if v < best[0]:best = (v, {k: t.clone() for k, t in m.state_dict().items()})
            m.train()
            for b in batches(fit, None, 512, rng):
                r, bb, o, c = gather(d, b)
                if len(bb):   # behavior dropout: teaches the unknown embedding what an unseen card looks like
                    drop = torch.rand(len(bb)) < .15;bb = torch.where(drop, torch.full_like(bb, len(vocab)), bb)
                p = m(r, bb, o, c);loss = (p - yt[b] * torch.log(p + 1e-6)).mean()
                opt.zero_grad();loss.backward();opt.step()
        m.eval()
        with torch.no_grad():
            pv = np.concatenate([m(*gather(d, va[i:i + 4096])).numpy() for i in range(0, len(va), 4096)])
        if deviance(y[va], pv) > best[0]:m.load_state_dict(best[1])
        report.setdefault('validation', {})[name] = best[0]
        preds = []
        with torch.no_grad():
            for i in range(0, len(te), 4096):
                b = te[i:i + 4096];preds.append(m(*gather(d, b, [held] if held is not None else None)).numpy())
        p = np.concatenate(preds);models[name] = (m, p)
    yte = y[te]
    const = np.full(len(te), y[tr].mean())
    for name, p in (('constant', const), *((k, models[k][1]) for k in ('invariant_only', 'context_only', 'full'))):
        dec = np.quantile(p, np.linspace(0, 1, 11));bins = np.clip(np.searchsorted(dec, p, side='right') - 1, 0, 9)
        cal = [[float(p[bins == k].mean()), float(yte[bins == k].mean())] if (bins == k).any() else None for k in range(10)]
        report[name] = dict(deviance=deviance(yte, p), auc=auc(yte, p), calibration_pred_vs_real=cal)
    # deathmatch terrain slice: how much of the damage happens in contact with hazardous terrain
    dm = ctx[te, 4] > .5
    report['deathmatch_contact'] = dict(share_samples=float(dm.mean()), real=float(yte[dm].mean()) if dm.any() else None,
                                        pred_full=float(models['full'][1][dm].mean()) if dm.any() else None,
                                        real_elsewhere=float(yte[~dm].mean()))
    m = models['full'][0]
    lin = lambda l: dict(w=l.weight.detach().numpy().T.tolist(), b=l.bias.detach().numpy().tolist())
    emb = m.embed.weight.detach().numpy()
    net = {'format': 'pvz-danger-v1', 'horizon': 2.0, 'phi': [lin(m.phi[0]), lin(m.phi[2])], 'head': [lin(m.head[0]), lin(m.head[2])],
           'embed': {} if a.no_behavior else {v: emb[i].tolist() for i, v in enumerate(vocab) if v != a.holdout_behavior}, 'unknown': emb[len(vocab)].tolist(),
           'row_mean': rmean.tolist(), 'row_scale': rscale.tolist(), 'ctx_mean': cmean.tolist(), 'ctx_scale': cscale.tolist()}
    Path(a.data, a.out + '.json').write_text(json.dumps(net), encoding='utf8')
    Path(a.data, a.out + '-report.json').write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf8')
    print(json.dumps({k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items() if kk != 'calibration_pred_vs_real'})
                      for k, v in report.items() if k != 'vocab'}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
