"""Freeze and evaluate a separate non-sled stratum with the identical plant matrix."""
from matches import *
from collections import Counter
from common import timestamp

def prepare_extra():
    games.initialize()
    groups=gzread(OUT/'cohorts.json.gz')
    excluded=set()
    for f in (NIGHT/'drafts').glob('*.gz'):
        for sc in gzread(f):excluded.update(games.signatures(sc))
    for f in (TRANSFER/'openings').glob('*/opening.json'):excluded.update(games.signatures(read(f)))
    for cohort in groups.values():
        for sc in cohort:excluded.update(games.signatures(sc))
    count=Counter();cohort=[];i=0
    while len(cohort)<12:
        sc=games.prepare.draft(110300000+i,RELEASE,games.HEADS,probabilities=(.29,.20,.15,.12,.09,.07,.05,.03),anchor_native=True)
        i+=1
        if sc is None or 'zombie:雪橇车小队' in sc['decks']['zombie']:continue
        key='lantern' if 'zombie:路灯花僵尸' in sc['decks']['zombie'] else 'other'
        sig=games.signatures(sc)
        if count[key]>=6 or not excluded.isdisjoint(sig):continue
        count[key]+=1;cohort.append(sc);excluded.update(sig)
    gzsave(OUT/'extra-cohort.json.gz',cohort)
    save(OUT/'extra-plan.json',dict(time=timestamp(),cohort_sha256=sha(OUT/'extra-cohort.json.gz'),sampled=i,counts=count,
        purpose='separate exploratory non-sled transfer stratum decided from decks alone before reading wins',
        foes=['r22','macro','zombie-final'],plant=['r22','plant-early','plant-final'],zombie=['r22','old','new']))
def evaluate():
    import matches
    from report import results
    games.initialize();games.WORK=WORK
    cohort=gzread(OUT/'extra-cohort.json.gz')
    assert sha(OUT/'extra-cohort.json.gz')==read(OUT/'extra-plan.json')['cohort_sha256']
    assert sha(MODELS/'paired.json')==read(OUT/'fit.json')['sha256']
    matches.first_seed=-1
    def job(sc):
        target=OUT/'receipts'/('extra-'+str(sc['seed'])+'.gz')
        if target.exists():return gzread(target)
        guard_disk()
        with games.corpus(sc) as p:
            matrix=matchups(p,sc)
            candidate=brief(play(p,sc,config('zombie',sc,'paired')))
            nat={'r22':matrix['r22']['r22'],'old':matrix['zombie-final']['r22'],'new':candidate}
        data=dict(seed=sc['seed'],signatures=games.signatures(sc),plant=matrix,zombie=nat)
        gzsave(target,data);return data
    with ThreadPoolExecutor(8) as pool:compiled=list(pool.map(job,cohort))
    def stats(matrices,nat):
        plant={}
        for foe in matrices[0]:
            rows=[m[foe] for m in matrices]
            plant[foe]={k:results(rows,k,'plant','r22') for k in rows[0]}
            plant[foe]['final_vs_early']=results(rows,'plant-final','plant','plant-early')
        return {'plant':plant,'zombie':{k:results(nat,k,'zombie','r22') for k in nat[0]},
                'opponent_behavior_different_seeds':{a+' vs '+b:sum(m[a]['r22']['digest']!=m[b]['r22']['digest'] for m in matrices)
                for a,b in [('r22','macro'),('r22','zombie-final'),('macro','zombie-final')]}}
    m=[v['plant'] for v in compiled];z=[v['zombie'] for v in compiled]
    extra=stats(m,z)
    for sc in gzread(OUT/'cohorts.json.gz')['match']:
        m.append(gzread(OUT/'receipts'/('match-'+str(sc['seed'])+'.gz'))['result'])
        z.append(gzread(OUT/'receipts'/('natural-'+str(sc['seed'])+'.gz'))['result'])
    full=stats(m,z)
    save(OUT/'matchup-summary.json',dict(extra_non_sled=extra,combined=full))
if __name__=='__main__':
    if '--prepare' in sys.argv:prepare_extra()
    else:evaluate()

