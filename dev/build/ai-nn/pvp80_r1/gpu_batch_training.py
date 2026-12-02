"""Fit independent bootstrap replicas from GPU-extracted public features with the frozen split."""
from pathlib import Path
import statistics
import time
import psutil

import numpy as np
from scipy.special import expit
import experiment as e
import economy_fit as f
import batch_features as bf
from branches import utility

def admitted(split,n):
    result=[]
    for i in range(n):
        for attempt in range(8):
            a,b=[e.get(f.REC/f'{split}-{i:03}-{arm}-{attempt}.gz') for arm in (0,1)]
            if not a['admitted'] or not b['admitted']:continue
            assert a['seed']==b['seed']
            result.append(dict(seed=a['seed'],foe=a['foe'],step=a['step'],source=split,
                openings={'sample':a['opening']},choices=[a['choice'],b['choice']],
                utility_difference=utility(a['game'])-utility(b['game'])))
            break
    assert len(result)==n
    return result

def main():
    psutil.Process().cpu_affinity([20]);psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    freeze=e.read(f.FREEZE)
    assert e.sha(e.SHIPPED)==freeze['parent'] and e.sha(f.POLICY)==freeze['policy']
    e.games.prepare.VERSION=e.VERSION
    base=e.games.prepare.load_heads(e.OUT/'models/starting-draft.json');e.games.HEADS=base
    fresh=admitted('train',192)
    old=[e.get(p) for p in sorted((f.REPLAY/'receipts').glob('train-*.gz'))]
    valid=admitted('validate',32)
    train=bf.training_decisions(fresh+old);anchors=bf.training_decisions(fresh+old,True);validation=bf.training_decisions(valid)
    assert {r[0]['seed'] for r in train}.isdisjoint(r[0]['seed'] for r in validation)
    choices=train+anchors+validation
    inputs=bf.pack(choices,base)
    batch=bf.BatchFeatures()
    actual=batch.forward(inputs,base);expected=bf.cpu_forward(inputs,base)
    diffs=[]
    for a,b in zip(actual,expected):
        diffs.append(float(np.max(np.abs(a-b))))
        np.testing.assert_allclose(a,b,rtol=4e-4,atol=4e-5)
    # Compare caller CPU as well as wall time including all host/device transfers.
    timing={k:[] for k in ('cpu','gpu')}
    for j in range(8):
        for kind in (('cpu','gpu') if j%2==0 else ('gpu','cpu')):
            start=time.perf_counter();cpu=time.process_time()
            for _ in range(48):
                if kind=='cpu':bf.cpu_forward(inputs,base)
                else:batch.forward(inputs,base)
            timing[kind].append(((time.perf_counter()-start)/48,(time.process_time()-cpu)/48))
    stats={k:{'wall_s':statistics.median(v[0] for v in measurements),
              'cpu_s':statistics.median(v[1] for v in measurements)} for k,measurements in timing.items()}
    n=len(train);m=n+len(anchors)
    def segment(rows,sl):return bf.as_examples(rows,*[a[sl] for a in actual[:3]])
    observed=segment(train,slice(None,n));v=segment(validation,slice(m,None))
    b=segment(train+anchors,slice(None,m));w=base[0]['zombie']['output'][0][0]
    center=observed['ctx'].mean(axis=0);centered=observed['ctx']-center
    axes=np.linalg.svd(centered,full_matrices=False)[2][:2]
    axes=axes/np.maximum(.01,np.std(centered@axes.T,axis=0))[:,None]
    X=f.jacobian(b,w,center,axes)
    norm=np.maximum(.001,np.sqrt((X[:n].reshape(n,4,96)**2).sum(axis=2).mean(axis=0)))
    scale=np.repeat(norm,96);tau=max(.02,float(np.median(abs(observed['diff']@w))))
    prior=np.clip(b['diff']@w/tau,-8,8)
    target=np.where(b['source']=='anchor',expit(prior),.5+.48*np.clip(b['y']/1.5,-1,1))
    selected=freeze['selected'];family,decay=selected['family'].split('-')
    dims=96 if family=='output' else 384
    trainer=f.RankTrainer()
    coef=trainer.fit((X/scale)[:,:dims],prior,target,f.bootstrap(b,801421),float(decay),'independent-frozen-family')
    delta=np.zeros(384,np.float32);delta[:dims]=tau*coef/scale[:dims]
    dw,db,s1,s2=delta.reshape(4,96);du=np.outer(s1,axes[0])+np.outer(s2,axes[1]);db=db-du@center
    rms=float(np.sqrt(np.mean((X[:n]@delta)**2)))
    q=float(np.quantile(abs(observed['ctx']@du.T+db),.99))
    step=selected['fraction']*min(1.,.65*tau/max(rms,1e-9),.4/max(q,1e-9))
    predicted=f.predictions(v,w,(dw,db,du),step);baseline=v['diff']@w
    deployed=e.games.prepare.load_heads(f.DRAFT)
    *_,logits=batch.forward(bf.pack(validation,deployed),deployed)
    frozen_scores=logits[:,0]-logits[:,1]
    reduction=1-stats['gpu']['cpu_s']/max(stats['cpu']['cpu_s'],1e-9)
    e.save(bf.PROOF,dict(time=e.timestamp(),implementation=e.sha(Path(bf.__file__)),frozen_policy=freeze['policy'],
        enabled=reduction>.03 and stats['gpu']['wall_s']<stats['cpu']['wall_s'],device=trainer.stats['device'],
        independent_fit=trainer.stats,bootstrap_seed=801421,examples=len(choices),training_pairs=n,anchors=len(anchors),
        validation=len(v['seed']),training_source='192 new + 48 earlier training pairs, 32 disjoint validation pairs; blind excluded',
        same_batch_timing=stats,timing_blocks=8,forwards_per_block=48,cpu_reduction_fraction=reduction,wall_speedup=stats['cpu']['wall_s']/stats['gpu']['wall_s'],
        max_abs_errors=dict(zip(['context','preactivation','hidden','score'],diffs)),
        selected_family=selected['family'],agreement_with_frozen=int(np.sum(np.sign(predicted)==np.sign(frozen_scores))),
        stability=f.metrics(v,predicted,baseline),frozen=f.metrics(v,frozen_scores,baseline)))
    print(e.timestamp(),'batched forward and independent 128-member fit',len(choices),'public inputs',stats,'CPU saved',reduction,flush=True)

if __name__=='__main__':main()
