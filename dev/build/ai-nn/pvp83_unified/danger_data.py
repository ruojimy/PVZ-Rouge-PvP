"""Danger-map data: research games that log the hero's surroundings and real hp losses.

Both seats play the shipped-equivalent unified bundle (identical to the released AI), with
PVZ_DANGER_EXPLORE making each hero occasionally walk to a random reachable spot so the data
covers positions r22 would avoid. Every 0.5 s each hero's own position is logged by danger.inc.

  python danger_data.py collect OUT GAMES SEED0 [EXPLORE] [JOBS]   -> OUT/games/*.bin + games.jsonl
  python danger_data.py pack OUT                                     -> OUT/data.npz
"""
from pathlib import Path
import json
import os
import struct
import sys
import time

os.environ.setdefault('PVP80_STUDY_OUT', 'C:/Users/xiech/Downloads/PVZ_rougePvP_native/test_results/ai-pvp82-r2')
os.environ.setdefault('PVP80_VERSION', '1.6.0.82-typed.20261205-r2')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402

HORIZON = 2.0
EVERY = 0.5


def game(u, p, sc, bundle_path, limit, extra_env):
    e = u.e
    dest = p / 'out.jsonl'
    cmd = [u.EXE, '--corpus', p, '--id', '000', '--out', dest, '--no-records', '--digest-every', '0',
           '--limit-seconds', str(limit), '--control-hz', '15']
    env = dict(os.environ, PVZ_AI_POLICY=str(e.SHIPPED), PVZ_STUDY_PURE_R22='', PVZ_UNIFIED_POLICY=str(bundle_path), **extra_env)
    proc = e.games.native_run(cmd, cwd=e.RELEASE, env=env, capture_output=True, timeout=1500)
    if proc.returncode:raise RuntimeError((sc['seed'], proc.returncode, proc.stderr.decode('utf8', 'replace')[-600:]))
    h, f = map(json.loads, dest.read_bytes().splitlines())
    dest.unlink()
    from run_games import result_at
    return dict(seed=sc['seed'], regular=result_at(f['regular']), end=f['time'], hp=f['hp'], digest=f['log_sha256'],
                mover=f.get('mover', {}))


def collect(out, games, seed0, explore=0.1, jobs=2, limit=600, veto_net=None, threshold=.15):
    """With veto_net, odd games run both heroes under the danger veto (on-policy data: the
    states the veto policy itself visits get labelled, against counterfactual bias)."""
    import unified_study as u
    from concurrent.futures import ThreadPoolExecutor
    e = u.e
    e.prepare()
    out = Path(out);(out / 'games').mkdir(parents=True, exist_ok=True)
    base = u.base_bundle()
    bundle = out / 'shipped-equivalent.json'
    e.save(bundle, u.bundle_for(base, {s: u.shipped_net(base, s) for s in u.SIDES}, 'danger-data'))
    veto_bundle = out / 'veto-both.json'
    cross = os.environ.get('DANGER_CROSS') == '1'   # cross-floor: explore every reachable spot, veto over all of them
    if cross:
        nets = {s: u.shipped_net(base, s) for s in u.SIDES}
        for s in u.SIDES:nets[s]['move']['cross'] = dict(threshold=1e9, travel=.02, w=[0.] * 5, reach=8., radius=10., decide=False)
        e.save(bundle, u.bundle_for(base, nets, 'danger-data-cross'))
    if veto_net:
        nets = {s: u.shipped_net(base, s) for s in u.SIDES}
        for s in u.SIDES:
            if cross:nets[s]['move']['cross'] = dict(threshold=threshold, travel=.02, w=[0.] * 5, reach=8., radius=10., decide=True)
            else:nets[s]['move']['danger'] = dict(threshold=threshold, travel=.02)
        e.save(veto_bundle, u.bundle_for(base, nets, 'danger-data-veto'))
    u.ranker()
    done = {json.loads(l)['seed'] for l in (out / 'games.jsonl').read_text(encoding='utf8').splitlines()} \
        if (out / 'games.jsonl').exists() else set()

    def one(k):
        sc, _ = u.opening(seed0 + k)
        if sc['seed'] in done:return None
        log = out / 'games' / f"{sc['seed']}.bin"
        t = time.time()
        with e.games.corpus(sc) as p:
            veto = bool(veto_net) and k % 2 == 1
            env = {'PVZ_DANGER_LOG': str(log), 'PVZ_DANGER_EXPLORE': str(explore)}
            if veto:env['PVZ_DANGER_NET'] = str(veto_net)
            if veto and cross:env['PVZ_DANGER_EXPLORE_CROSS'] = '1'
            g = game(u, p, sc, veto_bundle if veto else bundle, limit, env)
        g.update(log=log.name, explore=explore, veto=veto, seconds=round(time.time() - t, 1))
        with open(out / 'games.jsonl', 'a', encoding='utf8') as f:f.write(json.dumps(g) + '\n')
        print(k, g['seed'], g['regular'], g['end'], g['seconds'], flush=True)
        return g

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(one, range(games)))
    u.close_ranker()


# ------------------------------------------------------------------ parsing
def read_log(path):
    raw = Path(path).read_bytes()
    assert raw[:4] == b'DGR1', path
    U, C = struct.unpack('<ii', raw[4:12])
    a = np.frombuffer(raw, '<f4', offset=12)
    names = json.loads(Path(str(path) + '.behaviors.json').read_text(encoding='utf8'))
    index = {i: k for k, i in names.items()}
    head, ctx, rows, owner = [], [], [], []
    i = 0;n_samples = 0
    while i < len(a):
        h = a[i:i + 9];n = int(h[8]);i += 9
        ctx.append(a[i:i + C]);i += C
        r = a[i:i + n * (U + 1)].reshape(n, U + 1);i += n * (U + 1)
        head.append(h);rows.append(r);owner.append(np.full(n, n_samples, np.int64));n_samples += 1
    head = np.asarray(head);rows = np.concatenate(rows) if rows else np.zeros((0, U + 1), np.float32)
    behaviors = [index[int(b)] for b in rows[:, U]]
    return dict(head=head, ctx=np.asarray(ctx), rows=rows[:, :U], behaviors=behaviors, owner=np.concatenate(owner))


def labels(head):
    """Damage over the next HORIZON seconds for each sample, from the same seat's cumulative counter."""
    t, seat, dmg, alive = head[:, 0], head[:, 1], head[:, 4], head[:, 7]
    y = np.full(len(head), np.nan)
    for s in (0, 1):
        idx = np.flatnonzero(seat == s)
        ts, cum = t[idx], dmg[idx]
        j = np.searchsorted(ts, ts + HORIZON - 1e-6)
        ok = j < len(ts)
        y[idx[ok]] = cum[j[ok]] - cum[ok]
    y[alive < .5] = np.nan
    return y


def pack(out):
    out = Path(out)
    games = [json.loads(l) for l in (out / 'games.jsonl').read_text(encoding='utf8').splitlines()]
    H, X, R, B, O, Y, G = [], [], [], [], [], [], []
    offset = 0
    for gi, g in enumerate(games):
        d = read_log(out / 'games' / g['log'])
        y = labels(d['head'])
        H.append(d['head']);X.append(d['ctx']);R.append(d['rows']);B += d['behaviors'];O.append(d['owner'] + offset)
        Y.append(y);G.append(np.full(len(y), gi));offset += len(y)
    vocab = sorted(set(B))
    np.savez_compressed(out / 'data.npz', head=np.concatenate(H), ctx=np.concatenate(X), rows=np.concatenate(R),
                        behavior=np.asarray([vocab.index(b) for b in B], np.int32), owner=np.concatenate(O),
                        y=np.concatenate(Y), game=np.concatenate(G), vocab=np.asarray(vocab))
    y = np.concatenate(Y);ok = ~np.isnan(y)
    print(dict(games=len(games), samples=int(len(y)), labelled=int(ok.sum()), rows=int(sum(len(r) for r in R)),
               hit_rate=float((y[ok] > 0).mean()), mean_damage=float(y[ok].mean()), vocab=vocab))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'collect':
        collect(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5]) if len(sys.argv) > 5 else .1,
                int(sys.argv[6]) if len(sys.argv) > 6 else 2, veto_net=sys.argv[7] if len(sys.argv) > 7 else None,
                threshold=float(sys.argv[8]) if len(sys.argv) > 8 else .15)
        os._exit(0)
    elif cmd == 'pack':pack(sys.argv[2])
