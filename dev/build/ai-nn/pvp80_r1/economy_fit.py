"""Outcome-weighted policy updates, opponent-balanced validation and frozen native matches."""
from economy_rl import DEST,MODELS,REC,REPLAY,SPLITS,EXE,cached
from economy_gpu import RankTrainer,MEMBERS
from pace import phase,map_jobs
import experiment as e
from experiment import OUT,SHIPPED,read,save,sha,get,games,timestamp
from scipy.special import ndtr,expit
from copy import deepcopy
from collections import Counter
from pathlib import Path
import numpy as np
import time

DRAFT=MODELS/'ranked-fast-heads.json'
POLICY=MODELS/'seat-policy-v1.json'
FREEZE=DEST/'freeze.json'

def public_features(sc,step,keys,heads):
    decks={s:[] for s in e.SIDES};bans=[]
    for a in sc['draft_history'][:step]:
        if a['card'] is not None:(bans if a['kind']=='ban' else decks[a['side']]).append(a['card'])
    action=sc['draft_history'][step]
    assert action['side']=='zombie'
    return e.draft_api.representation(heads,'zombie',action,decks,bans,keys,include_inputs=True)

def examples(rows,anchors=False):
    from batch_features import qualified_batch
    batch=qualified_batch()
    if batch is not None:return batch.examples(rows,anchors)
    contexts=[];pre=[];features=[];advantages=[];foes=[];sources=[];seeds=[]
    for r in rows:
        sc=r['openings']['sample'];step=r['step'];keys=[v['chosen'] for v in r['choices']]
        if anchors:
            options=[(j,[a['first'],a['card']]) for j,a in enumerate(sc['sampling'])
                     if a['side']=='zombie' and a['first']!=a['card'] and j!=step]
            if not options:continue
            step,keys=options[r['seed']%len(options)]
        c,z,h=public_features(sc,step,keys,games.HEADS)
        contexts.append(c);pre.append(z);features.append(h[0]-h[1])
        advantages.append(0. if anchors else r['utility_difference'])
        foes.append(r['foe']);sources.append('anchor' if anchors else r.get('source','replay'));seeds.append(r['seed'])
    return dict(ctx=np.array(contexts),z=np.array(pre),diff=np.array(features),y=np.array(advantages,np.float32),
                foe=np.array(foes),source=np.array(sources),seed=np.array(seeds))

def jacobian(b,w,center,axes):
    z=b['z']
    derivative=ndtr(z)+z*np.exp(-.5*z*z)/np.sqrt(np.float32(2*np.pi))
    bias=(derivative[:,0]-derivative[:,1])*w
    phi=(b['ctx']-center)@axes.T
    return np.column_stack([b['diff'],bias,bias*phi[:,0,None],bias*phi[:,1,None]]).astype(np.float32)

def bootstrap(b,seed=801420):
    rng=np.random.default_rng(seed)
    n=len(b['y']);weights=np.zeros((MEMBERS,n),np.float32)
    # Balance both opposing policies in every ensemble member. Anchors constrain
    # collateral changes and contribute no invented terminal preferences.
    for source,mass in [('train',.72),('replay',.12),('anchor',.16)]:
        for foe in ('r22','shipped'):
            ids=np.flatnonzero((b['source']==source)&(b['foe']==foe));assert len(ids)
            counts=rng.multinomial(len(ids),np.full(len(ids),1/len(ids)),size=MEMBERS)
            confidence=1 if source=='anchor' else np.minimum(1,np.abs(b['y'][ids])/1.5)
            values=counts*confidence
            weights[:,ids]=mass*.5*values/np.maximum(1,values.sum(axis=1))[:,None]
    return weights

def predictions(b,w,changes,scale):
    dw,db,du=changes
    shift=(b['ctx']@du.T+db)*scale
    z=b['z']+shift[:,None,:];h=z*ndtr(z)
    return (h[:,0]-h[:,1])@(w+scale*dw)

def metrics(b,score,baseline):
    result={}
    for foe in ('all','r22','shipped'):
        mask=np.ones(len(score),bool) if foe=='all' else b['foe']==foe
        y=b['y'][mask];s=score[mask];old=baseline[mask]
        material=np.abs(y)>.15
        result[foe]=dict(n=len(y),material=int(material.sum()),correct=int(((y*s>0)&material).sum()),
            signed_gain=float(np.mean((np.sign(s)-np.sign(old))*y*.5)),rank_flips=int(np.sum(np.sign(s)!=np.sign(old))))
    return result

def opening_ban_results(pairs,blind,policies):
    producers,attacks=map(set,read(DEST/'training-plan.json')['classes'])
    contrasts={}
    for split,rows in pairs.items():
        # Both branches have the same public prefix, future random stream and opponent.
        for foe in ('r22','shipped'):
            for step in (2,6):
                cells=[r for r in rows if r['foe']==foe and r['step']==step and r['kind']=='economy-vs-attack']
                economy_only=attack_only=both=neither=0
                for r in cells:
                    assert r['choices'][0]['chosen'] in producers and r['choices'][1]['chosen'] in attacks
                    a=r['results']['sample']['regular']=='zombie'
                    b=r['results']['alternative']['regular']=='zombie'
                    economy_only+=a and not b
                    attack_only+=b and not a
                    both+=a and b
                    neither+=not a and not b
                contrasts[f'{split}-{foe}-step{step+1}']=dict(pairs=len(cells),economy_only=economy_only,
                    attack_only=attack_only,both_won=both,neither_won=neither)
    natural={}
    for foe in ('r22','shipped'):
        for arm in policies:
            counts=Counter()
            for r in blind:
                if r['foe']!=foe:continue
                for j in (2,6):
                    a=r['openings'][arm]['draft_history'][j]
                    assert a['kind']=='ban' and a['side']=='zombie'
                    key=a['card']
                    counts['economy' if key in producers else 'attack' if key in attacks else 'other']+=1
            natural[f'{foe}-{arm}']=dict(counts)
    return dict(paired_regular_wins=contrasts,natural_blind_choices=natural)

def fit(pairs):
    if FREEZE.exists():
        f=read(FREEZE);assert sha(POLICY)==f['policy'] and sha(DRAFT)==f['draft'] and sha(DEST/'training-plan.json')==f['plan']
        return
    phase('gpu-policy-update',1)
    replay=[get(p) for p in sorted((REPLAY/'receipts').glob('train-*.gz'))];assert len(replay)==48
    train=pairs['train']+replay
    observed=examples(train);anchors=examples(train,True);validation=examples(pairs['validate'])
    batch={k:np.concatenate((v,anchors[k])) for k,v in observed.items()}
    assert set(validation['seed']).isdisjoint(batch['seed'])
    w=games.HEADS[0]['zombie']['output'][0][0]
    center=observed['ctx'].mean(axis=0)
    centered=observed['ctx']-center
    _,_,v=np.linalg.svd(centered,full_matrices=False)
    axes=v[:2]/np.maximum(.01,np.std(centered@v[:2].T,axis=0))[:,None]
    X=jacobian(batch,w,center,axes);m=len(observed['y'])
    norms=np.maximum(.001,np.sqrt((X[:m].reshape(m,4,96)**2).sum(axis=2).mean(axis=0)))
    scale=np.repeat(norms,96)
    x=X/scale
    tau=max(.02,float(np.median(abs(observed['diff']@w))))
    prior=np.clip(batch['diff']@w/tau,-8,8).astype(np.float32)
    target=np.where(batch['source']=='anchor',expit(prior),.5+.48*np.clip(batch['y']/1.5,-1,1))
    weight=bootstrap(batch);trainer=RankTrainer();proposals=[];summary=[]
    baseline=validation['diff']@w
    for family,dims in [('output',96),('context',384)]:
        for decay in (.035,.12):
            label=f'{family}-{decay}'
            coef=trainer.fit(x[:,:dims],prior,target,weight,decay,label)
            delta=np.zeros(384,np.float32);delta[:dims]=tau*coef/scale[:dims]
            dw,db,s1,s2=delta.reshape(4,96)
            du=np.outer(s1,axes[0])+np.outer(s2,axes[1]);db=db-du@center
            changes=(dw,db,du)
            rms=float(np.sqrt(np.mean((X[:m]@delta)**2)))
            q=float(np.quantile(abs(observed['ctx']@du.T+db),.99))
            trust=min(1.,.65*tau/max(rms,1e-9),.4/max(q,1e-9))
            for fraction in (.5,1.):
                step=trust*fraction;score=predictions(validation,w,changes,step)
                metric=metrics(validation,score,baseline)
                drift=float(np.sqrt(np.mean((predictions(anchors,w,changes,step)-anchors['diff']@w)**2)))
                item=dict(family=label,fraction=fraction,step=step,rms=rms,anchor_drift=drift,metric=metric)
                priority=(min(metric[k]['signed_gain'] for k in ('r22','shipped')),metric['all']['signed_gain'],-drift)
                proposals.append((priority,item,changes));summary.append(item)
    _,best,(dw,db,du)=max(proposals,key=lambda q:q[0]);step=best['step']
    draft=deepcopy(read(e.BASE[0]));head=draft['zombie']
    head['output']['weights']=[(np.asarray(head['output']['weights'][0])+step*dw).tolist()]
    if np.any(db) or np.any(du):
        head['score']['bias']=(np.asarray(head['score']['bias'])+step*db).tolist()
        matrix=np.asarray(head['score']['weights']);matrix[:,:96]+=step*du;head['score']['weights']=matrix.tolist()
    save(DRAFT,draft);native=games.prepare.load_heads(DRAFT)
    actual=[]
    for r in pairs['validate']:
        _,_,h=public_features(r['openings']['sample'],r['step'],[v['chosen'] for v in r['choices']],native)
        actual.append((h[0]-h[1])@native[0]['zombie']['output'][0][0])
    np.testing.assert_allclose(actual,predictions(validation,w,(dw,db,du),step),rtol=.0005,atol=3e-5)
    full=dict(e.PROFILE,revision='pvp80-r1-economic-bans-02',draft=draft,
              origin_sha256=dict(e.PROFILE['origin_sha256'],draft=sha(DRAFT)),training_parent_policy_sha256=sha(SHIPPED))
    save(POLICY,full);save(DEST/'gpu-fit.json',trainer.stats)
    save(FREEZE,dict(time=timestamp(),selected=best,validation_grid=summary,policy=sha(POLICY),draft=sha(DRAFT),parent=sha(SHIPPED),
         previous=sha(REPLAY/'models/seat-policy-v1.json'),plan=sha(DEST/'training-plan.json'),gpu=sha(DEST/'gpu-fit.json'),
         fresh_training=len(pairs['train']),replay=len(replay),distillation=len(anchors['seed']),validation=len(validation['seed']),
         validation_base=metrics(validation,baseline,baseline),training_baseline=metrics(observed,observed['diff']@w,observed['diff']@w),
         training_new=metrics(observed,predictions(observed,w,(dw,db,du),step),observed['diff']@w),
         data={r['label']:sha(REPLAY/'receipts'/(r['label']+'.gz')) for r in replay},
         training_receipts={label:sha(REC/(label+'.gz')) for r in pairs['train'] for label in r['labels']},
         validation_receipts={label:sha(REC/(label+'.gz')) for r in pairs['validate'] for label in r['labels']}))
    print(timestamp(),'frozen',best['family'],best['fraction'],trainer.stats['device'],flush=True)

def evaluate(pairs,width):
    f=read(FREEZE)
    assert sha(POLICY)==f['policy'] and sha(DRAFT)==f['draft'] and sha(DEST/'gpu-fit.json')==f['gpu']
    prev=REPLAY/'models'
    policies={'shipped':(e.BASE,SHIPPED),'previous':((prev/'ranked-fast-heads.json',games.prepare.load_heads(prev/'ranked-fast-heads.json')),prev/'seat-policy-v1.json'),
              'candidate':((DRAFT,games.prepare.load_heads(DRAFT)),POLICY)}
    assert sha(policies['previous'][1])==f['previous']
    revisions={arm:read(path)['revision'] for arm,(_,path) in policies.items()}
    def evaluate_arm(i,arm,attempt):
        def run():
            seed=SPLITS['blind'][0]+i+attempt*1000000;pure='plant' if i%2==0 else ''
            style='greedy' if (i//2)%4==0 else 'top8'
            (path,heads),policy=policies[arm]
            sc,err=e.draft_api.draft(seed,path,heads,[pure] if pure else [],style,fast_room=EXE)
            meta=dict(i=i,arm=arm,seed=seed,style=style,foe='r22' if pure else 'shipped')
            if err:return dict(meta,admitted=False,reason=err)
            check=None
            with games.corpus(sc) as p:
                g=e.game(p,sc,policy,pure,1200,expected_revision=revisions[arm])
                if i in (1,3) and arm=='candidate':
                    from verify import full_package_draft
                    full_package_draft(sc,policy)
                    check=e.game(p,sc,policy,'',1200,reference=True)
                    assert check==g['digest']
            return dict(meta,opening=sc,game=g,admitted=True,reference=check)
        return cached(f'blind-{i:03}-{arm}-{attempt}',run)
    phase('three-way-blind',width)
    todo=list(range(SPLITS['blind'][1]));all_rows=[];invalid=[];started=time.perf_counter()
    for attempt in range(8):
        if not todo:break
        jobs=[(i,arm,attempt) for i in todo for arm in policies]
        out=map_jobs(evaluate_arm,jobs,width);items={(r['i'],r['arm']):r for r in out};retry=[]
        for i in todo:
            rs=[items[i,arm] for arm in policies]
            if any(not r['admitted'] for r in rs):
                invalid.append([dict(seed=r['seed'],arm=r['arm'],reason=r.get('reason')) for r in rs]);retry.append(i);continue
            opens={r['arm']:r['opening'] for r in rs}
            assert len({sc['terrain_hash'] for sc in opens.values()})==1
            for arm in ('previous','candidate'):
                a=opens['shipped']['draft_history'];b=opens[arm]['draft_history']
                first=next((m for m,n in zip(a,b) if m['card']!=n['card']),None)
                assert first is None or first['side']=='zombie'
            all_rows.append(dict(seed=rs[0]['seed'],style=rs[0]['style'],foe=rs[0]['foe'],openings=opens,
                results={r['arm']:r['game'] for r in rs},reference=rs[-1]['reference']))
        todo=retry
    assert not todo
    from fit import metrics as match_metrics
    scores={}
    for panel,rows in [('all',all_rows)]+[(n,[r for r in all_rows if r[k]==n]) for k,names in [('style',['greedy','top8']),('foe',['shipped','r22'])] for n in names]:
        scores[panel]={arm:match_metrics(rows,'zombie',arm,'shipped') for arm in policies}
        scores[panel]['new_vs_previous']=match_metrics(rows,'zombie','candidate','previous')
    prior_seeds=set()
    for part in [OUT/'receipts',REPLAY/'receipts']:
        for p in part.glob('*.gz'):
            r=get(p)
            prior_seeds.update(sc['seed'] for sc in (r['openings'].values() if 'openings' in r else [r['opening']]))
    split_sets=[{r['seed'] for r in rows} for rows in (pairs['train'],pairs['validate'],all_rows)]
    assert all(prior_seeds.isdisjoint(seeds) for seeds in split_sets)
    assert all(split_sets[a].isdisjoint(split_sets[b]) for a in range(3) for b in range(a))
    def deck_pair(sc):return tuple(tuple(sorted(sc['decks'][s])) for s in e.SIDES)
    learn_decks={deck_pair(sc) for rs in pairs.values() for r in rs for sc in r['openings'].values()}
    learn_decks.update(deck_pair(sc) for p in (REPLAY/'receipts').glob('train-*.gz') for sc in get(p)['openings'].values())
    for r in pairs['train']+pairs['validate']+all_rows:
        for sc in r['openings'].values():
            assert len(sc['draft_history'])==30 and sc['rules']['ranked'] and sc['rules']['build']==e.VERSION
            assert all(sc['rules'][s+'_slots']==len(sc['decks'][s])==7 for s in e.SIDES)
    save(DEST/'results.json',dict(time=timestamp(),policy=f['policy'],freeze=sha(FREEZE),blind=scores,
        opening_bans=opening_ban_results(pairs,all_rows,policies),
        workers=width,matched_splits=list(map(len,split_sets)),valid_games=dict(train=2*len(pairs['train']),validation=2*len(pairs['validate']),blind=3*len(all_rows)),
        references=sum(r['reference'] is not None for r in all_rows),invalid_blind=invalid,
        blind_seconds=time.perf_counter()-started,blind_cells_with_training_deck_pair=sum(any(deck_pair(sc) in learn_decks for sc in r['openings'].values()) for r in all_rows)))
    print(timestamp(),'completed',len(all_rows),'blind seeds',flush=True)
