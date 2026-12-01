from study import *
import random
CARDS=['zombie:黑路障僵尸','zombie:路灯花僵尸','zombie:盾卫僵尸','zombie:钩索僵尸']
def main():
    initialize()
    old={};exclude=set()
    for f in sorted((NIGHT/'drafts').glob('*.gz')):
        for sc in gzread(f):
            exclude.update(games.signatures(sc))
            if f.name.endswith('-train.json.gz'):old[sc['seed']]=sc
    for g in list(gzread(OLD/'cohorts.json.gz').values())+[gzread(OLD/'extra-cohort.json.gz')]:
        for sc in g:exclude.update(games.signatures(sc))
    for f in (TRANSFER/'openings').glob('*/opening.json'):exclude.update(games.signatures(read(f)))
    archive={gzread(f)['seed']:f.name for f in (NIGHT/'train').glob('*.gz')}
    rng=random.Random(79051201);candidates=[s for s in old.values() if s['seed'] in archive];rng.shuffle(candidates)
    names=sorted(CARDS,key=lambda c:sum(c in s['decks']['zombie'] for s in candidates))
    bins={c:[] for c in names};used=set()
    for i in range(48):
        for c in names:
            s=next(s for s in candidates if c in s['decks']['zombie'] and s['seed'] not in used)
            used.add(s['seed']);bins[c].append(dict(s,target=c,archive=archive[s['seed']],start=[12,34,64,95][i%4]))
    train=[bins[c][i] for i in range(48) for c in names]
    gzsave(OUT/'train-openings.gz',train)
    test=[];counts=Counter()
    def draft(seed):
        return games.prepare.draft(seed,RELEASE,games.HEADS,probabilities=(.29,.20,.15,.12,.09,.07,.05,.03),anchor_native=True)
    with ThreadPoolExecutor(5) as pool:
        for offset in range(0,5000,15):
            for s in pool.map(draft,range(112400000+offset,112400015+offset)):
                if s is None:continue
                sig=games.signatures(s);sled=SLED in s['decks']['zombie']
                if not exclude.isdisjoint(sig) or counts[sled]>=(16 if sled else 24):continue
                # Fixed public draft order is also the inference rule for deployment.
                card=next((c for c in s['decks']['zombie'] if c in CARDS),'')
                test.append(dict(s,target=card,start=34));counts[sled]+=1;exclude.update(sig)
            if len(test)==40:break
    assert len(test)==40
    gzsave(OUT/'blind-openings.gz',test)
    save(OUT/'design.json',dict(time=timestamp(),version=VERSION,train=sha(OUT/'train-openings.gz'),blind=sha(OUT/'blind-openings.gz'),
        training_seeds=192,blind_seeds=40,blind_nonsled=24,blind_with_sled=16,cards=CARDS,regular=600,extended=1200,
        compare=['r22','spawn','flags','both'],plant_opponent='r22',split='blind seeds and both complete side deck signatures disjoint from all earlier cohorts',
        retry='If fewer than six non-sled opposite pairs or fewer than two distinct paired card types, sample one additional timing on the same 192 training seeds before opening blind outcomes.',
        scope='network learns red and blue sites and unit assignments from r22 public play, and a separate spawn policy from terminal counterfactuals',
        disk_limit_gib=2,free_floor_gib=40))
if __name__=='__main__':main()

