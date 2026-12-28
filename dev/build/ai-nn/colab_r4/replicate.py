"""Two paired robustness runs per freeze. Only the RNG seed varies, never the sealed game split."""
import sys
from pathlib import Path
import hashlib,json
payload=Path(sys.argv[sys.argv.index('--input')+1]).resolve()
out=Path(sys.argv[sys.argv.index('--output')+1]).resolve()
seed=int(out.name.split('-')[-1])
assert seed in (83261222,83261223)
assert payload.parent.parent==out.parent and payload.name=='payload'
manifest=json.loads((payload/'manifest.json').read_text('utf-8'))
for script in ('trainer_v2.py','networks.py','corpus.py','deckvalue_attr.py'):
    assert hashlib.sha256((payload/script).read_bytes()).hexdigest()==manifest['files'][script]
sys.path.insert(0,str(payload))
import trainer_v2 as tr
import numpy as np
import torch
from verify_and_collect_r4 import plant_roles
base_configs=tr.configs
base_fit=tr.fit_head
def paired():
    jobs=[dict(job,seed=seed) for job in base_configs() if job['id'].startswith(('P4_','P5_'))]
    if 'P6_r4_targeted' in sys.argv:
        jobs.append(dict(jobs[-1],id='P6_r4_targeted',targeted_v1=True))
    return jobs

base_adjust=tr.public_adjust
def targeted(data,pack,anchor):
    out=base_adjust(data,pack,anchor)
    flags=np.zeros((len(data.keys)+2,5),bool)
    for idx,key in enumerate(data.keys):
        c=data.catalogs[-1].get(key,{})
        b=c.get('behavior')
        flags[idx]=[b in {'ash','chili','ghost','doom'},b=='magnet',bool(c.get('metal')),b in tr.FIRE, c.get('side')=='zombie' and b!='secret']
    for k in range(0,len(pack.row),1024):
        sl=slice(k,k+1024)
        own=flags[pack.pools[sl,0]].sum(1)
        enemy=flags[pack.pools[sl,1]].sum(1)
        ok=pack.mask[sl]&~pack.ban[sl,None]
        # Only after real public picks. A weak prior can enter the top eight without becoming mandatory.
        leader=np.where(ok,anchor[sl],-np.inf).max(1)
        for role,need in ((0,(own[:,3]>=1)&(enemy[:,4]>=2)),(1,enemy[:,2]>=1)):
            eligible=flags[pack.candidates[sl],role]&ok
            ix=np.flatnonzero(eligible.any(1)&need&(own[:,role]==0))
            if not len(ix):continue
            order=np.where(eligible[ix],anchor[sl][ix],-np.inf).argmax(1)
            gap=np.where(enemy[ix,2]>=2,.45,.95) if role else np.where(enemy[ix,4]>=4,.55,1.05)
            out[k+ix,order]=np.maximum(out[k+ix,order],leader[ix]-gap)
    return out

@torch.inference_mode()
def audit(head,data,pack,device):
    # Identical public prefixes in each within-freeze comparison. No future information.
    ix=np.flatnonzero((data.fold[pack.row]==-1)&(data.versions[pack.row]==1)&~pack.ban)
    m=data.catalogs[-1]
    role=np.zeros((len(data.keys)+2,6),bool)
    for i,key in enumerate(data.keys):
        card=m.get(key,{})
        r=plant_roles(card)
        role[i]=[r['big'],r['small'],r['defense'],r['burst'],r['magnet'],bool(card.get('metal'))]
    net=tr.DraftHead(head,width=len(head['cards'][0])).to(device).eval()
    c=pack.candidates[ix]; mask=pack.mask[ix]
    logits=np.empty(c.shape,np.float32)
    for lo in range(0,len(ix),512):
        sub=ix[lo:lo+512]
        scores=net(*(torch.as_tensor(x[sub],device=device) for x in (pack.pools,pack.flags,pack.candidates)))
        logits[lo:lo+len(sub)]=scores.cpu().numpy()
    logits[~mask]=-np.inf
    top=(-logits).argsort(1,kind='stable')[:,:8]
    ids=np.arange(len(ix))[:,None]
    z=logits[ids,top]
    p=np.exp(z-z[:,0:1])
    p/=p.sum(1,keepdims=True)
    mine=role[pack.pools[ix,0]].any(1)
    metal=role[pack.pools[ix,1],5].any(1)
    ans={'public_pick_rows':len(ix)}
    for name,t,cond in [('duplicate',0,mine[:,0]),('early_missing',1,mine[:,0]&~mine[:,1]),
                        ('block_missing',2,mine[:,0]&~mine[:,2]),('ash_missing',3,mine[:,0]&~mine[:,3]),
                        ('magnet_metal',4,metal&~mine[:,4])]:
        use=cond&(role[c,t]&mask).any(1)
        selected=role[c[ids,top],t][use]
        ans[name]={'legal_prefixes':int(use.sum()),'argmax':int(selected[:,0].sum()),
                   'mean_top8_probability':float((p[use]*selected).sum(1).mean()) if use.any() else None}
    return ans
def fit(data,pack,anchor,mean,std,weights,side,job,device,calibration=None):
    tr.public_adjust=targeted if job.get('targeted_v1') else base_adjust
    try:
        head,report=base_fit(data,pack,anchor,mean,std,weights,side,job,device,calibration=calibration)
    finally:
        tr.public_adjust=base_adjust
    report['public_diagnostic']=audit(head,data,pack,device)
    return head,report
tr.fit_head=fit
tr.configs=paired
tr.main()
receipt=tr.read_json(out/'run-receipt.json')
if set(receipt['jobs_complete'])!=set(receipt['jobs_requested']):raise RuntimeError('unfinished replicate')
