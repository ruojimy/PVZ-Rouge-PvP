"""PvP82 deck -> outcome corpus for the attribute-encoded draft work (generalization step 2).

Every unified run (day / night / day-gate) played games on openings drafted by the shipped draft
head ('top8' sampling, native ranked rules, 7+7 slots, 家院). The receipts keep the seed only, so
the opening is re-drafted from the seed (deterministic) to recover decks and bans. Each game keeps
its battle setup (which seat ran a variant, versus r22 or the shipped AI) and its 600 s result.

  python draft_corpus.py build OUT [JOBS]      -> OUT/catalog.json, OUT/openings.jsonl, OUT/games.jsonl
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import threading

os.environ.setdefault('PVP80_STUDY_OUT', 'C:/Users/xiech/Downloads/PVZ_rougePvP_native/test_results/ai-pvp82-r2')
os.environ.setdefault('PVP80_VERSION', '1.6.0.82-typed.20261205-r2')
sys.path.insert(0, str(Path(__file__).resolve().parent))
RUNS = ('day-20261206', 'night-cross-20261207', 'day-gate-20261207')


def catalog(out):
    import unified_study as u
    from build_fast_room import EXE as ROOM
    path = out / 'catalog.json'
    if path.exists():return
    p = subprocess.Popen([ROOM], cwd=u.e.RELEASE, stdin=-1, stdout=-1, stderr=-1)
    p.stdin.write(b'{"op":"catalog"}\n');p.stdin.flush();line = p.stdout.readline();p.stdin.close();p.wait(10)
    path.write_text(json.dumps(json.loads(line), ensure_ascii=False), encoding='utf8')


def games():
    import unified_study as u
    rows = []
    for run in RUNS:
        for f in sorted((u.STUDY / run).glob('round-*/*.gz')):
            if f.name not in ('collect.gz', 'blind.gz'):continue
            for x in u.e.get(f):
                g = x['game']
                variant = 'shipped' if x.get('arm') == 0 else 'variant'
                rows.append(dict(run=run, round=f.parent.name, phase=f.stem, seed=x['seed'], side=x['side'], foe=x['foe'], variant=variant,
                                 regular=g['regular'], extended=g['extended'], end=g['end'], hp=g['hp']))
    return rows


def build(out, jobs=2):
    import unified_study as u
    from concurrent.futures import ThreadPoolExecutor
    out = Path(out);out.mkdir(parents=True, exist_ok=True)
    u.e.prepare();catalog(out)
    rows = games()
    with open(out / 'games.jsonl', 'w', encoding='utf8') as f:
        for r in rows:f.write(json.dumps(r, ensure_ascii=False) + '\n')
    done = {json.loads(l)['seed'] for l in (out / 'openings.jsonl').read_text(encoding='utf8').splitlines()} \
        if (out / 'openings.jsonl').exists() else set()
    seeds = sorted({r['seed'] for r in rows} - done)
    print('games', len(rows), 'openings to draft', len(seeds), 'done', len(done), flush=True)
    u.ranker();lock = threading.Lock()

    def one(seed):
        sc, _ = u.opening(seed)
        assert sc['seed'] == seed
        row = dict(seed=seed, decks=sc['decks'], bans=sc['bans'], history=sc.get('draft_history'))
        with lock, open(out / 'openings.jsonl', 'a', encoding='utf8') as f:f.write(json.dumps(row, ensure_ascii=False) + '\n')

    with ThreadPoolExecutor(jobs) as pool:list(pool.map(one, seeds))
    u.close_ranker()


if __name__ == '__main__':
    if sys.argv[1] == 'build':build(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 2)
    os._exit(0)
