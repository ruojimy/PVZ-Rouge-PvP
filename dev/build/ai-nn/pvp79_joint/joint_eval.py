from joint_run import *
from scipy.stats import binomtest
def checkpoints():
    f=read(OUT/'freeze.json');assert f['plan_sha256']==sha(OUT/'plan.json') and f['basis_sha256']==sha(OUT/'basis.json')
    for v in f['models'].values():assert sha(Path(v['path']))==v['sha256']
    return f
def summaries(games_by_seed,arm,anchor,side):
    result=[g[arm] for g in games_by_seed];base=[g[anchor] for g in games_by_seed]
    gained=sum(p['regular']==side and q['regular']!=side for p,q in zip(result,base))
    lost=sum(q['regular']==side and p['regular']!=side for p,q in zip(result,base))
    return dict(n=len(result),regular=dict(Counter(p['regular'] for p in result)),extended=dict(Counter(p['extended'] for p in result)),
        gained=gained,lost=lost,paired_p=float(binomtest(gained,gained+lost).pvalue) if gained+lost else 1.,
        different_games=sum(p['digest']!=q['digest'] for p,q in zip(result,base)),
        deployments=sum(p['deploy'].get(side,0) for p in result),
        interventions=sum(any(a[1] for a in p[side+'_decisions']) for p in result),
        split_games=sum(p['flag_splits']>0 for p in result),verified_splits=sum(p['flag_splits'] for p in result))
def eval_one(dir,idx,side,f):
    other=opposite(side);opp=['builtin','released','old_research'][idx//8];style='greedy' if idx%8<4 else 'top8'
    params=f['state'];builtin=[other] if opp=='builtin' else []
    seed=read(OUT/'plan.json')['blind_seeds'][idx]
    bundles=dict(old=(BUNDLE,games.HEADS),new=write_draft(dir,'new',{side:params[side]['draft'],other:ZERO}))
    scenes,errors=cohorts(seed,bundles,builtin,style)
    originals={s:combat(dir,'original',s,ZERO) for s in SIDES}
    paths={k:Path(v['path']) for k,v in f['models'].items()}
    student=paths['plant'] if side=='plant' else {k:paths[k] for k in ['flags','spawn']}
    foe=originals[other] if opp=='old_research' else None
    matrix={};count=0
    for d in ['old','new']:
        sc=scenes[d]
        with games.corpus(sc) as corpus:
            arms=[('reference',None),('old',originals[side]),('fight',student)] if d=='old' else [('draft',originals[side]),('joint',student)]
            for name,me in arms:
                matrix[name]=fight(corpus,sc,side,me,foe,1200);count+=1
    return dict(seed=seed,side=side,opponent=opp,style=style,openings=scenes,rejected=errors,results=matrix,games_run=count)
def mirror_one(dir,i,f):
    seed=123900000+i;style='greedy' if i<4 else 'top8'
    paths={k:Path(v['path']) for k,v in f['models'].items()}
    bundle=paths['draft']
    scenes,errors=cohorts(seed,{'old':(BUNDLE,games.HEADS),'joint':(bundle,games.prepare.load_heads(bundle))},[],style)
    result={}
    for name,sc in scenes.items():
        with games.corpus(sc) as p:
            m=STARTS if name=='old' else paths
            result[name]=run_game(p,sc,m['plant'],{k:m[k] for k in ['spawn','flags']},1200)
    return dict(seed=seed,style=style,openings=scenes,results=result,rejected=errors)
def evaluate():
    f=checkpoints()
    def one(i,s):return cache_task(f'blind-{s}-{i:02}',lambda d:eval_one(d,i,s,f))
    def mirror(i):return cache_task(f'mirror-{i:02}',lambda d:mirror_one(d,i,f))
    parallel([(i,s) for i in range(24) for s in SIDES],one,'blind')
    parallel([(i,) for i in range(8)],mirror,'mirror')
def draft_change(a,b,side):
    first=None
    for x,y in zip(a['sampling'],b['sampling']):
        if x['card']!=y['card']:
            first={'side':x['side'],'kind':x['kind'],'old':x['card'],'new':y['card']};break
    assert first is None or first['side']==side
    return dict(changed=first is not None,first=first,own_deck=a['decks'][side]!=b['decks'][side],
                own_card_set=set(a['decks'][side])!=set(b['decks'][side]),bans=a['bans']!=b['bans'])
def report():
    f=checkpoints();plan=read(OUT/'plan.json');tr=[get(p) for p in sorted(REC.glob('wave*.gz'))]
    assert len(tr)==48
    all_test=[];score={}
    for s in SIDES:
        rows=[get(REC/f'blind-{s}-{i:02}.gz') for i in range(24)];all_test+=rows
        per={}
        for name,group in [('all',rows)]+[(k,[r for r in rows if r['opponent']==k]) for k in ['builtin','released','old_research']]+[(k,[r for r in rows if r['style']==k]) for k in ['greedy','top8']]:
            mats=[r['results'] for r in group];changes=[draft_change(r['openings']['old'],r['openings']['new'],s) for r in group]
            per[name]=dict(vs_old={a:summaries(mats,a,'old',s) for a in mats[0]},joint_vs_reference=summaries(mats,'joint','reference',s),
                joint_vs_draft=summaries(mats,'joint','draft',s),joint_vs_fight=summaries(mats,'joint','fight',s),
                changed_drafts=sum(x['changed'] for x in changes),own_card_set_changed=sum(x['own_card_set'] for x in changes),
                first_changes=dict(Counter(x['first']['kind'] for x in changes if x['first'])),
                interaction_in_wins=sum(int(g['joint']['regular']==s)-int(g['draft']['regular']==s)-int(g['fight']['regular']==s)+int(g['old']['regular']==s) for g in mats))
        score[s]=per
    mirrors=[get(REC/f'mirror-{i:02}.gz') for i in range(8)]
    def deck(sc):return tuple(tuple(sorted(sc['decks'][s])) for s in SIDES)
    training_decks={deck(v) for r in tr for v in r['openings'].values()}
    train_seeds={v['seed'] for r in tr for v in r['openings'].values()};blind_seeds={v['seed'] for r in all_test+mirrors for v in r['openings'].values()}
    assert train_seeds.isdisjoint(blind_seeds)
    for r in tr+all_test+mirrors:
        for sc in r['openings'].values():
            assert sc['rules']['ranked'] and sc['rules']['plant_slots']==sc['rules']['zombie_slots']==7 and len(sc['draft_history'])==30
    save(OUT/'results.json',dict(time=timestamp(),scores=score,train_matches=4*len(tr),blind_matches=sum(r['games_run'] for r in all_test),
        mirror_matches=len(mirrors)*2,mirror={name:dict(Counter(r['results'][name]['regular'] for r in mirrors)) for name in ['old','joint']},
        model_sha256={k:x['sha256'] for k,x in f['models'].items()},rejected=sum(len(r['rejected']) for r in tr+all_test+mirrors),
        train_unique_seeds=len(train_seeds),blind_unique_seeds=len(blind_seeds),blind_side_seed_cells_with_any_training_deck_pair=sum(any(deck(v) in training_decks for v in r['openings'].values()) for r in all_test)))

