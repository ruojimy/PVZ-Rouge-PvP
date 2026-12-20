"""Diverse PvP82 draft corpus (deck -> outcome) for full-layer draft-head training.

Supervisor study module (PVP80_STUDY_MODULE=draft_diverse, run by pvp80_r1/night_until_ten.py).
Each round drafts DRAFT_PER_ROUND openings with the native ranked room (胜率模式, 7+7 slots, 家院,
native rotation/ban rules). Per opening an exploration rate x ~ U(DRAFT_EXPLORE_LO, DRAFT_EXPLORE_HI)
is drawn; at each draft action, with probability x the card is drawn uniformly from every legal offer
(ban actions may also pass), otherwise from the shipped head's top-8 with the usual 'top8' weights.
Each opening is then played once, shipped battle AI on both seats, to DRAFT_LIMIT seconds
(regular = 600 s ranked result). Rows keep decks, bans, full history, per-step exploration flags/ranks
and the result, so the corpus can be read without re-drafting.

refit / blind phases are bookkeeping only (supervisor protocol); result.json summarises coverage.
"""
from pathlib import Path
from collections import Counter
import json
import os
import random
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import unified_study as u  # noqa: E402
from unified_study import e, SIDES, sha  # noqa: E402

STUDY = u.STUDY
PER_ROUND = int(os.environ.get('DRAFT_PER_ROUND', '48'))
LO = float(os.environ.get('DRAFT_EXPLORE_LO', '.15'))
HI = float(os.environ.get('DRAFT_EXPLORE_HI', '.6'))
LIMIT = int(os.environ.get('DRAFT_LIMIT', '600'))
ANCHOR = os.environ.get('DRAFT_ANCHOR', '')
SPOTLIGHT = {k.strip() for k in os.environ.get('DRAFT_SPOTLIGHT', '').split(',') if k.strip()}
SPOTLIGHT_PRIORITY = {k.strip() for k in os.environ.get('DRAFT_SPOTLIGHT_PRIORITY', '').split(',') if k.strip()}
SPOTLIGHT_PROB = float(os.environ.get('DRAFT_SPOTLIGHT_PROB', '0'))
if os.environ.get('DRAFT_SPOTLIGHT_FILE'):
    _sf = json.loads(Path(os.environ['DRAFT_SPOTLIGHT_FILE']).read_text(encoding='utf8'))
    SPOTLIGHT |= set(_sf.get('spotlight', []))
    SPOTLIGHT_PRIORITY |= set(_sf.get('priority', []))
    if not SPOTLIGHT_PROB and 'prob' in _sf:
        SPOTLIGHT_PROB = float(_sf['prob'])
WEIGHTS = [.29, .20, .15, .12, .09, .07, .05, .03]
D = REC = None
SEEDS = {'collect': int(os.environ.get('DRAFT_SEED', '981000000')), 'blind': 0}
BLIND_STYLE = ANCHOR_DRIFT = PARENT = None
_SCORER = None
_ANCHOR_PAIR = None


def _policy():
    global _ANCHOR_PAIR
    if not ANCHOR:
        return e.BASE
    if _ANCHOR_PAIR is None:
        p = Path(ANCHOR)
        _ANCHOR_PAIR = (p, e.games.prepare.load_heads(p))
    return _ANCHOR_PAIR


def _ranker():
    global _SCORER
    if not ANCHOR:
        return u.ranker()
    if _SCORER is None:
        from gpu_draft import DraftScorer
        _SCORER = DraftScorer()
    return _SCORER


def offers(heads, a):
    keys, ids, owners = heads[1:]
    target = a.get('target', a['category']);ban = a['kind'] == 'ban'
    return [k for k, o in zip(keys, owners) if o == target and (not ban or (a['category'] == 'secret') == k.startswith(('secret:', 'zsecret:')))]


def draft(seed, explore):
    from build_fast_room import EXE as ROOM
    jd = e.draft_api;bundle, heads = _policy();ranker = _ranker()
    env = {**os.environ, 'PVZ_RANKED_FAST_HEADS': str(bundle)}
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
                side = a['side'];ban = a['kind'] == 'ban'
                opts = ranker.options(ask, bundle, heads, st, a, len(WEIGHTS), [])
                top = opts['top'];first = top[0]
                if rng.random() < explore:
                    cand = offers(heads, a)
                    legal = ask('legal', keys=cand, count=len(cand)) if cand else []
                    pool = list(legal) + ([None] if ban and None in top else [])
                    if not ban and SPOTLIGHT and SPOTLIGHT_PROB > 0 and rng.random() < SPOTLIGHT_PROB:
                        prio = [k for k in legal if k in SPOTLIGHT_PRIORITY]
                        hits = [k for k in legal if k in SPOTLIGHT]
                        if prio and rng.random() < 0.25:
                            key = prio[rng.randrange(len(prio))];how = 'spotlight_prio';n = len(prio)
                        elif hits:
                            key = hits[rng.randrange(len(hits))];how = 'spotlight';n = len(hits)
                        else:
                            key = pool[rng.randrange(len(pool))] if pool else first;how = 'uniform';n = len(pool)
                    else:
                        key = pool[rng.randrange(len(pool))] if pool else first;how = 'uniform';n = len(pool)
                    rank = top.index(key) + 1 if key in top else None
                else:
                    level = [sum(WEIGHTS[:i + 1]) for i in range(len(top))]
                    x = rng.random() * level[-1];rank = 1 + next(i for i, v in enumerate(level) if x < v)
                    key = top[rank - 1];how = 'top8';n = len(top)
                trace.append(dict(side=side, kind=a['kind'], stage=a['stage'], first=first, rank=rank, card=key, how=how, offers=n))
                st = ask('act', key=key)
            rules = st['rules'];hist = st['history']
            assert rules['build'] == jd.VERSION and rules['ranked'] and not rules['extra_slot'] and rules['plant_slots'] == rules['zombie_slots'] == 7
            if st.get('battle_error'):return None, st['battle_error']
            assert len(hist) == 30 and all(r['step'] == i + 1 and all(r[k] == trace[i][k] for k in ('side', 'card', 'kind', 'stage')) for i, r in enumerate(hist))
            assert st['bans'] == [r['card'] for r in hist if r['kind'] == 'ban' and r['card'] is not None]
            return dict(seed=seed, map='家院', weather='clear', night=False, terrain_hash=st['terrain']['terrain_hash'] if 'terrain' in st else None,
                        rules=rules, decks=st['decks'], bans=st['bans'], draft_history=hist, sampling=trace), None
        finally:room.stdin.close()


def opening(seed, explore):
    rejected = []
    for offset in range(12):
        s = seed + 1000000 * offset
        sc, err = draft(s, explore)
        if not err:return sc, rejected
        rejected.append([s, str(err)[:200]])
    raise ValueError((seed, rejected))


def collect(workdir, folder):
    pool = u.pool_setup(workdir, 'collect');_policy();_ranker();r = u.round_index(folder)

    def run(j):
        label = f'game-{j:03}'
        receipt = REC / (label + '.gz')
        if receipt.exists():return e.get(receipt)
        seed = SEEDS['collect'] + r * 1000 + j
        explore = random.Random(seed ^ 0x5EED).uniform(LO, HI)
        sc, rejected = opening(seed, explore)
        row = dict(label=label, seed=sc['seed'], explore=explore, rejected=rejected, decks=sc['decks'], bans=sc['bans'],
                   history=sc['draft_history'], sampling=sc['sampling'])
        try:
            with e.games.corpus(sc) as p:
                g = u.game(p, sc, None, '', LIMIT)
            row['game'] = {k: g[k] for k in ('regular', 'extended', 'end', 'hp', 'digest', 'deploy', 'decisions')}
        except Exception as exc:   # an odd deck the battle AI cannot play is itself data; keep the opening
            row['error'] = str(exc)[-600:]
        e.write_receipt(receipt, row)
        return row

    rows = pool.collect(run, [(j,) for j in range(PER_ROUND)], int(os.environ.get('PVP80_LANES', '8')))
    e.write_receipt(folder / 'collect.gz', sorted(rows, key=lambda x: x['label']))


def worker(phase, workdir, *, count=4, rotation=None, fresh_files=None, revision=None, on_budget=None):
    import cool_pool as pool
    from native_budget import NativeBudget
    from build_fast_room import EXE as ROOM
    cfg = e.read(workdir / 'limits.json')
    pool.restrict_worker(cfg)
    e.WORK = workdir / 'scratch'
    programs = [e.BIN / (n + '.exe') for n in ('event_match', 'reference_match', 'native_cold_export', 'ranked_draft_room')]
    e.NATIVE_BUDGET = NativeBudget(cfg, [*programs, ROOM, u.EXE])
    if on_budget is not None:on_budget(e.NATIVE_BUDGET)
    e.games.native_popen = e.NATIVE_BUDGET.popen;e.games.native_run = e.NATIVE_BUDGET.run
    e.prepare()
    assert sha(u.EXE) == e.read(e.OUT / 'build-unified.json')['event_match']
    folder = workdir.parent
    global REC
    REC = folder / 'receipts';REC.mkdir(exist_ok=True);u.REC = REC
    try:
        if phase == 'collect':collect(workdir, folder)
        elif phase == 'refit':e.save(folder / 'refit.json', dict(round=u.round_index(folder), bookkeeping=True))
        else:e.write_receipt(folder / 'blind.gz', [])
    finally:u.close_ranker()


def round_result(folder):
    rows = e.get(folder / 'collect.gz')
    played = [x for x in rows if 'game' in x]
    steps = [s for x in rows for s in x['sampling']]
    off = [s for s in steps if s['rank'] is None or s['rank'] > 8]
    cards = Counter(k for x in rows for s in SIDES for k in x['decks'][s])
    e.save(folder / 'result.json', dict(
        at=e.timestamp(), round=u.round_index(folder), openings=len(rows), played=len(played), errors=len(rows) - len(played),
        regular=dict(Counter(x['game']['regular'] for x in played)), explored_steps=sum(s['how'] != 'top8' for s in steps),
        spotlight_steps=sum(s['how'].startswith('spotlight') for s in steps),
        pvp83_new={k: cards[k] for k in ('secret:透视', 'zsecret:腐化', 'plant:玉米加农炮', 'zombie:气球僵尸', 'zombie:矿工僵尸')},
        outside_top8=len(off), steps=len(steps), distinct_deck_cards=len(cards),
        mean_explore=sum(x['explore'] for x in rows) / max(1, len(rows)), blind={}))
