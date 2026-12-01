import experiment as e
from experiment import (SIDES,OUT,MODELS,REC,SHIPPED,WORK,weights,draft_api,games,
                        save,read,get,sha,scenes,checkpoint,parallel,opposite,game,
                        reward,env_for,timestamp,np,deepcopy,Counter,Path)
from scipy.stats import binomtest

def basis_draft(i):
    def run(_):
        openings,errors=scenes(180030000+i,{'base':e.BASE},[],'top8')
        return dict(opening=openings['base'],rejected=errors)
    return checkpoint(f'basis-{i:02}',run)

def basis():
    rows=parallel([(i,) for i in range(16)],basis_draft,'basis')
    output={}
    for side in SIDES:
        differences=[]
        for row in rows:
            sc=row['opening'];decks={s:[] for s in SIDES};bans=[]
            for a,sampling in zip(sc['draft_history'],sc['sampling']):
                if a['side']==side and a['card']!=sampling['first']:
                    h=draft_api.representation(games.HEADS,side,a,decks,bans,[a['card'],sampling['first']])
                    differences.append(h[1]-h[0])
                if a['card'] is not None:
                    (bans if a['kind']=='ban' else decks[a['side']]).append(a['card'])
        x=np.asarray(differences)
        assert len(x)>64
        _,_,v=np.linalg.svd(x,full_matrices=False)
        gap=float(np.median(abs(x@np.array(e.PROFILE['draft'][side]['output']['weights'][0]))))
        steps=np.clip(.8*gap/np.maximum(.01,np.quantile(abs(x@v[:4].T),.65,axis=0)),.13,.85)
        output[side]=dict(contrasts=len(x),gap=gap,steps=steps.tolist(),directions=(v[:4]*steps[:,None]).tolist())
    save(OUT/'basis.json',output)

def policy(path,revision,parts):
    profile=dict(e.PROFILE,revision=revision,origin_sha256={k:sha(v) for k,v in parts.items()})
    for k,v in parts.items():profile[k]=read(v)
    profile['training_parent_policy_sha256']=sha(SHIPPED)
    save(path,profile)
    return path

def combat_parts(directory,label,side,params):
    paths=weights.combat(directory,label,side,params)
    return {'plant':paths} if side=='plant' else paths

def train(side,axis,rep):
    def run(directory):
        direction=weights.H[axis]
        bundles={};policies={}
        for label,sign in [('minus',-1),('plus',1)]:
            params=sign*direction
            bundles[label]=weights.write_draft(directory,label,{side:params,opposite(side):weights.ZERO})
            pieces=combat_parts(directory,label,side,params)
            policies[label]=policy(directory/(label+'.json'),f'fit-{side}-{axis}-{rep}-{label}',pieces)
        builtin=[opposite(side)] if rep==0 else []
        foe=opposite(side) if builtin else ''
        seed=180050000+SIDES.index(side)*100+axis*2+rep
        # Counterbalance style across opponent and axis; both arms use the same draw stream.
        style='top8' if (axis+rep)%2 else 'greedy'
        openings,rejected=scenes(seed,bundles,builtin,style)
        results={}
        for k,sc in openings.items():
            with games.corpus(sc) as p:
                results[k]={b:game(p,sc,profile,foe,600) for b,profile in policies.items()}
        return dict(side=side,axis=axis,rep=rep,foe=foe,style=style,openings=openings,rejected=rejected,results=results)
    return checkpoint(f'train-{side}-{axis}-{rep}',run)

def freeze(rows):
    state=weights.origin()
    values={}
    for s in SIDES:
        contrasts={k:np.zeros(4) for k in ['draft','fight']}
        for r in rows:
            if r['side']!=s:continue
            scores=np.asarray([[reward(r['results'][d][b],s) for b in ['minus','plus']] for d in ['minus','plus']])
            contrasts['draft'][r['axis']]+=(scores[1,:]-scores[0,:]).mean()/2
            contrasts['fight'][r['axis']]+=(scores[:,1]-scores[:,0]).mean()/2
        values[s]={}
        for k,comp in contrasts.items():
            grad=weights.H.T@comp/4
            state[s][k]=(.55*grad/max(.12,float(np.max(abs(grad))))).tolist()
            values[s][k]=comp.tolist()
    d,_=weights.write_draft(MODELS,'candidate',{s:state[s]['draft'] for s in SIDES})
    parts={'draft':d}
    for s in SIDES:parts.update(combat_parts(MODELS,'candidate',s,state[s]['fight']))
    path=policy(MODELS/'seat-policy-v1.json','pvp80-r1-native-fit-01',parts)
    save(OUT/'freeze.json',dict(time=timestamp(),state=state,contrasts=values,plan=sha(OUT/'plan.json'),
         basis=sha(OUT/'basis.json'),training={r['label']:sha(REC/(r['label']+'.gz')) for r in rows},
         parts={k:dict(path=str(p),sha256=sha(p)) for k,p in parts.items()},package=sha(path)))

def blind(side,i):
    def run(directory):
        f=read(OUT/'freeze.json')
        new,_=weights.write_draft(directory,'blind',{side:f['state'][side]['draft'],opposite(side):weights.ZERO})
        heads=games.prepare.load_heads(new)
        parts={k:Path(v['path']) for k,v in f['parts'].items() if k in (['plant'] if side=='plant' else ['spawn','flags'])}
        candidate=policy(directory/'tested.json','blind-'+side,parts)
        builtin,style,foe=env_for(side,i)
        openings,rej=scenes(180080000+SIDES.index(side)*100+i,{'old':e.BASE,'new':(new,heads)},builtin,style)
        results={};cache={};digests={}
        for k,sc in openings.items():
            with games.corpus(sc) as p:
                digests[k]=key=(sha(p/'cold.json'),sha(p/'draw.json'))
                if key not in cache:cache[key]=[game(p,sc,profile,foe,1200) for profile in (SHIPPED,candidate)]
                a,b=cache[key]
                results['shipped' if k=='old' else 'draft']=a
                results['combat' if k=='old' else 'joint']=b
        return dict(side=side,style=style,foe=foe,openings=openings,rejected=rej,results=results,cold=digests,games=2*len(cache))
    return checkpoint(f'blind-{side}-{i:02}',run)

def package_smoke(i):
    def run(_):
        f=read(OUT/'freeze.json')
        path=MODELS/'seat-policy-v1.json'
        assert sha(path)==f['package']
        d=Path(f['parts']['draft']['path'])
        scs,rej=scenes(180095000+i,{'both':(d,games.prepare.load_heads(d))},[],'top8' if i else 'greedy')
        sc=scs['both']
        with games.corpus(sc) as p:
            after=game(p,sc,path,'',1200)
            digest=game(p,sc,path,'',1200,reference=True)
            assert digest==after['digest']
        return dict(opening=sc,rejected=rej,results=after,reference=digest)
    return checkpoint(f'package-{i}',run)

def metrics(rows,side,arm,anchor):
    a=[r['results'][arm] for r in rows];b=[r['results'][anchor] for r in rows]
    gained=sum(x['regular']==side and y['regular']!=side for x,y in zip(a,b))
    lost=sum(x['regular']!=side and y['regular']==side for x,y in zip(a,b))
    return dict(n=len(a),regular=dict(Counter(x['regular'] for x in a)),extended=dict(Counter(x['extended'] for x in a)),
                gained=gained,lost=lost,paired_p=binomtest(gained,gained+lost).pvalue if gained+lost else 1.,
                digest_changed=sum(x['digest']!=y['digest'] for x,y in zip(a,b)),
                deployment_games=sum(x['deploy'].get(side,0)>0 for x in a),deployments=sum(x['deploy'].get(side,0) for x in a),
                decision_games=sum(x['decisions'].get(side,0)>0 for x in a),decisions=sum(x['decisions'].get(side,0) for x in a),
                blue_assignment_games=sum(x['groups'].get('rally_group_blue',0)>0 for x in a),
                blue_assignments=sum(x['groups'].get('rally_group_blue',0) for x in a))

def final(rows,fixed,blind_rows,smoke):
    all_scores={}
    for name,cohort,arms,anchor in [('fixed',fixed,['r22','shipped'],'r22'),('blind',blind_rows,['shipped','draft','combat','joint'],'shipped')]:
        all_scores[name]={}
        for s in SIDES:
            group=[r for r in cohort if r['side']==s]
            groups={'all':group,'vs_r22':[r for r in group if r['foe']],'vs_shipped':[r for r in group if not r['foe']],
                    **{style:[r for r in group if r['style']==style] for style in ['greedy','top8']}}
            all_scores[name][s]={label:{a:metrics(g,s,a,anchor) for a in arms} for label,g in groups.items()}
    def signature(sc):return tuple(tuple(sorted(sc['decks'][s])) for s in SIDES)
    train_open=[sc for r in rows for sc in r['openings'].values()]+[get(REC/f'basis-{i:02}.gz')['opening'] for i in range(16)]
    blind_open=[sc for r in blind_rows for sc in r['openings'].values()]
    fix_open=[r['opening'] for r in fixed]
    seeds=[set(sc['seed'] for sc in op) for op in [train_open,blind_open,fix_open,[r['opening'] for r in smoke]]]
    assert all(seeds[i].isdisjoint(seeds[j]) for i in range(4) for j in range(i))
    train_decks={signature(sc) for sc in train_open}
    for sc in train_open+blind_open+fix_open:
        assert len(sc['draft_history'])==30 and sc['rules']['ranked'] and sc['rules']['build']==e.VERSION
        assert all(sc['rules'][s+'_slots']==len(sc['decks'][s])==7 for s in SIDES)
    counts=dict(fixed_games=len(fixed)*2,training_games=len(rows)*4,blind_cells=len(blind_rows)*4,
                blind_games=sum(r['games'] for r in blind_rows),reference_checks=sum(r['reference'] is not None for r in fixed)+len(smoke),
                combined_package_games=len(smoke),basis_drafts=16)
    save(OUT/'results.json',dict(version=e.VERSION,time=timestamp(),counts=counts,scores=all_scores,seed_counts=list(map(len,seeds)),
        blind_cells_with_seen_deck_pair=sum(any(signature(sc) in train_decks for sc in r['openings'].values()) for r in blind_rows),
        blind_deck_pairs=len({signature(sc) for sc in blind_open}),
        rejected=sum(len(r['rejected']) for r in rows+fixed+blind_rows+smoke)+sum(len(get(REC/f'basis-{i:02}.gz')['rejected']) for i in range(16)),
        package_sha256=read(OUT/'freeze.json')['package']))
    print(timestamp(),'complete',counts,flush=True)

def finish():
    fixed=[get(p) for p in sorted(REC.glob('fixed-*.gz'))];assert len(fixed)==24
    if not (OUT/'basis.json').exists():basis()
    rows=parallel([(s,i,j) for s in SIDES for i in range(4) for j in range(2)],train,'fit')
    if not (OUT/'freeze.json').exists():freeze(rows)
    f=read(OUT/'freeze.json')
    assert sha(OUT/'basis.json')==f['basis'] and sha(OUT/'plan.json')==f['plan']
    assert all(sha(v['path'])==v['sha256'] for v in f['parts'].values())
    blind_rows=parallel([(s,i) for s in SIDES for i in range(16)],blind,'blind')
    smoke=parallel([(i,) for i in range(2)],package_smoke,'combined package')
    final(rows,fixed,blind_rows,smoke)
