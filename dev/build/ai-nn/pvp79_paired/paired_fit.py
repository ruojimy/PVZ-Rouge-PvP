"""Paired ranking on opposite 600-second flips, with native r22 as the abstention."""
from setup_study import *
from collections import Counter,defaultdict
import numpy as np
from learn import predictions

def archived_rows():
    rows=[]
    for path in sorted((NIGHT/'train').glob('*.gz')):
        a=gzread(path)
        for r in a['sides']['zombie']['rows']:
            e=r['event'];o=r['outcomes']
            if '1' not in o or o['1']['actions'][0][-1]!='deployed':continue
            assert not r['path'] and e['actions'][1]['legal']
            rows.append(dict(seed=a['seed'],card=e['actions'][1]['card'],tick=e['tick'],prefix=e['prefix'],
                features=e['features'],before=o['0']['regular'],after=o['1']['regular'],window='archive'))
    return rows

def collect(stage):
    items=gzread(OUT/'cohorts.json.gz')[stage]
    return [r for sc in items for r in gzread(OUT/'receipts'/(stage+'-'+str(sc['seed'])+'.gz'))['result']]
def sign(r):
    return {('plant','zombie'):1,('zombie','plant'):-1}.get((r['before'],r['after']),0)
def strict_pairs(rows):
    by=defaultdict(lambda:[[],[]])
    for i,r in enumerate(rows):
        s=sign(r)
        if s:by[r['card']][int(s<0)].append(i)
    pairs=[];used=set()
    for card,(pos,neg) in sorted(by.items(),key=lambda kv:(min(map(len,kv[1])),kv[0])):
        options=sorted((abs(rows[p]['tick']-rows[n]['tick']),p,n) for p in pos for n in neg if rows[p]['seed']!=rows[n]['seed'])
        for _,p,n in options:
            keys={rows[p]['seed'],rows[n]['seed']}
            if used.isdisjoint(keys):
                used.update(keys);pairs.append((p,n))
    return pairs

def ref(r):
    return {k:r[k] for k in ['seed','card','tick','prefix','before','after','window']}

def fit():
    from torch import nn
    import torch
    torch.set_num_threads(1);torch.manual_seed(1201)
    rows=archived_rows()+collect('augment')
    unique={}
    for r in rows:
        key=(r['seed'],r['prefix'])
        if key in unique:assert (unique[key]['before'],unique[key]['after'])==(r['before'],r['after'])
        unique[key]=r
    rows=list(unique.values())
    pairs=strict_pairs(rows)
    assert pairs,'no genuine opposite-outcome training pair'
    # Use board, finances and legal spawn geometry. Deck IDs would let a small
    # contrast set memorize a complete opening even when the board is similar.
    cols=[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,21,22,23,24,25,26,27,36,37,38,45,46,47,49,50]
    x=np.array([r['features'] for r in rows]);assert x.shape[1]==535
    mean=x.mean(0);scale=np.maximum(x.std(0),.12)
    xx=torch.from_numpy(np.clip((x-mean)/scale,-4,4)[:,cols].copy()).double()
    idx_pos,idx_neg=map(list,zip(*pairs))
    net=nn.Sequential(nn.Linear(len(cols),4),nn.Tanh(),nn.Linear(4,1)).double()
    opt=torch.optim.AdamW(net.parameters(),lr=.009,weight_decay=.09)
    flat=[i for i,r in enumerate(rows) if r['before']==r['after']]
    for epoch in range(120):
        score=net(xx).squeeze(1);a,b=score[idx_pos],score[idx_neg]
        loss=nn.functional.softplus(b-a).mean()+.6*(nn.functional.softplus(.35-a).mean()+nn.functional.softplus(.35+b).mean())
        if flat:loss=loss+.18*score[flat].square().mean()
        loss=loss+.05*sum(v.square().mean() for v in net.parameters())
        opt.zero_grad();loss.backward();opt.step()
    w1=np.zeros((535,4));w1[cols]=net[0].weight.detach().numpy().T
    w2=np.zeros((4,3));w2[:,0]=net[2].weight.detach().numpy()[0]
    m=dict(format='pvz-event-advantage-v1',side='zombie',feature_version=read(MODELS/'zombie-final.json')['feature_version'],
        mean=mean.tolist(),scale=scale.tolist(),w1=w1.tolist(),w2=w2.tolist(),b1=net[0].bias.detach().tolist(),
        b2=[net[2].bias.item(),-100.,-100.],margin=.35)
    save(MODELS/'paired.json',m)
    def score(r):return predictions(m,{'features':r['features']})[0]
    save(OUT/'fit.json',dict(sha256=sha(MODELS/'paired.json'),time=__import__('common').timestamp(),sources=['overnight train','augment'],
        rows=len(rows),seeds=len({r['seed'] for r in rows}),strict_sign_counts=dict(Counter(sign(r) for r in rows)),
        ties_for_regularization=len(flat),features=cols,threshold=.35,epochs=120,pairs=[{'positive':ref(rows[a]),'negative':ref(rows[b])} for a,b in pairs],
        cards=dict(Counter(rows[a]['card'] for a,b in pairs)),correct_training_pairs=sum(bool(score(rows[a])>.35>=score(rows[b])) for a,b in pairs)))
    print('trained',len(pairs),dict(Counter(rows[a]['card'] for a,b in pairs)),sha(MODELS/'paired.json'),flush=True)
if __name__=='__main__':fit()

