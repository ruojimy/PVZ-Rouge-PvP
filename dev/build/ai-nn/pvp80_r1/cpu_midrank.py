"""A bounded CPU scaling trial with new ranked interventions and a fresh held-out match panel."""
import argparse
import ctypes as ct
from pathlib import Path
import statistics
import sys
import time
import psutil
import experiment as e
from build_fast_room import EXE
from guard import new_job, finish_tree
from cpu_budget import configure_job

STUDY=e.OUT/'reinforce-economy'
D=STUDY/'cpu-midrank-01'
REC=D/'receipts'
SEEDS={'collect':210710000,'blind':210810000}
CORES={3:[2,8,18],4:[2,8,18,20],5:[2,4,8,18,20],2:[2,18],1:[18]}
# Continuous evolution: when PARENT names the previous generation's draft, both collection and
# refitting start from it instead of the shipped heads. ANCHOR_DRIFT bounds the cumulative
# relative change of the zombie output layer from the shipped weights.
PARENT=None
ANCHOR_DRIFT=None
BLIND_STYLE='top8'


def train(name, fresh_files=None, revision=None):
    from copy import deepcopy
    import numpy as np
    from branch_fit import features,accuracy
    from economy_gpu import RankTrainer,MEMBERS
    from gpu_batch_training import admitted
    from economy_fit import REPLAY,FREEZE
    frozen=e.read(FREEZE)
    assert frozen['parent']==e.sha(e.SHIPPED)
    for label,sha in {**frozen['training_receipts'],**frozen['validation_receipts']}.items():
        assert e.sha(STUDY/'receipts'/(label+'.gz'))==sha
    for label,sha in frozen['data'].items():assert e.sha(REPLAY/'receipts'/(label+'.gz'))==sha
    rows=admitted('train',192)+[e.get(REPLAY/'receipts'/(label+'.gz')) for label in sorted(frozen['data'])]
    valid=admitted('validate',32)
    fresh_files=([D/'collect.gz'] if name=='refit' else []) if fresh_files is None else fresh_files
    fresh=[r for path in fresh_files for r in e.get(path)]
    rows+=fresh[-256:]
    assert len({r['seed'] for r in rows})==len(rows)
    assert set(r['seed'] for r in rows).isdisjoint(r['seed'] for r in valid)
    assert all(sc['rules']['ranked'] and len(sc['draft_history'])==30 and
               all(sc['rules'][s+'_slots']==len(sc['decks'][s])==7 for s in e.SIDES)
               for row in rows+valid for sc in row['openings'].values())
    x,y=features(rows);v,vy=features(valid)
    w0=np.asarray(e.read(e.BASE[0])['zombie']['output']['weights'][0],np.float32)
    draft=deepcopy(e.read(PARENT or e.BASE[0]));w=np.asarray(draft['zombie']['output']['weights'][0],np.float32)
    own=[r for r in e.get(D/'collect.gz')] if (D/'collect.gz').exists() else []
    holdout=None
    if own:
        xh,yh=features(own)
        holdout=dict(rows=len(own),parent=accuracy(xh,yh,w),shipped=accuracy(xh,yh,w0),
                     parent_scores=(xh@w).tolist(),shipped_scores=(xh@w0).tolist(),utility=yh.tolist())
    scale=max(.001,float(np.sqrt(np.mean(np.sum(x*x,axis=1)))))
    tau=max(.02,float(np.median(abs(x@w))))
    def mid(r):
        a=r['choices'][0];top=a.get('top',a.get('candidates'))
        return any(c['chosen'] in top[2:8] for c in r['choices'])
    target=.5+.48*np.clip(y/1.5,-1,1)
    rng=np.random.default_rng(961701)
    weighted=np.zeros((MEMBERS,len(rows)),np.float32)
    for foe in ('shipped','r22'):
        ids=np.asarray([i for i,r in enumerate(rows) if r['foe']==foe])
        counts=rng.multinomial(len(ids),np.ones(len(ids))/len(ids),size=MEMBERS)
        importance=np.asarray([3 if mid(rows[i]) else 1 for i in ids])*np.minimum(1,abs(y[ids])/1.5)
        vweights=counts*importance
        weighted[:,ids]=.5*vweights/np.maximum(1,vweights.sum(axis=1))[:,None]
    trainer=RankTrainer()
    residual=trainer.fit(x/scale,np.clip(x@w/tau,-8,8),target,weighted,.055,'midrank-zombie')
    delta=residual*tau/scale
    trust=min(1.,.5*tau/max(1e-9,float(np.sqrt(np.mean((x@delta)**2)))))
    fitted=w+delta*trust
    drift=float(np.linalg.norm(fitted-w0)/np.linalg.norm(w0));clipped=False
    if ANCHOR_DRIFT is not None and drift>ANCHOR_DRIFT:
        fitted=w0+(fitted-w0)*(ANCHOR_DRIFT/drift);clipped=True
    assert np.isfinite(fitted).all() and np.max(abs(fitted-w))>1e-6
    draft['zombie']['output']['weights']=[fitted.tolist()]
    dp=D/(name+'-draft.json');pp=D/(name+'-policy.json')
    e.save(dp,draft)
    rev=revision or 'pvp80-r1-midrank-01-'+name
    profile=dict(e.PROFILE,draft=draft,revision=rev,origin_sha256=dict(e.PROFILE['origin_sha256'],draft=e.sha(dp)))
    e.save(pp,profile)
    reread=e.games.prepare.load_heads(dp)[0]['zombie']['output'][0][0]
    np.testing.assert_array_equal(fitted,reread)
    e.save(D/(name+'.json'),dict(train=len(rows),midrank=sum(map(mid,rows)),validation=len(valid),
        baseline=accuracy(v,vy,w0),parent_validation=accuracy(v,vy,w),candidate=accuracy(v,vy,reread),parent=e.sha(e.SHIPPED),
        parent_draft=str(PARENT) if PARENT else None,parent_draft_sha=e.sha(PARENT) if PARENT else None,
        step_relative=float(np.linalg.norm(reread-w)/np.linalg.norm(w0)),
        drift_from_shipped=float(np.linalg.norm(reread-w0)/np.linalg.norm(w0)),drift_clipped=clipped,
        validation_scores=dict(shipped=(v@w0).tolist(),parent=(v@w).tolist(),candidate=(v@reread).tolist(),utility=vy.tolist()),
        holdout_own_collect=holdout,
        policy=e.sha(pp),draft=e.sha(dp),gpu=trainer.stats,trust=trust,
        recent_fresh_pairs=min(256,len(fresh)),fresh_receipts=e.sha(D/'collect.gz') if name=='refit' else None,
        fresh_sources={(str(p.relative_to(STUDY)) if p.is_relative_to(STUDY) else str(p)):e.sha(p) for p in fresh_files}))


def matches(phase,cfg,workdir,count=4,rotation=None):
    import cool_pool as pool
    from branches import utility
    from live_batch_draft import LiveBatchDraft
    models=[e.BASE] if (phase=='blind' or PARENT is None) else [(PARENT,e.games.prepare.load_heads(PARENT))]
    policies=[e.SHIPPED]
    if phase=='blind':
        report=e.read(D/'refit.json');dp=D/'refit-draft.json';pp=D/'refit-policy.json'
        assert (e.sha(dp),e.sha(pp))==(report['draft'],report['policy'])
        models.append((dp,e.games.prepare.load_heads(dp)));policies.append(pp)
    scorers=[]
    pool.DIR=workdir;pool.LIMITS=workdir/'limits.json'
    e.save(workdir/'active.json',dict(name=phase))
    def run(i,arm,attempt):
        seed=SEEDS[phase]+i+1000*attempt
        label=f'{phase}-{i}-{arm}-{attempt}'
        receipt=REC/(label+'.gz')
        if receipt.exists():return e.get(receipt)
        model=arm if phase=='blind' else 0
        builtin=['plant'] if i%2==0 else []
        step=(3,3,8,8)[i%4];ranks=((3,6),(3,6),(4,7),(4,7))[i%4]
        if rotation is not None:
            from branches import STEPS
            step=STEPS[(i//2+rotation+attempt)%len(STEPS)]
            ranks=((3,6),(4,7),(5,8),(3,5))[(i//2+rotation)%4]
        choice={}
        def select(n,action,state,top,natural):
            if n!=step:return natural
            assert action['side']=='zombie'
            if len(top)<max(ranks):return natural
            rank=ranks[arm];choice.update(top=top,chosen=top[rank-1],rank=rank,natural=natural)
            return rank
        sc,err=e.draft_api.draft(seed,*models[model],builtin,BLIND_STYLE if phase=='blind' else 'top8',
                                 branch=select if phase=='collect' else None,
                                 fast_room=EXE,gpu_ranker=scorers[model])
        row=dict(seed=seed,foe='r22' if builtin else 'shipped',arm=arm,step=step,choice=choice,label=label)
        if err or (phase=='collect' and not choice):row['reject']=err or 'not enough legal ranks'
        else:
            with e.games.corpus(sc) as p:
                game=e.game(p,sc,policies[model],'plant' if builtin else '',1200)
            row.update(opening=sc,game=game)
        e.write_receipt(receipt,row)
        return row
    rows=[];todo=list(range(count))
    try:
        for model in models:scorers.append(LiveBatchDraft(*model,temperature_limit=cfg['gpu_pause_c']))
        for attempt in range(8):
            jobs=[(i,a,attempt) for i in todo for a in (0,1)]
            if not jobs:break
            results=pool.collect(run,jobs,8)
            remaining=[]
            for i in todo:
                seed=SEEDS[phase]+i+1000*attempt
                a,b=sorted([r for r in results if r['seed']==seed],key=lambda r:r['arm'])
                if 'reject' in a or 'reject' in b:remaining.append(i);continue
                s,t=a['opening'],b['opening'];step=a['step']
                assert s['terrain_hash']==t['terrain_hash']
                if phase=='collect':
                    assert s['draft_history'][:step]==t['draft_history'][:step] and a['choice']['top']==b['choice']['top']
                    assert all(q['opening']['draft_history'][step]['card']==q['choice']['chosen'] for q in (a,b))
                else:
                    diffs=[j for j,k in zip(s['draft_history'],t['draft_history']) if j['card']!=k['card']]
                    assert not diffs or diffs[0]['side']=='zombie'
                rows.append(dict(seed=seed,step=step,foe=a['foe'],choices=[a['choice'],b['choice']],
                    openings={'sample':s,'alternative':t},games=[a['game'],b['game']],
                    utility_difference=utility(a['game'])-utility(b['game'])))
            todo=remaining
        assert not todo and len(rows)==count
        e.save(workdir/'gpu-scoring.json',[x.report() for x in scorers])
        e.write_receipt(D/(phase+'.gz'),rows)
    finally:
        for scorer in scorers:scorer.close()


def worker(phase,workdir,*,count=4,rotation=None,fresh_files=None,revision=None,on_budget=None):
    import cool_pool as pool
    from native_budget import NativeBudget
    cfg=e.read(workdir/'limits.json')
    pool.restrict_worker(cfg)
    e.WORK=workdir/'scratch'
    programs=[e.BIN/(name+'.exe') for name in ('event_match','reference_match','native_cold_export','ranked_draft_room')]
    e.NATIVE_BUDGET=NativeBudget(cfg,[*programs,EXE])
    if on_budget is not None:on_budget(e.NATIVE_BUDGET)
    e.games.native_popen=e.NATIVE_BUDGET.popen;e.games.native_run=e.NATIVE_BUDGET.run
    e.prepare()
    assert e.sha(EXE)==e.read(STUDY/'room/build.json')['exe']
    if phase in ('fit','refit'):train(phase,fresh_files,revision)
    else:matches(phase,cfg,workdir,count,rotation)


class ResourceGuard:
    def __init__(self):
        from gpu_refine import Sensor
        self.sensor=Sensor(80)
        self.samples=[]
        self.last_disk=0

    def read(self):
        row=e.read(D/'temperature.json');now=time.time()
        if not 0<=now-row['t']<=10 or row['cpu'] is None:return 'CPU telemetry unavailable'
        gpu=ct.c_uint()
        if self.sensor.lib.nvmlDeviceGetTemperature(self.sensor.device,0,ct.byref(gpu)):return 'GPU telemetry unavailable'
        if not self.samples or row['t']!=self.samples[-1][0]:
            self.samples.append([row['t'],row['cpu'],gpu.value])
        if gpu.value>=80:return 'GPU limit'
        if row['cpu']>97:return 'CPU above 97'
        if len(self.samples)>=4 and min(s[1] for s in self.samples[-4:])>=95:return 'sustained CPU 95+'
        if psutil.virtual_memory().available<2.5*2**30:return 'RAM reserve'
        if now-self.last_disk>=5:e.disk();self.last_disk=now
        return ''


def supervise(phase,cores):
    workdir=D/(phase+'-'+str(cores)+'-'+str(int(time.time())))
    workdir.mkdir()
    cfg=e.read(D.parent/'runtime-limits.json')
    cpus=CORES[cores]
    assert set(cpus)<=set(cfg['eligible_logical_cpus'])
    cfg.update(logical_cpus=cpus,job_cpu_percent=round(100*len(cpus)/psutil.cpu_count(),2))
    e.save(workdir/'limits.json',cfg)
    guard=ResourceGuard();started=time.time()
    reason='';job=child=None
    with (workdir/'run.log').open('wb') as log:
        try:
            reason=guard.read()
            if not reason:
                job,child=new_job([psutil.Process().exe(),'-u','-X','utf8',str(Path(__file__).resolve()),phase,str(cores),
                    '--worker',str(workdir)],log,configure=lambda h:configure_job(h,cfg))
                while child.poll() is None:
                    reason=guard.read()
                    if reason:break
                    window=[s[1] for s in guard.samples if s[0]>=time.time()-55]
                    if time.time()-started>=55 and len(window)>=10 and statistics.median(window)>90:
                        reason='sustained CPU median above 90';break
                    if time.time()-started>900:reason='time limit';break
                    time.sleep(.25)
                if not reason and child.returncode:reason='worker error '+str(child.returncode)
        finally:
            if job:finish_tree(job,child)
            e.save(workdir/'thermal.json',dict(phase=phase,cores=cpus,cap=cfg['job_cpu_percent'],
                reason=reason or 'complete',started=started,end=time.time(),samples=guard.samples))
    print(workdir.name, reason or 'complete',flush=True)
    if reason:sys.exit(2)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('phase',choices=['fit','collect','refit','blind'])
    p.add_argument('cores',type=int,choices=CORES);p.add_argument('--worker',type=Path);a=p.parse_args()
    REC.mkdir(exist_ok=True)
    if a.worker:
        if sys.stdin.buffer.read(1)==b'G':worker(a.phase,a.worker)
    else:supervise(a.phase,a.cores)
