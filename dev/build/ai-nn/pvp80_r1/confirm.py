"""Independently retest the strongest challenger on each seat at the measured concurrency."""
import experiment as e
import fit
from experiment import OUT,MODELS,REC,SIDES,SHIPPED,weights,games,save,read,sha,checkpoint,scenes,env_for,game,get
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import sys

DESIGN=dict(seeds_start=180120000,per_seat=16,opponents=['pure r22','shipped PvP80'],styles=['greedy','top8'],
            selection='Select highest regular wins on the first blind panel among draft-only, combat-only and joint. Break ties by fewer losses and then draft-only, combat-only, joint in that order. Freeze before new games.',
            limits=[600,1200],workers_source='parallel-bench/result.json')

def slot(side,i,arm,f):
    def run(directory):
        has_draft=arm in ('draft','joint')
        has_fight=arm in ('combat','joint')
        if has_draft:
            tested=weights.write_draft(directory,'selected',{side:f['state'][side]['draft'],e.opposite(side):weights.ZERO})
        else:tested=e.BASE
        profile=SHIPPED
        if has_fight:
            keys=['plant'] if side=='plant' else ['spawn','flags']
            parts={k:Path(f['parts'][k]['path']) for k in keys}
            profile=fit.policy(directory/'tested.json','confirmation-'+side,parts)
        builtin,style,foe=env_for(side,i)
        seed=DESIGN['seeds_start']+SIDES.index(side)*100+i
        bundles={'base':e.BASE}
        if has_draft:bundles['test']=tested
        opens,rej=scenes(seed,bundles,builtin,style)
        with games.corpus(opens['base']) as p:
            base=game(p,opens['base'],SHIPPED,foe,1200)
            if not has_draft:new=game(p,opens['base'],profile,foe,1200)
        if has_draft:
            with games.corpus(opens['test']) as p:new=game(p,opens['test'],profile,foe,1200)
        return dict(side=side,foe=foe,arm=arm,style=style,openings=opens,rejected=rej,results={'shipped':base,'selected':new})
    return checkpoint(f'confirm-{side}-{i:02}',run)

def confirm():
    from experiment import timestamp
    e.prepare()
    config=read(OUT/'parallel-bench/result.json')
    width=config['workers'];assert width in [2,4]
    f=read(OUT/'freeze.json');initial=read(OUT/'results.json');arms={}
    for s in SIDES:
        g=initial['scores']['blind'][s]['all']
        arms[s]=max(['draft','combat','joint'],key=lambda k:(g[k]['regular'].get(s,0),-g[k]['regular'].get(e.opposite(s),0)))
    frozen=dict(design=DESIGN,selected=arms,first_blind_sha=sha(OUT/'results.json'),policy=sha(MODELS/'seat-policy-v1.json'),workers=width)
    path=OUT/'confirm-plan.json'
    if path.exists():assert read(path)==frozen
    else:save(path,frozen)
    rows=[]
    with ThreadPoolExecutor(width) as pool:
        fs=[pool.submit(slot,s,i,arms[s],f) for i in range(DESIGN['per_seat']) for s in SIDES]
        for i,future in enumerate(as_completed(fs),1):
            rows.append(future.result())
            if i%4==0:print(timestamp(),'confirmation',i,'/',len(fs),'workers',width,flush=True)
    known=set()
    for p in REC.glob('*.gz'):
        if p.name.startswith('confirm-'):continue
        r=get(p)
        known.update(sc['seed'] for sc in (r['openings'].values() if 'openings' in r else [r['opening']]))
    seeds={sc['seed'] for r in rows for sc in r['openings'].values()}
    assert not (known&seeds) and len(seeds)==len(rows)
    scores={}
    for s in SIDES:
        g=[r for r in rows if r['side']==s]
        panels={'all':g,'vs_r22':[r for r in g if r['foe']],'vs_shipped':[r for r in g if not r['foe']],
                **{style:[r for r in g if r['style']==style] for style in ['greedy','top8']}}
        scores[s]={label:{arm:fit.metrics(rs,s,arm,'shipped') for arm in ['shipped','selected']} for label,rs in panels.items()}
    save(OUT/'confirmation.json',dict(version=e.VERSION,selected=arms,scores=scores,independent_seeds=len(seeds),
          matches=2*len(rows),parallel_workers=width,plan_sha=sha(path),rejected=sum(len(r['rejected']) for r in rows),time=timestamp()))

if __name__=='__main__':
    if '--launch' in sys.argv:
        from launch import main
        main('confirm.py','confirm-')
    elif sys.stdin.buffer.read(1)==b'G':confirm()
