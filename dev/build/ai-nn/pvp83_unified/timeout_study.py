"""Uncapped-time experiment: replay the openings whose shipped-vs-shipped (or shipped-vs-r22) game
timed out at 600 s in the day-run blind panels, with a long time limit and a read-only timeline
(PVZ_TIMELINE, every 10 s per seat), to see what both sides do after the regular time and how
the game ends (deathmatch from 420 s; the plant gains hydroponics in deathmatch).

  python timeout_study.py run OUT LIMIT [JOBS] [MAX]
  python timeout_study.py summary OUT
"""
from pathlib import Path
import json
import os
import sys

os.environ.setdefault('PVP80_STUDY_OUT', 'C:/Users/xiech/Downloads/PVZ_rougePvP_native/test_results/ai-pvp82-r2')
os.environ.setdefault('PVP80_VERSION', '1.6.0.82-typed.20261205-r2')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
DAY = Path(os.environ['PVP80_STUDY_OUT']) / 'unified' / 'day-20261206'


def timeout_openings():
    import unified_study as u
    seen = {}
    for f in sorted(DAY.glob('round-*/blind.gz')):
        for x in u.e.get(f):
            if x['arm'] == 0 and x['game']['regular'] == 'T':
                pure = x['game'].get('pure', '')
                seen[(x['seed'], pure)] = dict(seed=x['seed'], pure=pure, side=x['side'], foe=x['foe'],
                                               extended_1200=x['game']['extended'], end_1200=x['game']['end'])
    return list(seen.values())


def run(out, limit, jobs=2, cap=None):
    import unified_study as u
    from concurrent.futures import ThreadPoolExecutor
    e = u.e;e.prepare()
    out = Path(out);(out / 'timelines').mkdir(parents=True, exist_ok=True)
    base = u.base_bundle()
    bundle = out / 'shipped-equivalent.json'
    e.save(bundle, u.bundle_for(base, {s: u.shipped_net(base, s) for s in u.SIDES}, 'timeout-study'))
    todo = timeout_openings()[:cap]
    (out / 'openings.json').write_text(json.dumps(todo, indent=1), encoding='utf8')
    done = {(r['seed'], r['pure']) for r in map(json.loads, (out / 'games.jsonl').read_text(encoding='utf8').splitlines())} \
        if (out / 'games.jsonl').exists() else set()
    u.ranker()

    def one(o):
        if (o['seed'], o['pure']) in done:return
        sc, _ = u.opening(o['seed'])
        assert sc['seed'] == o['seed']
        tl = out / 'timelines' / f"{o['seed']}-{o['pure'] or 'shipped'}.jsonl"
        if tl.exists():tl.unlink()
        with e.games.corpus(sc) as p:
            env = dict(os.environ, PVZ_TIMELINE=str(tl))
            g = game(u, p, sc, bundle, o['pure'], limit, env)
        row = dict(o, **g, timeline=tl.name)
        with open(out / 'games.jsonl', 'a', encoding='utf8') as f:f.write(json.dumps(row) + '\n')
        print(o['seed'], o['pure'], g['regular'], g['extended'], round(g['end']), flush=True)

    with ThreadPoolExecutor(jobs) as pool:list(pool.map(one, todo))
    u.close_ranker()


def game(u, p, sc, bundle, pure, limit, env):
    e = u.e
    dest = p / 'out.jsonl'
    cmd = [u.EXE, '--corpus', p, '--id', '000', '--out', dest, '--no-records', '--digest-every', '0',
           '--limit-seconds', str(limit), '--control-hz', '15']
    env = dict(env, PVZ_AI_POLICY=str(e.SHIPPED), PVZ_STUDY_PURE_R22=pure, PVZ_UNIFIED_POLICY=str(bundle))
    proc = e.games.native_run(cmd, cwd=e.RELEASE, env=env, capture_output=True, timeout=6000)
    if proc.returncode:raise RuntimeError((sc['seed'], proc.returncode, proc.stderr.decode('utf8', 'replace')[-600:]))
    h, f = map(json.loads, dest.read_bytes().splitlines())
    dest.unlink()
    from run_games import result_at
    return dict(regular=result_at(f['regular']), extended=result_at(f), end=f['time'], hp=f['hp'], digest=f['log_sha256'])


def summary(out):
    out = Path(out)
    rows = [json.loads(l) for l in (out / 'games.jsonl').read_text(encoding='utf8').splitlines()]
    import collections
    print('games', len(rows), 'results', collections.Counter(r['extended'] for r in rows))
    ends = sorted(round(r['end']) for r in rows);print('end times', ends)
    for r in rows[:60]:
        tl = [json.loads(l) for l in (out / 'timelines' / r['timeline']).read_text(encoding='utf8').splitlines()]
        by = {s: [x for x in tl if x['seat'] == s] for s in ('plant', 'zombie')}
        hyd = next((x['t'] for x in by['plant'] if x['hydro']), None)
        dm = next((x['t'] for x in by['plant'] if x['dm']), None)
        pick = lambda s, t: min(by[s], key=lambda x: abs(x['t'] - t)) if by[s] else {}
        snap = lambda t: {s: (round(pick(s, t).get('hp', 0)), pick(s, t).get('mobile'), pick(s, t).get('static'), round(pick(s, t).get('res', 0)))
                          for s in ('plant', 'zombie')}
        print(r['seed'], r['pure'] or 'shipped', r['extended'], round(r['end']), 'dm', dm, 'hydro', hyd,
              '600:', snap(600), 'end:', snap(r['end']))


if __name__ == '__main__':
    if sys.argv[1] == 'run':
        run(sys.argv[2], float(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 2, int(sys.argv[5]) if len(sys.argv) > 5 else None)
        os._exit(0)
    else:summary(sys.argv[2])
