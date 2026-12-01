from joint_draft import *
from copy import deepcopy
from functools import lru_cache
ZERO=np.zeros(4)
H=np.array([[1,1,1,1],[1,-1,1,-1],[1,1,-1,-1],[1,-1,-1,1]],float)
def origin():return {s:{k:ZERO.tolist() for k in ['draft','fight']} for s in SIDES}
@lru_cache(None)
def bundle_base():return read(BUNDLE)
@lru_cache(None)
def basis():return read(OUT/'basis.json')
def make_basis():
    path=OUT/'basis.json'
    if path.exists():return
    differences={s:[] for s in SIDES}
    for sc in get(PREVIOUS/'train-openings.gz')[:48]:
        decks={s:[] for s in SIDES};bans=[]
        for a,sampling in zip(sc['draft_history'],sc['sampling']):
            side=a['side'];pair=[a['card'],sampling['native_first']]
            if pair[0]!=pair[1]:
                h=representation(games.HEADS,side,a,decks,bans,pair)
                differences[side].append(h[1]-h[0])
            if a['card'] is not None:(bans if a['kind']=='ban' else decks[side]).append(a['card'])
    output={}
    for side,delta in differences.items():
        x=np.array(delta);assert len(x)>100
        _,sv,vectors=np.linalg.svd(x,full_matrices=False)
        w=bundle_base()[side]['output']['weights'][0]
        gap=float(np.median(np.abs(x@w)))
        steps=np.clip(.8*gap/np.maximum(.01,np.quantile(abs(x@vectors[:4].T),.65,axis=0)),.13,.85)
        output[side]=dict(directions=(vectors[:4]*steps[:,None]).tolist(),contrasts=len(x),steps=steps.tolist(),gap=gap)
    save(path,output)
def write_draft(directory,name,params):
    if all(not np.any(params[s]) for s in SIDES):return BUNDLE,games.HEADS
    base=bundle_base();override=dict(base);heads=dict(games.HEADS[0])
    for s in SIDES:
        w=np.asarray(base[s]['output']['weights'])+np.asarray(params[s])@np.asarray(basis()[s]['directions'])
        override[s]=dict(base[s],output=dict(base[s]['output'],weights=w.tolist()))
        heads[s]=dict(heads[s],output=[np.asarray(w,dtype=np.float32),heads[s]['output'][1]])
    override['joint_parent_bundle_sha256']=read(OUT/'plan.json')['starting_hashes']['draft']
    output=directory/(name+'-draft.json');save(output,override)
    return output,(heads,*games.HEADS[1:])
def combat(directory,name,side,params):
    a=np.asarray(params)
    if side=='plant':
        if not np.any(a):return STARTS['plant']
        model=read(STARTS['plant']);w=np.asarray(model['w2']);b=np.asarray(model['b2'])
        rng=np.random.default_rng(79061)
        for k in range(3):
            w[:,k]+=.22*a[k]*rng.choice([-1,1],len(w));b[k]+=.50*a[k]
        model.update(w2=w.tolist(),b2=b.tolist(),margin=float(model['margin']+.4*a[3]))
        path=directory/(name+'-plant.json');save(path,model);return path
    if not np.any(a):return {k:STARTS[k] for k in ['spawn','flags']}
    spawn=read(STARTS['spawn']);flags=read(STARTS['flags']);rng=np.random.default_rng(79062)
    w=np.asarray(spawn['w2']);w[:,0]+=.30*a[0]*rng.choice([-1,1],len(w));spawn['w2']=w.tolist();spawn['b2'][0]+=.75*a[0]
    for k,i,mag,bias in [('split',1,.38,.85),('red',2,.58,0.),('blue',2,.58,0.),('unit',3,.40,.75)]:
        h=flags[k];h['out']=(np.asarray(h['out'])+a[i]*mag*rng.choice([-1,1],len(h['out']))).tolist();h['offset']+=bias*a[i]
    out={}
    for k,m in [('spawn',spawn),('flags',flags)]:
        out[k]=directory/(name+'-'+k+'.json');save(out[k],m)
    return out

