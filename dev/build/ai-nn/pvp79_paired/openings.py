"""Freeze all cohorts before any new match outcomes are read."""
from setup_study import *
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import games

def main():
    assert not (OUT/'cohorts.json.gz').exists()
    games.initialize()
    old={};excluded=set();seeds=set()
    for f in sorted((NIGHT/'drafts').glob('*.json.gz')):
        for sc in gzread(f):
            excluded.update(games.signatures(sc));seeds.add(sc['seed'])
            if f.name.endswith('-train.json.gz'):old[sc['seed']]=sc
    for f in (TRANSFER/'openings').glob('*/opening.json'):
        sc=read(f);excluded.update(games.signatures(sc));seeds.add(sc['seed'])
    archived=[old[gzread(f)['seed']] for f in sorted((NIGHT/'train').glob('*.gz'))]
    # Reuse only archived training drafts for additional examples. Prefer the sled
    # because the previous held-out diagnosis specifically concerned that card.
    sled='zombie:雪橇车小队'
    focused=[s for s in archived if sled in s['decks']['zombie']][:80]
    groups={'augment':focused}
    def draft(seed):
        return games.prepare.draft(seed,RELEASE,games.HEADS,anchor_native=True)
    with ThreadPoolExecutor(8) as pool:
        for name,first,count in [('match',110100000,24),('pair-blind',110200000,64)]:
            cohort=[];i=0
            while len(cohort)<count:
                for sc in pool.map(draft,range(first+i,first+i+16)):
                    if sc is None or sc['seed'] in seeds:continue
                    if name=='pair-blind' and sled not in sc['decks']['zombie']:continue
                    sig=games.signatures(sc)
                    if any(k in excluded for k in sig):continue
                    cohort.append(sc);excluded.update(sig);seeds.add(sc['seed'])
                    if len(cohort)==count:break
                i+=16
            groups[name]=cohort
            print(name,len(cohort),'candidate seeds scanned',i,flush=True)
    gzsave(OUT/'cohorts.json.gz',groups)
    save(OUT/'plan.json',dict(version=VERSION,freeze=sha(OUT/'cohorts.json.gz'),time=__import__('common').timestamp(),
        counts={k:len(v) for k,v in groups.items()},split='distinct seeds and both side deck signatures across blind, matchup and archived sets',
        regular=600,extended=1200,match_opponents=['r22','macro','zombie-final'],
        arms=['r22','plant-early','plant-final'],zombie_training='archived training plus focused same-prefix counterfactuals',
        strict_pair='same card on two distinct seeds; successful immediate deploy flips plant -> zombie on one and zombie -> plant on the other at 600s',
        sampling='first legal at exact 16.4 seconds and from 64 seconds; simultaneous baseline, up to two focused attempts per seed, fixed in advance',
        natural='match cohort, first eligible standard event, zombie paired and previous zombie vs r22 plant, one possible tactical intervention',
        disk_limit_gib=2,reserve_gib=40,workers=8))
if __name__=='__main__':main()

