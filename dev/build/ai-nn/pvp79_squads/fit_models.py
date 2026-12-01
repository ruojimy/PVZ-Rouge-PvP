from collect import *
from paired_fit import ref
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
torch.set_num_threads(1)
def dense(width,hidden=12):
    return nn.Sequential(nn.Linear(width,hidden),nn.Tanh(),nn.Linear(hidden,1)).float()
def export(net,m,s):
    return dict(mean=m.tolist(),scale=s.tolist(),w=net[0].weight.detach().T.tolist(),
        bias=net[0].bias.detach().tolist(),out=net[2].weight.detach()[0].tolist(),offset=net[2].bias.item())
def fit_head(items,rank):
    # Each item is a decision, candidate matrix, teacher target and sample weight.
    flat=np.asarray([x for matrix,y,w in items for x in matrix],dtype='float32')
    m=flat.mean(0);s=np.maximum(.1,flat.std(0))
    width=flat.shape[1];maximum=max(len(a) for a,_,_ in items)
    x=np.zeros((len(items),maximum,width),np.float32);mask=np.zeros(x.shape[:2],bool)
    labels=[];weights=[]
    for i,(a,y,w) in enumerate(items):
        x[i,:len(a)]=np.clip((np.asarray(a)-m)/s,-4,4)
        mask[i,:len(a)]=True;labels.append(y);weights.append(w)
    xx=torch.tensor(x);valid=torch.tensor(mask);weight=torch.tensor(weights,dtype=torch.float32)
    yy=torch.tensor(labels,dtype=torch.long if rank else torch.float32)
    model=dense(width);opt=torch.optim.AdamW(model.parameters(),lr=.005,weight_decay=.035)
    for _ in range(45):
        for batch in torch.randperm(len(xx)).split(128):
            pred=model(xx[batch]).squeeze(-1)
            err=(F.cross_entropy(pred.masked_fill(~valid[batch],-1e6),yy[batch],reduction='none') if rank
                 else F.binary_cross_entropy_with_logits(pred[:,0],yy[batch],reduction='none'))
            loss=(err*weight[batch]).sum()/weight[batch].sum()
            opt.zero_grad();loss.backward();opt.step()
    return export(model,m,s)
def teacher_data(records):
    data={k:[] for k in ['split','red','blue','unit']}
    for r in records:
        weight=1.5 if r['command'] else 1.
        data['split'].append(([r['ctx']],int(r['dual']),weight))
        if not r['dual'] or not r.get('sites') or r['miss']>.8:continue
        sites=r['sites'];rr=r['red'];bb=r['blue']
        data['red'].append(([q[0] for q in sites],rr,weight))
        indices=[i for i in range(len(sites)) if i!=rr]
        data['blue'].append(([sites[i][1] for i in indices],indices.index(bb),weight))
        for x,target in r['units']:data['unit'].append(([x],int(target),weight/max(1,len(r['units']))))
    return data
def infer(model,x):
    z=np.clip((np.asarray(x)-model['mean'])/model['scale'],-4,4)
    return np.tanh(z@np.asarray(model['w'])+model['bias'])@np.asarray(model['out'])+model['offset']
def fidelity(models,items):
    out={}
    for k,rows in items.items():
        ok=0;pos=neg=tp=tn=0
        for a,y,_ in rows:
            v=infer(models[k],a)
            pred=int(np.argmax(v)) if k in ['red','blue'] else int(v[0]>0)
            ok+=pred==y
            if k in ['split','unit']:
                pos+=y==1;neg+=y==0;tp+=y==pred==1;tn+=y==pred==0
        out[k]=dict(n=len(rows),correct=ok,positive=pos,negative=neg,tp=tp,tn=tn)
    return out
def train_spawn(rows):
    cols=[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,21,22,23,24,25,26,27,36,37,38,45,46,47,49,50,535,536,537,538]
    x=np.array([r['features'] for r in rows]);assert x.shape[1]==539
    m=x.mean(0);s=np.maximum(x.std(0),.12)
    xx=torch.tensor(np.clip((x-m)/s,-4,4)[:,cols],dtype=torch.float32)
    pairs=strict_pairs(rows);assert len(pairs)>0
    pos,neg=zip(*pairs);target=torch.tensor([sign(r) for r in rows],dtype=torch.float32)
    stable=[i for i,r in enumerate(rows) if r['before']==r['after']]
    model=dense(len(cols),6);opt=torch.optim.AdamW(model.parameters(),lr=.009,weight_decay=.08)
    for _ in range(120):
        y=model(xx).squeeze(-1);a=y[list(pos)];b=y[list(neg)]
        loss=F.softplus(b-a).mean()+.55*(F.softplus(.35-a).mean()+F.softplus(.35+b).mean())
        strict=target!=0
        loss+=.25*F.softplus(-target[strict]*y[strict]).mean()+.18*y[stable].square().mean()+.05*sum(z.square().mean() for z in model.parameters())
        opt.zero_grad();loss.backward();opt.step()
    enc=export(model,m,s);w1=np.zeros((539,6));w1[cols]=enc['w'];w2=np.zeros((6,3));w2[:,0]=enc['out']
    data=dict(format='pvz-event-advantage-v1',side='zombie',mean=m.tolist(),scale=s.tolist(),w1=w1.tolist(),w2=w2.tolist(),
        b1=enc['bias'],b2=[enc['offset'],-100,-100],margin=.35)
    return data,[dict(pos=ref(rows[a]),neg=ref(rows[b])) for a,b in pairs]
def fit_flags():
    torch.manual_seed(791201)
    scenes=gzread(OUT/'train-openings.gz');train=[];dev=[];nt=nd=0
    for i,sc in enumerate(scenes):
        r=gzread(OUT/'receipts'/('collect-'+str(sc['seed'])+'.gz'))['data']['teacher']
        if i%5==0:dev.extend(r);nd+=1
        else:train.extend(r);nt+=1
    items=teacher_data(train);models={k:fit_head(v,k in ['red','blue']) for k,v in items.items()}
    flags=OUT/'flags.json';save(flags,models)
    save(OUT/'flag-fit.json',dict(time=timestamp(),flags=sha(flags),train_hash=sha(OUT/'train-openings.gz'),
        flag_train_openings=nt,flag_dev_openings=nd,flag_train_rows=len(train),flag_dev_rows=len(dev),
        head_examples={k:len(v) for k,v in items.items()},flag_dev=fidelity(models,teacher_data(dev)),
        representable_train=sum(r.get('miss',1e9)<=.8 for r in train),active_train=sum(r['dual'] for r in train)))
def main():
    if not (OUT/'flag-fit.json').exists():fit_flags()
    flag_report=read(OUT/'flag-fit.json')
    assert sha(OUT/'flags.json')==flag_report['flags'] and sha(OUT/'train-openings.gz')==flag_report['train_hash']
    torch.manual_seed(791201)
    rows=unique(archive()+new_rows())
    spawn,pairs=train_spawn(rows);save(OUT/'spawn.json',spawn)
    save(OUT/'fit.json',dict(flag_report,time=timestamp(),runner=sha(BINARY),spawn=sha(OUT/'spawn.json'),
        blind_hash=sha(OUT/'blind-openings.gz'),spawn_states=len(rows),spawn_pairs=pairs))
if __name__=='__main__':
    if '--flags' in sys.argv:fit_flags()
    else:main()

