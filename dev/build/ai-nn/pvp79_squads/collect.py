from study import *
from cohorts import CARDS
from paired_fit import archived_rows,strict_pairs,sign
def config(sc,start=None,model=None):
    cf={'side':'zombie','mode':'night','path':[],'start':sc['start'] if start is None else start}
    if sc['target']:
        cf.update(target_card=sc['target'],require_immediate=True)
        if model:cf['model']=str(model)
    else:cf['side']='off'
    return cf
def run_one(p,sc,extra=False,teacher=True):
    start=sc['start'] if not extra else {12:52,34:80,64:20,95:40}[sc['start']]
    cf=config(sc,start)
    base=native(p,sc,dict(cf,teacher=teacher and not extra),limit=600)
    b=compact(base)
    if 'archive' in sc:
        baseline=gzread(NIGHT/'train'/sc['archive'])['sides']['zombie']['base']
        assert b['regular']==baseline['regular'] and (b['regular']=='T' or b['digest']==baseline['digest'])
    events=base['study']['zombie']['events'];row=None
    if events:
        e=events[0];card=e['actions'][1]['card'];assert e['choice']==0 and e['actions'][1]['legal'] and card==sc['target']
        g=native(p,sc,cf|{'path':[1]},limit=600)
        j=g['study']['zombie']['events'][0]
        assert all(e[k]==j[k] for k in ['features','prefix','tick','actions'])
        if j['status']=='deployed':
            assert any(d['side']=='zombie' and d['card']==card and abs(d['tick']-e['tick'])<=1 for d in g['deployments'])
            row=dict(seed=sc['seed'],card=card,tick=e['tick'],prefix=e['prefix'],features=e['features'],source=e['actions'][1]['source'],
                before=b['regular'],after=result_at(g['regular']),base_digest=b['digest'],deploy_digest=g['log_sha256'],window=start)
        else:assert j['status']=='rejected'
    return dict(base=b,spawn=row,teacher=base['squads']['rows'])
def new_rows():
    rows=[]
    for f in sorted((OUT/'receipts').glob('collect*-*.gz')):
        r=gzread(f)['data']['spawn']
        if r:rows.append(r)
    return rows
def archive():
    seen={}
    for r in archived_rows():
        if r['card'] in CARDS:
            r=dict(r,features=r['features']+[float(r['card']==c) for c in CARDS])
            seen[(r['seed'],r['prefix'],r['card'])]=r
    return list(seen.values())
def unique(rows):
    d={}
    for r in rows:
        key=(r['seed'],r['tick'],r['card'])
        if key in d:assert (r['before'],r['after'])==(d[key]['before'],d[key]['after'])
        d[key]=r
    return list(d.values())
def main():
    initialize();scenes=gzread(OUT/'train-openings.gz')
    assert sha(OUT/'train-openings.gz')==read(OUT/'design.json')['train']
    stage('collect',scenes,run_one)
    rows=new_rows();pairs=strict_pairs(rows)
    if len(pairs)<6 or len(set(rows[p]['card'] for p,n in pairs))<2:
        stage('collect2',scenes,lambda p,sc:run_one(p,sc,True))
    rows=unique(new_rows());pairs=strict_pairs(rows)
    save(OUT/'collection.json',dict(fresh=len(rows),fresh_pairs=len(pairs),fresh_paired_cards=dict(Counter(rows[p]['card'] for p,n in pairs)),
        signs={c:dict(Counter(sign(r) for r in rows if r['card']==c)) for c in CARDS}))
if __name__=='__main__':main()

