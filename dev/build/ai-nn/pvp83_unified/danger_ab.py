"""Paired A/B of the danger veto: same opening, one side's hero gets the veto, the other side
plays the shipped AI; baseline is the same game with both sides shipped-equivalent.

  python danger_ab.py OUT NET SEED0 PAIRS THRESHOLD TRAVEL [JOBS]
Prints per-side panels: wins, only-wins (sign test), hero damage taken, vetoes, timeouts.
"""
from pathlib import Path
import json
import math
import os
import sys
import time

os.environ.setdefault('PVP80_STUDY_OUT', 'C:/Users/xiech/Downloads/PVZ_rougePvP_native/test_results/ai-pvp82-r2')
os.environ.setdefault('PVP80_VERSION', '1.6.0.82-typed.20261205-r2')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from copy import deepcopy  # noqa: E402
import danger_data as dd  # noqa: E402


def sign_p(a, b):
    n = a + b
    if n == 0:return 1.
    k = min(a, b);return min(1., 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def main():
    out, net, seed0, pairs, threshold, travel = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6])
    jobs = int(sys.argv[7]) if len(sys.argv) > 7 else 2
    import unified_study as u
    from concurrent.futures import ThreadPoolExecutor
    e = u.e;e.prepare()
    out = Path(out);out.mkdir(parents=True, exist_ok=True)
    base = u.base_bundle()
    ship = {s: u.shipped_net(base, s) for s in u.SIDES}
    e.save(out / 'shipped.json', u.bundle_for(base, ship, 'shipped-equivalent'))
    for side in u.SIDES:
        cand = deepcopy(ship)
        if os.environ.get('DANGER_AB_CROSS') == '1':   # cross-floor: veto over every reachable spot, ladders included
            cand[side]['move']['cross'] = dict(threshold=threshold, travel=travel, w=[0.] * 5, reach=8., radius=10., decide=True)
        else:cand[side]['move']['danger'] = dict(threshold=threshold, travel=travel)
        e.save(out / f'veto-{side}.json', u.bundle_for(base, cand, f'danger-veto-{side}'))
    u.ranker()
    rows_path = out / 'ab.jsonl'
    done = {(r['seed'], r['side']) for r in map(json.loads, rows_path.read_text(encoding='utf8').splitlines())} if rows_path.exists() else set()
    env = {'PVZ_DANGER_NET': str(net)}

    def one(k):
        side = u.SIDES[k % 2]
        sc, _ = u.opening(seed0 + k)
        if (sc['seed'], side) in done:return
        with e.games.corpus(sc) as p:
            a = dd.game(u, p, sc, out / 'shipped.json', 600, env)
            b = dd.game(u, p, sc, out / f'veto-{side}.json', 600, env)
        row = dict(seed=sc['seed'], side=side, shipped=a, veto=b)
        with open(rows_path, 'a', encoding='utf8') as f:f.write(json.dumps(row) + '\n')
        print(k, side, a['regular'], b['regular'], b['mover'].get(side, {}).get('vetoes'), b['mover'].get(side, {}).get('cross_floor_routes'), flush=True)

    with ThreadPoolExecutor(jobs) as pool:list(pool.map(one, range(2 * pairs)))
    u.close_ranker()
    summarize(rows_path)


def summarize(rows_path):
    rows = [json.loads(l) for l in Path(rows_path).read_text(encoding='utf8').splitlines()]
    for side in ('plant', 'zombie'):
        r = [x for x in rows if x['side'] == side]
        if not r:continue
        ws = sum(x['shipped']['regular'] == side for x in r);wv = sum(x['veto']['regular'] == side for x in r)
        so = sum(x['shipped']['regular'] == side and x['veto']['regular'] != side for x in r)
        vo = sum(x['veto']['regular'] == side and x['shipped']['regular'] != side for x in r)
        dmg = lambda g: g['mover'].get(side, {}).get('damage', 0)
        same = sum(x['shipped']['digest'] == x['veto']['digest'] for x in r)
        print(f"{side}: pairs {len(r)} shipped wins {ws} veto wins {wv} only s:v {so}:{vo} p={sign_p(so, vo):.3f} "
              f"same {same} damage s/v {sum(dmg(x['shipped']) for x in r) / len(r):.1f}/{sum(dmg(x['veto']) for x in r) / len(r):.1f} "
              f"vetoes {sum(x['veto']['mover'].get(side, {}).get('vetoes', 0) for x in r) / len(r):.1f} "
              f"timeouts s/v {sum(x['shipped']['regular'] == 'T' for x in r)}/{sum(x['veto']['regular'] == 'T' for x in r)}")


if __name__ == '__main__':
    if sys.argv[1] == 'summary':summarize(sys.argv[2])
    else:main()
    os._exit(0)
