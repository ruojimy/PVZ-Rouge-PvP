from joint_weights import *
import time
def freeze():
    names={'runner':BINARY,'room':ROOM,'draft':BUNDLE,**STARTS}
    plan=dict(version=VERSION,starting_hashes={k:sha(v) for k,v in names.items()},rounds=2,axes=4,train_reps=3,
              train_seed=121600000,blind_seeds=list(range(122700000,122700024)),mirror_n=8,
              training='Antithetic draft and combat output perturbations in a crossed 2x2 game per seed, four orthogonal directions per seat; both seats updated simultaneously after each round.',
              opponent_cycle=['r22 combat and released draft','frozen opposing snapshot','frozen opposing snapshot'],
              utility='regular win +1 with up to .10 for early finish, loss -1, draw -.35, unfinished -.55 with bounded .04 HP adjustment',
              update='Hadamard inverse of mean paired terminal advantages normalized per seat and module; coordinate step clipped to .65 per round; no outcome-based arm filtering.',
              evaluation='24 paired seeds per seat: 8 native builtin r22 draft+combat, 8 released draft+r22 combat, 8 original research draft+combat. Each panel is half native greedy and half top-eight.',
              compare=['reference','old','draft','fight','joint'],admission='if native cold admission fails in any draft arm, move all arms for that slot to the same preassigned reserve seed; record every rejected seed',
              train_limit=600,eval_limit=1200,storage_cap_gib=2,free_floor_gib=40,workers=2)
    dest=OUT/'plan.json'
    if dest.exists():assert read(dest)==plan
    else:save(dest,plan)
    make_basis()
def cache_task(label,fn):
    path=REC/(label+'.gz')
    if path.exists():
        try:
            d=get(path);assert d['label']==label;return d
        except (ValueError,OSError,EOFError,AssertionError, __import__('zlib').error):
            path.rename(path.with_suffix('.'+str(time.time_ns())+'.corrupt'))
    with TemporaryDirectory(dir=WORK,prefix='params-') as d:
        disk();res=fn(Path(d))
    res['label']=label;write_receipt(path,res);return res
def cohorts(seed,bundles,builtin,style):
    errors=[]
    for i in range(10):
        actual=seed+i*1000000;openers={}
        for name,(path,heads) in bundles.items():
            sc,err=draft(actual,path,heads,builtin,style)
            if err:
                errors.append(dict(seed=actual,arm=name,reason=err));break
            openers[name]=sc
        else:
            assert len({v['terrain_hash'] for v in openers.values()})==1
            return openers,errors
    raise RuntimeError(('draft admission exhausted',seed,errors))
def fight(p,sc,side,me,foe,limit):
    return run_game(p,sc,me if side=='plant' else foe,foe if side=='plant' else me,limit)
def train_one(directory,centers,wave,side,index,rep):
    other=opposite(side);direction=H[index];delta=1. if wave==1 else .85
    foe_draft=ZERO if rep==0 else centers[other]['draft']
    foe=None if rep==0 else combat(directory,'foe',other,centers[other]['fight'])
    bundles={};brains={}
    for key,sign in [('minus',-1),('plus',1)]:
        bundles[key]=write_draft(directory,key,{side:np.asarray(centers[side]['draft'])+sign*delta*direction,other:foe_draft})
        brains[key]=combat(directory,key,side,np.asarray(centers[side]['fight'])+sign*delta*direction)
    seed=121600000+wave*10000+SIDES.index(side)*1000+index*10+rep
    scenes,errors=cohorts(seed,bundles,[],['top4','top8','greedy'][rep])
    results={}
    for d,sc in scenes.items():
        with games.corpus(sc) as p:results[d]={b:fight(p,sc,side,me,foe,600) for b,me in brains.items()}
    return dict(wave=wave,side=side,axis=index,rep=rep,seed=seed,openings=scenes,rejected=errors,games=results)
def parallel(jobs,fn,name):
    from concurrent.futures import as_completed
    with ThreadPoolExecutor(2) as pool:
        fs=[pool.submit(fn,*j) for j in jobs]
        result=[]
        for n,f in enumerate(as_completed(fs),1):
            result.append(f.result())
            if n%6==0 or n==len(fs):print(timestamp(),name,n,'/',len(fs),flush=True)
    return result
def train():
    state=origin()
    for wave in [1,2]:
        def run(s,i,j):
            return cache_task(f'wave{wave}-{s}-{i}-{j}',lambda d:train_one(d,state,wave,s,i,j))
        receipts=parallel([(s,i,j) for s in SIDES for i in range(4) for j in range(3)],run,'train'+str(wave))
        new=deepcopy(state);stats={}
        for s in SIDES:
            contrasts={k:np.zeros(4) for k in ['draft','fight']}
            for row in sorted(receipts,key=lambda x:x['label']):
                if row['side']!=s:continue
                score=np.asarray([[reward(row['games'][d][b],s) for b in ['minus','plus']] for d in ['minus','plus']])
                contrasts['draft'][row['axis']]+=(score[1,:]-score[0,:]).mean()/3
                contrasts['fight'][row['axis']]+=(score[:,1]-score[:,0]).mean()/3
            stats[s]={}
            for k,comp in contrasts.items():
                grad=H.T@comp/4
                # Small time-only contrasts should not trigger a full-sized update.
                change=.65*grad/max(.12,float(np.max(abs(grad))))
                new[s][k]=np.clip(np.asarray(state[s][k])+change,-1.25,1.25).tolist()
                stats[s][k]=dict(contrasts=comp.tolist(),step=change.tolist())
        save(OUT/f'round-{wave}.json',dict(before=state,after=new,updates=stats))
        state=new
    return state
def export(state):
    folder=OUT/'models';folder.mkdir(exist_ok=True)
    d,_=write_draft(folder,'joint',{s:state[s]['draft'] for s in SIDES})
    p=combat(folder,'joint','plant',state['plant']['fight']);z=combat(folder,'joint','zombie',state['zombie']['fight'])
    paths={'draft':d,'plant':p,**z}
    save(OUT/'freeze.json',dict(time=timestamp(),state=state,models={k:dict(path=str(v),sha256=sha(v)) for k,v in paths.items()},
        plan_sha256=sha(OUT/'plan.json'),basis_sha256=sha(OUT/'basis.json')))

