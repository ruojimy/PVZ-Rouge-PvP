from branches import DEST,REC,SPLITS,checkpoint,utility
import experiment as e
from experiment import OUT,SHIPPED,read,save,sha,get,games,game,timestamp
from branch_gpu import solve
from copy import deepcopy
from collections import Counter
import numpy as np

MODELS=DEST/'models'
DRAFT=MODELS/'ranked-fast-heads.json'
POLICY=MODELS/'seat-policy-v1.json'
FREEZE=DEST/'freeze.json'

def features(rows):
    data=[];labels=[]
    for row in rows:
        sc=row['openings']['sample'];step=row['step'];prefix=sc['draft_history'][:step]
        decks={s:[] for s in e.SIDES};bans=[]
        for a in prefix:
            if a['card'] is not None:(bans if a['kind']=='ban' else decks[a['side']]).append(a['card'])
        keys=[c['chosen'] for c in row['choices']]
        h=e.draft_api.representation(games.HEADS,'zombie',sc['draft_history'][step],decks,bans,keys)
        data.append(h[0]-h[1]);labels.append(row['utility_difference'])
    return np.asarray(data,dtype=np.float32),np.asarray(labels,dtype=np.float32)

def accuracy(x,y,w):
    pred=x@w
    # A material difference in terminal utility excludes trivial speed differences within two wins.
    use=np.abs(y)>.15
    return dict(pairs=len(y),material_pairs=int(use.sum()),correct=int(((pred*y>0)&use).sum()),
                mean_outcome_advantage_selected=float(np.mean(np.sign(pred)*y*.5)))

def fit(train,validation):
    if FREEZE.exists():
        f=read(FREEZE)
        assert sha(POLICY)==f['policy'] and sha(DRAFT)==f['draft'] and sha(DEST/'plan.json')==f['plan']
        return
    MODELS.mkdir(exist_ok=True)
    d=deepcopy(read(e.BASE[0]))
    w=np.asarray(d['zombie']['output']['weights'][0],np.float32)
    x,y=features(train);xv,yv=features(validation)
    scale=max(.001,float(np.sqrt(np.mean(np.sum(x*x,axis=1)))))
    tau=max(.02,float(np.median(abs(x@w))))
    assert len(set(r['seed'] for r in train+validation))==len(train)+len(validation)
    residual,bench=solve(x/scale,np.clip((x@w)/tau,-8,8),.5+.48*np.clip(y/1.5,-1,1),y)
    step=residual*(tau/scale)
    rms=float(np.sqrt(np.mean((x@step)**2)))
    trust=min(1.,.65*tau/max(rms,1e-10))
    fitted=w+trust*step
    assert np.isfinite(fitted).all() and np.max(np.abs(fitted-w))>1e-6
    d['zombie']['output']['weights']=[fitted.tolist()]
    save(DRAFT,d)
    full=dict(e.PROFILE,revision='pvp80-r1-paired-zombie-draft-01',draft=d,
              origin_sha256=dict(e.PROFILE['origin_sha256'],draft=sha(DRAFT)),training_parent_policy_sha256=sha(SHIPPED))
    assert full['draft']['plant']==e.PROFILE['draft']['plant']
    assert all(full[k]==e.PROFILE[k] for k in ('plant','spawn','flags'))
    save(POLICY,full)
    save(DEST/'gpu.json',bench)
    save(FREEZE,dict(time=timestamp(),policy=sha(POLICY),draft=sha(DRAFT),parent=sha(SHIPPED),plan=sha(DEST/'plan.json'),
        gpu_report=sha(DEST/'gpu.json'),compiled_on=bench['device'],train={r['label']:sha(REC/(r['label']+'.gz')) for r in train},
        feature_scale=scale,tau=tau,trust=trust,delta_l2=float(np.linalg.norm(fitted-w)),
        train_metrics={k:accuracy(x,y,a) for k,a in [('base',w),('new',fitted)]},
        validation_metrics={k:accuracy(xv,yv,a) for k,a in [('base',w),('new',fitted)]}))
    print(timestamp(),'GPU fit frozen',bench['device'],bench['gpu_ms'],bench['cpu_ms'],flush=True)

def blind(i):
    def run():
        f=read(FREEZE)
        assert f['policy']==sha(POLICY) and f['draft']==sha(DRAFT)
        builtin=['plant'] if i%2==0 else []
        style='greedy' if (i//2)%4==0 else 'top8'
        pure='plant' if builtin else ''
        opens,rej=e.scenes(SPLITS['blind'][0]+i,{'shipped':e.BASE,'candidate':(DRAFT,games.prepare.load_heads(DRAFT))},builtin,style)
        results={};reference=None
        for arm,sc in opens.items():
            policy=SHIPPED if arm=='shipped' else POLICY
            with games.corpus(sc) as p:
                results[arm]=game(p,sc,policy,pure,1200)
                if arm=='candidate' and i in (1,3):
                    from verify import full_package_draft
                    full_package_draft(sc,POLICY)
                    reference=game(p,sc,POLICY,'',1200,reference=True)
                    assert reference==results[arm]['digest']
        diffs=[a for a,b in zip(opens['shipped']['draft_history'],opens['candidate']['draft_history']) if a['card']!=b['card']]
        if diffs:assert diffs[0]['side']=='zombie'
        return dict(seed=opens['shipped']['seed'],foe='r22' if builtin else 'shipped',style=style,openings=opens,results=results,
                    first_changed=diffs[0] if diffs else None,rejected=rej,verified_reference=reference)
    return checkpoint(f'blind-{i:02}',run)

def report(train,validation,blind_rows):
    from fit import metrics
    splits=[{r['seed'] for r in rows} for rows in [train,validation,blind_rows]]
    assert all(not splits[i]&splits[j] for i in range(3) for j in range(i))
    prior=set()
    for p in (OUT/'receipts').glob('*.gz'):
        r=get(p)
        prior.update(sc['seed'] for sc in (r['openings'].values() if 'openings' in r else [r['opening']]))
    assert prior.isdisjoint(set.union(*splits))
    def decks(sc):return tuple(tuple(sorted(sc['decks'][s])) for s in e.SIDES)
    known_decks={decks(sc) for r in train+validation for sc in r['openings'].values()}
    panels={'all':blind_rows,**{key:[r for r in blind_rows if r[field]==key]
        for field,keys in [('foe',['shipped','r22']),('style',['greedy','top8'])] for key in keys}}
    summary={}
    for name,rows in panels.items():
        summary[name]={arm:metrics(rows,'zombie',arm,'shipped') for arm in ['shipped','candidate']}
        summary[name]['changed_drafts']=sum(r['first_changed'] is not None for r in rows)
    counts=dict(training_games=len(train)*2,validation_games=len(validation)*2,blind_games=len(blind_rows)*2,
                stock_binary_repeats=sum(r['verified_reference'] is not None for r in blind_rows))
    audit={}
    for split,rows in [('training',train),('validation',validation)]:
        audit[split]=dict(changed_regular=sum(r['results']['sample']['regular']!=r['results']['alternative']['regular'] for r in rows),
            stages=dict(Counter(r['openings']['sample']['draft_history'][r['step']]['stage'] for r in rows)),
            examples=[dict(seed=r['seed'],foe=r['foe'],step=r['step']+1,cards=[v['chosen'] for v in r['choices']],
                           regular=[v['regular'] for v in r['results'].values()])
                      for r in rows if r['results']['sample']['regular']!=r['results']['alternative']['regular']])
    for r in train+validation+blind_rows:
        for sc in r['openings'].values():
            assert sc['rules']['build']==e.VERSION and sc['rules']['ranked'] and len(sc['draft_history'])==30
            assert all(sc['rules'][s+'_slots']==len(sc['decks'][s])==7 for s in e.SIDES)
    save(DEST/'results.json',dict(time=timestamp(),version=e.VERSION,counts=counts,seed_counts=list(map(len,splits)),
        paired=audit,blind=summary,frozen=sha(FREEZE),policy_sha256=sha(POLICY),rejected=sum(len(r['rejected']) for r in train+validation+blind_rows),
        blind_cells_matching_training_deck_pair=sum(any(decks(sc) in known_decks for sc in r['openings'].values()) for r in blind_rows),
        released_sha256=sha(SHIPPED)))
    print(timestamp(),'complete',counts,flush=True)
