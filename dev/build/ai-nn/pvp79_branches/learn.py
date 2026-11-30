"""Fit a small state-conditional action advantage network. Blind labels are never loaded in fit()."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
from collections import Counter
import json
from pathlib import Path
import numpy as np
from build_native import dump, sha
from study_paths import BASE, OUT, BINARY

SIDES=('plant','zombie')
read=lambda p:json.loads(Path(p).read_text(encoding='utf8'))
METHOD={'hidden':10,'nonlinearity':'tanh','epochs':155,'optimizer':'AdamW','learning_rate':.009,'weight_decay':.06,
        'seed':7904,'folds':4,'margins':[0.,.05,.12,.22,.35],'outcomes':'regular win +1, loss -1, draw 0, timeout extended win +.35 or loss -.35 or unresolved 0',
        'target':'per-state paired outcome difference to unchanged r22; masked unavailable alternatives; full-batch Huber and equal opening weight, changed-outcome training items weighted 2.5',
        'selection':'grouped out-of-fold mean paired utility first, fewer discarded normal wins second, larger margin third','choice_limit':{'single':1,'multi':8}}
def utility(g,side):
    def sign(r):return 0 if r in ('T','D') else (1 if r==side else -1)
    return (.35*sign(g['extended'])) if g['regular']=='T' else float(sign(g['regular']))

def rows_for(labels,side):
    from run_games import receipt
    rows=[]
    for label in labels:
        base=read(receipt(label,'r22','both','trace'))
        for event in base['study'][side]['events']:
            arms={0:base}
            for k in (1,2,3):
                if event['actions'][k]['legal']:
                    a=read(receipt(label,'r22',side,'force',event['tick'],k))
                    comparison=next(e for e in a['study'][side]['events'] if e['tick']==event['tick'])
                    assert comparison['prefix']==event['prefix'] and comparison['actions']==event['actions']
                    arms[k]=a
            rows.append({'label':label,'event':event,'arms':arms,'target':[utility(arms[k],side)-utility(base,side) if k in arms else None for k in (1,2,3)]})
    return rows

def predictions(model,event):
    x=np.array(event['features'])
    z=np.clip((x-np.array(model['mean']))/model['scale'],-4.,4.)
    return (np.tanh(z@model['w1']+model['b1'])@model['w2']+model['b2']).tolist()

def choose(model,event,margin=None):
    values=predictions(model,event); p=0;best=model['margin'] if margin is None else margin
    for k in (1,2,3):
        if event['actions'][k]['legal'] and values[k-1]>best:p=k;best=values[k-1]
    return p

def network(rows):
    import torch
    from torch import nn
    torch.set_num_threads(1);torch.manual_seed(METHOD['seed'])
    x=np.array([r['event']['features'] for r in rows])
    mean=x.mean(0);scale=np.maximum(x.std(0),.12)
    y=np.array([[np.nan if t is None else t for t in r['target']] for r in rows])
    mask=np.isfinite(y);groups=Counter(r['label'] for r in rows)
    weight=mask*(1.+1.5*(np.abs(np.nan_to_num(y))>0))
    weight=weight/np.array([groups[r['label']] for r in rows])[:,None]/np.maximum(1,mask.sum(1))[:,None]
    xx=torch.tensor(np.clip((x-mean)/scale,-4,4),dtype=torch.float64)
    yy=torch.tensor(np.nan_to_num(y),dtype=torch.float64);w=torch.tensor(weight,dtype=torch.float64)
    net=nn.Sequential(nn.Linear(x.shape[1],METHOD['hidden']),nn.Tanh(),nn.Linear(METHOD['hidden'],3)).double()
    opt=torch.optim.AdamW(net.parameters(),lr=METHOD['learning_rate'],weight_decay=METHOD['weight_decay'])
    for _ in range(METHOD['epochs']):
        opt.zero_grad(); pred=net(xx);loss=(nn.functional.smooth_l1_loss(pred,yy,reduction='none',beta=.5)*w).sum()/w.sum()
        loss=loss+.015*sum(p.square().mean() for p in net.parameters());loss.backward();opt.step()
    return {'mean':mean.tolist(),'scale':scale.tolist(),'w1':net[0].weight.T.detach().tolist(),'b1':net[0].bias.detach().tolist(),'w2':net[2].weight.T.detach().tolist(),'b2':net[2].bias.detach().tolist(),'format':'pvz-event-advantage-v1'}

def fit():
    import random
    from run_games import receipt
    labels=read(BASE/'splits.json')['train'].copy()
    random.Random(METHOD['seed']).shuffle(labels);fold={k:i%METHOD['folds'] for i,k in enumerate(labels)}
    frozen={}
    method_path=OUT/'learning-plan.json'
    if method_path.exists():assert read(method_path)==METHOD
    else:dump(method_path,METHOD)
    for side in SIDES:
        rows=rows_for(labels,side);candidate_rows=[]
        for k in range(METHOD['folds']):
            val=[r for r in rows if fold[r['label']]==k]
            model=network([r for r in rows if fold[r['label']]!=k])
            for row in val:candidate_rows.append((row,model))
        scores=[]
        for margin in METHOD['margins']:
            per={l:[] for l in labels}; lost=0; changed=0
            for row,model in candidate_rows:
                k=choose(model,row['event'],margin);b=row['arms'][0];a=row['arms'][k]
                per[row['label']].append(utility(a,side)-utility(b,side));lost+=(b['regular']==side and a['regular']!=side);changed+=k!=0
            scores.append({'margin':margin,'mean_opening_gain':float(np.mean([np.mean(v) if v else 0. for v in per.values()])),'lost_regular_win_events':lost,'intervened_events':changed})
        best=max(scores,key=lambda r:(r['mean_opening_gain'],-r['lost_regular_win_events'],r['margin']))
        model=network(rows);model['margin']=best['margin'];model['side']=side
        path=OUT/('student-'+side+'.json');dump(path,model)
        bases=[read(receipt(l,'r22','both','trace')) for l in labels]
        true_opportunities=sum(any(a['regular']==side for r in rows if r['label']==b['label'] for a in r['arms'].values()) for b in bases if b['regular']!=side)
        frozen[side]={'sha256':sha(path),'margin':model['margin'],'decision_states':len(rows),'openings':len(labels),'openings_with_decisions':len(set(r['label'] for r in rows)),
                      'paired_alternatives':sum(v is not None for r in rows for v in r['target']),'different_outcome_labels':sum(v not in (0.,None) for r in rows for v in r['target']),
                      'base_regular':dict(Counter(b['regular'] for b in bases)),'extra_winnable_openings_one_fork':true_opportunities,'cross_validation':scores}
    frozen['plan_sha256']=sha(OUT/'plan.json');frozen['development_openings']=labels
    frozen['fit_input_hashes']={str(p.relative_to(OUT)):sha(p) for l in labels for p in (OUT/'games'/l).glob('r22-*.json')}
    frozen['native_binary_sha256']=sha(BINARY)
    dump(OUT/'freeze.json',frozen)
    print({s:{k:v for k,v in frozen[s].items() if k!='cross_validation'} for s in SIDES},flush=True)

if __name__=='__main__':fit()

