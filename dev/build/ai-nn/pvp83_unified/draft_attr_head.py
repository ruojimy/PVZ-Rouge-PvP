"""Attribute card encoder for the shipped draft head (generalization step 2, A3).

The shipped draft head (seat-policy-v1 'draft') keeps one learned 96-d row per card and per seat;
a new card needs a hand-written initialization (draft.new_card_initialization). Here a small
encoder maps the card's catalog attributes to that row. K-fold over cards: the encoder never sees
the held-out cards' rows, and the head is then run on the real draft decisions of the PvP82
corpus with the held-out rows replaced by
    encoded   the encoder's row from the card's attributes
    mean      the mean row of the seen cards of the same owner (no information)
and compared with the true head: top-1 agreement and rank of the true head's choice, over the
decisions whose true top-1 is a held-out card (where it matters) and over all decisions.

  python draft_attr_head.py CORPUS_DIR OUT_JSON [--folds 8]
"""
from pathlib import Path
import argparse
import json

import numpy as np
import torch
from torch import nn
from scipy.special import ndtr

import deckvalue_attr as dva

SIDES = ('plant', 'zombie')
STAGES = ('opening_ban', 'opening_pick', 'second_ban', 'final_pick')
ENCODER = 'ridge'
SHIPPED = Path('C:/Users/xiech/Downloads/PVZ_rougePvP_native/dist/PvZ-PvP-Native-20261205-pvp82-r2/extract/data/pvp/ai/seat-policy-v1.json')


def load_head(path=SHIPPED):
    d = json.loads(Path(path).read_text(encoding='utf8'))['draft']
    keys, owners = d['keys'], d['sides']
    heads = {}
    for s in SIDES:
        h = d[s]
        heads[s] = dict(cards=np.asarray(h['cards'], np.float32),
                        context=(np.asarray(h['context']['weights'], np.float32), np.asarray(h['context']['bias'], np.float32)),
                        score=(np.asarray(h['score']['weights'], np.float32), np.asarray(h['score']['bias'], np.float32)),
                        output=(np.asarray(h['output']['weights'], np.float32), np.asarray(h['output']['bias'], np.float32)))
    return keys, owners, heads


def gelu_layer(x, wb):
    w, b = wb;y = x @ w.T + b;return y * ndtr(y)


def logits(head, cards, ids, owners, side, step, decks, bans, options):
    """The production forward (joint_draft.representation + output) with a given card table."""
    enemy = 'zombie' if side == 'plant' else 'plant'
    ban = step['kind'] == 'ban'
    flags = [float(step['stage'] == k) for k in STAGES] + [not ban, ban, side == 'plant', side == 'zombie',
                                                            len(decks[side]) / 7, len(decks[enemy]) / 7, len(bans) / 16]
    pools = np.zeros((4, 96), np.float32)
    for g, seq in enumerate([decks[side], decks[enemy], bans]):
        for k in seq:
            if k in ids:
                i = ids[k];pools[3 if g == 2 and owners[i] != side else g] += cards[i]
    ctx = gelu_layer(np.concatenate((pools.ravel(), np.asarray(flags, np.float32))), head['context'])
    card = cards[[ids[k] if k is not None else len(ids) for k in options]]
    pair = np.column_stack((np.broadcast_to(ctx, (len(options), len(ctx))), card))
    h = gelu_layer(pair, head['score'])
    w, b = head['output'];return h @ w.T[:, 0] + b[0]


def decisions(corpus, keys, owners):
    """(side, step, decks, bans, options) for every non-builtin decision of the corpus drafts."""
    ids = {k: i for i, k in enumerate(keys)}
    out = []
    for r in map(json.loads, (Path(corpus) / 'openings.jsonl').read_text(encoding='utf8').splitlines()):
        decks = {s: [] for s in SIDES};bans = [];used = set()
        for step in r['history']:
            side = step['side']
            ban = step['kind'] == 'ban'
            target = ('zombie' if side == 'plant' else 'plant') if ban else side
            # candidates as the production ranker forms them (owner, and secret-ness for bans); legality is not stored
            opts = [k for k in keys if owners[ids[k]] == target and k not in used and k not in decks[target]
                    and (not ban or (step['category'] == 'secret') == k.startswith(('secret:', 'zsecret:')))]
            if step['kind'] == 'ban':opts.append(None)
            if step['card'] in opts:out.append((side, dict(kind=step['kind'], stage=step['stage']), {s: list(v) for s, v in decks.items()}, list(bans), opts))
            if step['card'] is not None:
                used.add(step['card']);(bans if step['kind'] == 'ban' else decks[side]).append(step['card'])
    return ids, out


class Encoder(nn.Module):
    def __init__(self, nin, hidden=128):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(nin, hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.GELU(), nn.Linear(hidden, 96))

    def forward(self, a):return self.net(a)


class Ridge:
    """Linear map attributes -> row, ridge strength picked by inner 5-fold CV over the seen cards."""
    def __init__(self, A, T, seed=0):
        rng = np.random.default_rng(seed);f = rng.permutation(len(A)) % 5;best = None
        for lam in (1, 3, 10, 30, 100, 300, 1000):
            err = 0.
            for k in range(5):
                W, mu = Ridge.solve(A[f != k], T[f != k], lam);err += ((A[f == k] @ W + mu - T[f == k]) ** 2).sum()
            if best is None or err < best[0]:best = (err, lam)
        self.lam = best[1];self.W, self.mu = Ridge.solve(A, T, self.lam)

    @staticmethod
    def solve(A, T, lam):
        mu = T.mean(0);W = np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ (T - mu));return W, mu

    def __call__(self, A):return torch.tensor(A @ self.W + self.mu)


def fit(A, T, epochs=1500, seed=0):
    if ENCODER == 'ridge':return Ridge(A, T, seed)
    torch.manual_seed(seed)
    m = Encoder(A.shape[1]);opt = torch.optim.AdamW(m.parameters(), lr=2e-3, weight_decay=1e-2)
    A, T = torch.tensor(A), torch.tensor(T)
    for _ in range(epochs):
        loss = ((m(A) - T) ** 2).mean();opt.zero_grad();loss.backward();opt.step()
    return m


def main():
    ap = argparse.ArgumentParser();ap.add_argument('corpus');ap.add_argument('out');ap.add_argument('--folds', type=int, default=8)
    a = ap.parse_args()
    keys, owners, heads = load_head()
    cat = json.loads((Path(a.corpus) / 'catalog.json').read_text(encoding='utf8'))['cards']
    missing = [k for k in keys if k not in cat];assert not missing, missing[:5]
    akeys, cols, A, _ = dva.attributes({k: cat[k] for k in keys})
    A = A[[akeys.index(k) for k in keys]]
    ids, dec = decisions(a.corpus, keys, owners)
    print('cards', len(keys), 'attributes', len(cols), 'decisions', len(dec), flush=True)
    rng = np.random.default_rng(0);fold = rng.permutation(len(keys)) % a.folds
    tables = {m: {s: heads[s]['cards'].copy() for s in SIDES} for m in ('encoded', 'mean')}
    fit_err = {}
    for f in range(a.folds):
        held = fold == f
        for s in SIDES:
            T = heads[s]['cards'][:len(keys)]
            enc = fit(A[~held], T[~held], seed=f)
            with torch.no_grad():P = (enc(A[held]) if ENCODER == 'ridge' else enc(torch.tensor(A[held]))).numpy()
            tables['encoded'][s][:len(keys)][held] = P
            for i in np.flatnonzero(held):
                same = (~held) & (np.asarray(owners) == owners[i])
                tables['mean'][s][i] = T[same].mean(0)
            fit_err.setdefault(s, []).append(float(((P - T[held]) ** 2).mean() / T[~held].var(0).mean()))
        print('fold', f, {s: round(v[-1], 3) for s, v in fit_err.items()}, 'lambda', getattr(enc, 'lam', None), flush=True)
    report = dict(cards=len(keys), attributes=len(cols), decisions=len(dec), folds=a.folds,
                  relative_mse={s: float(np.mean(v)) for s, v in fit_err.items()})
    stats = {m: dict(all_top1=0, all_n=0, held_top1=0, held_n=0, held_rank=[]) for m in tables}
    for side, step, decks, bans, opts in dec:
        true = logits(heads[side], heads[side]['cards'], ids, owners, side, step, decks, bans, opts)
        best = opts[int(np.argmax(true))]
        affected = best is not None and fold[ids[best]] is not None
        for m, tab in tables.items():
            # only the fold of the true choice is held out in this comparison (its fold's rows replaced)
            f = fold[ids[best]] if best is not None else None
            cards = heads[side]['cards'].copy()
            if f is not None:
                rows = np.flatnonzero(fold == f);cards[rows] = tab[side][rows]
            z = logits(heads[side], cards, ids, owners, side, step, decks, bans, opts)
            st = stats[m];st['all_n'] += 1;st['all_top1'] += int(opts[int(np.argmax(z))] == best)
            if best is not None:
                st['held_n'] += 1;st['held_top1'] += int(opts[int(np.argmax(z))] == best)
                st['held_rank'].append(int((z > z[opts.index(best)]).sum()) + 1)
    for m, st in stats.items():
        report[m] = dict(top1_with_choice_fold_held=st['held_top1'] / max(1, st['held_n']),
                         median_rank_of_true_choice=float(np.median(st['held_rank'])), mean_rank=float(np.mean(st['held_rank'])),
                         top8=float(np.mean(np.asarray(st['held_rank']) <= 8)), n=st['held_n'])
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf8')
    print(json.dumps(report, ensure_ascii=False, indent=1))




# ---------------------------------------------------------------- distillation through the head
class TorchHead(nn.Module):
    """The production draft forward in torch, the card table given from outside."""
    def __init__(self, head):
        super().__init__()
        for k in ('context', 'score', 'output'):
            self.register_buffer(k + '_w', torch.tensor(head[k][0]));self.register_buffer(k + '_b', torch.tensor(head[k][1]))

    def forward(self, cards, pools_idx, flags, opts):
        # pools_idx: (B, 4, P) card ids (-1 pad); flags (B, 11); opts (B, O) ids (-1 pad; len(cards)-1 = none)
        table = torch.cat([cards, torch.zeros(1, 96)], 0)            # pad row
        pi = torch.where(pools_idx < 0, torch.full_like(pools_idx, len(cards)), pools_idx)
        pools = table[pi].sum(2).reshape(len(flags), -1)
        y = torch.cat([pools, flags], 1) @ self.context_w.T + self.context_b;ctx = nn.functional.gelu(y)
        oi = torch.where(opts < 0, torch.full_like(opts, len(cards)), opts)
        pair = torch.cat([ctx[:, None, :].expand(-1, opts.shape[1], -1), table[oi]], 2)
        h = nn.functional.gelu(pair @ self.score_w.T + self.score_b)
        z = (h @ self.output_w.T)[..., 0] + self.output_b[0]
        return z.masked_fill(opts < 0, -1e9)


def pack(dec, ids, owners, side):
    rows = [d for d in dec if d[0] == side];n = len(ids)
    P = max(max(len(d[2][s]) for s in SIDES) for d in rows);P = max(P, max(len(d[3]) for d in rows))
    O = max(len(d[4]) for d in rows)
    pools = np.full((len(rows), 4, P), -1, np.int64);flags = np.zeros((len(rows), 11), np.float32);opts = np.full((len(rows), O), -1, np.int64)
    for b, (sd, step, decks, bans, o) in enumerate(rows):
        enemy = 'zombie' if sd == 'plant' else 'plant';ban = step['kind'] == 'ban'
        counts = [0] * 4
        for g, seq in enumerate([decks[sd], decks[enemy], bans]):
            for k in seq:
                i = ids[k];gg = 3 if g == 2 and owners[i] != sd else g;pools[b, gg, counts[gg]] = i;counts[gg] += 1
        flags[b] = [float(step['stage'] == k) for k in STAGES] + [not ban, ban, sd == 'plant', sd == 'zombie',
                                                                  len(decks[sd]) / 7, len(decks[enemy]) / 7, len(bans) / 16]
        for j, k in enumerate(o):opts[b, j] = n if k is None else ids[k]
    return torch.tensor(pools), torch.tensor(flags), torch.tensor(opts)


class AttrTable(nn.Module):
    """row = linear(attributes) + small MLP(attributes); unseen cards use the same map."""
    def __init__(self, A, none_row):
        super().__init__()
        self.register_buffer('A', torch.tensor(A));self.lin = nn.Linear(A.shape[1], 96)
        self.mlp = nn.Sequential(nn.Linear(A.shape[1], 64), nn.GELU(), nn.Dropout(.2), nn.Linear(64, 96))
        self.none = nn.Parameter(torch.tensor(none_row))

    def forward(self):return torch.cat([self.lin(self.A) + self.mlp(self.A), self.none[None]], 0)


def distill(true_cards, A, head, packed, held, epochs=60, seed=0):
    torch.manual_seed(seed)
    th = TorchHead(head);tab = AttrTable(A, true_cards[-1])
    pools, flags, opts = packed;T = torch.tensor(true_cards)
    # training: the held-out cards are removed from every option list and pool (they do not exist yet)
    hid = torch.tensor(np.flatnonzero(held))
    pools = pools.masked_fill(torch.isin(pools, hid), -1);opts = opts.masked_fill(torch.isin(opts, hid), -1)
    keep = (opts >= 0).sum(1) >= 2
    with torch.no_grad():target = torch.softmax(th(T, pools, flags, opts), 1)
    idx = torch.nonzero(keep)[:, 0]
    opt = torch.optim.AdamW(tab.parameters(), lr=3e-3, weight_decay=3e-2)
    for ep in range(epochs):
        tab.train()
        for b in idx[torch.randperm(len(idx))].split(512):
            z = th(tab(), pools[b], flags[b], opts[b])
            loss = -(target[b] * torch.log_softmax(z, 1)).sum(1).mean() + 1e-3 * (tab.lin.weight ** 2).sum()
            opt.zero_grad();loss.backward();opt.step()
    tab.eval()
    with torch.no_grad():return tab().numpy()


def main_distill(corpus, out, folds=8):
    keys, owners, heads = load_head()
    cat = json.loads((Path(corpus) / 'catalog.json').read_text(encoding='utf8'))['cards']
    akeys, cols, A, _ = dva.attributes({k: cat[k] for k in keys});A = A[[akeys.index(k) for k in keys]]
    ids, dec = decisions(corpus, keys, owners)
    rng = np.random.default_rng(0);fold = rng.permutation(len(keys)) % folds
    report = dict(cards=len(keys), decisions=len(dec), folds=folds, method='distill through head (KL to the true head over options)')
    for side in SIDES:
        head = heads[side];packed = pack(dec, ids, owners, side);pools, flags, opts = packed
        th = TorchHead(head);T = torch.tensor(head['cards'])
        with torch.no_grad():zt = th(T, pools, flags, opts)
        best = zt.argmax(1);best_id = opts[torch.arange(len(best)), best]
        res = {m: dict(top1=0, n=0, rank=[], kl=[]) for m in ('encoded', 'mean', 'hand_init')}
        for f in range(folds):
            held = fold == f
            enc = distill(head['cards'], A, head, packed, held, seed=f)
            mean = head['cards'].copy()
            for i in np.flatnonzero(held):mean[i] = head['cards'][:len(keys)][(~held) & (np.asarray(owners) == owners[i])].mean(0)
            encd = head['cards'].copy();encd[np.flatnonzero(held)] = enc[np.flatnonzero(held)]
            # decisions where the true head's choice is a held-out card of this fold
            sel = torch.tensor([int(b) < len(keys) and bool(held[int(b)]) for b in best_id])
            for m, tab in (('encoded', encd), ('mean', mean)):
                with torch.no_grad():z = th(torch.tensor(tab), pools[sel], flags[sel], opts[sel])
                r = (z > z.gather(1, best[sel][:, None])).sum(1) + 1
                res[m]['top1'] += int((r == 1).sum());res[m]['n'] += int(sel.sum());res[m]['rank'] += r.tolist()
                p, q = torch.softmax(zt[sel], 1), torch.log_softmax(z, 1)
                res[m]['kl'] += (p * (torch.log(p.clamp_min(1e-12)) - q)).sum(1).tolist()
            print(side, 'fold', f, {m: (v['top1'], v['n']) for m, v in res.items() if v['n']}, flush=True)
        report[side] = {m: dict(top1=v['top1'] / max(1, v['n']), median_rank=float(np.median(v['rank'])), top8=float(np.mean(np.asarray(v['rank']) <= 8)),
                                kl=float(np.mean(v['kl'])), n=v['n']) for m, v in res.items() if v['n']}
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    import sys
    if '--distill' in sys.argv:sys.argv.remove('--distill');main_distill(sys.argv[1], sys.argv[2])
    else:main()
