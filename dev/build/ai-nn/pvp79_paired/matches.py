from setup_study import *
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import games
from learn import choose
from run_games import SPAWN_VETO,result_at
from common import timestamp

def config(side,sc,model=None,window=None):
    cf=dict(side=side,mode='night',path=[],start=(10,15,30,55)[sc['seed']%4])
    if model:cf['model']=str(MODELS/(model+'.json'))
    if window is not None:
        cf.update(start=10 if window==0 else 64,require_immediate=True)
        if window==0:cf['probe_tick']=492
    return cf

def play(p,sc,cf,foe='r22',reference=False):
    f=p/'log.jsonl';inp=p/'options.json'
    save(inp,cf)
    cmd=[NIGHT/'build/Release/event_match.exe' if reference else BINARY,'--corpus',p,'--id','000','--out',f,
         '--no-records','--digest-every','0','--limit-seconds','1200','--control-hz','15']
    if foe=='macro':cmd+=['--planner','nn','--nn-seat','zombie','--model',MODELS/'macro.json']
    proc=subprocess.run(cmd,cwd=RELEASE,env={**os.environ,'PVZ_BRANCH_CONFIG':str(inp)},capture_output=True,timeout=600)
    if proc.returncode:raise RuntimeError((sc['seed'],cf,proc.stderr.decode('utf8','replace')[-400:]))
    h,d=[json.loads(s) for s in f.read_bytes().splitlines()];f.unlink()
    assert not d['ai_error'] and (d['finished'] or d['timeout'])
    assert (h['seed'],h['rules'],h['decks'])==(sc['seed'],sc['rules'],sc['decks'])
    if foe=='macro':assert h['model_sha256']==sha(MODELS/'macro.json')
    for side,st in d['study'].items():
        cfg=cf if cf['side']==side else cf.get('opponent',{})
        ev=st['events'];assert len(ev)<=(2 if side=='plant' else 1)
        if cfg.get('model'):
            m=read(Path(cfg['model']));assert all(choose(m,e)==e['choice'] for e in ev)
        elif cfg.get('path'):
            assert [e['choice'] for e in ev]==cfg['path']
        for a in st['activity']:
            if a['error']:
                assert a['error'] in SPAWN_VETO
            else:
                tick=round(a['t']*30)
                assert any(i['card']==a['command']['card'] and i['side']==side and abs(i['tick']-tick)<=1 for i in d['deployments'])
    return dict(regular=result_at(d['regular']),extended=result_at(d),digest=d['log_sha256'],
                deploy={s:sum(i['side']==s for i in d['deployments']) for s in ['plant','zombie']},
                study={s:k['events'] for s,k in d['study'].items()})

def brief(g):
    return {k:v for k,v in g.items() if k!='study'}|{'actions':{s:[[e['tick'],e['choice'],e['status']] for e in es] for s,es in g['study'].items()}}

def matchups(p,sc):
    table={}
    for foe in ['r22','macro','zombie-final']:
        row={}
        for me in ['r22','plant-early','plant-final']:
            cf=config('plant',sc,None if me=='r22' else me)
            if foe=='zombie-final':cf['opponent']=config('zombie',sc,foe)
            g=play(p,sc,cf,foe)
            if sc['seed']==first_seed and foe=='r22':
                assert brief(play(p,sc,cf,reference=True))==brief(g)
            row[me]=brief(g)
        table[foe]=row
    return table

def pairs(p,sc):
    rows=[];base=None
    for window in [0,1]:
        cf=config('zombie',sc,window=window)
        g=play(p,sc,cf)
        if base:assert (g['digest'],g['regular'],g['extended'])==(base['digest'],base['regular'],base['extended'])
        base=g
        if not g['study']['zombie']:continue
        e=g['study']['zombie'][0]
        assert e['actions'][1]['legal'] and e['choice']==0
        forced=play(p,sc,cf|{'path':[1]})
        j=forced['study']['zombie'][0]
        assert all(e[k]==j[k] for k in ['tick','prefix','actions','features'])
        if j['status']=='rejected':continue
        assert j['status']=='deployed'
        rows.append(dict(seed=sc['seed'],card=e['actions'][1]['card'],tick=e['tick'],prefix=e['prefix'],
            features=e['features'],source=e['actions'][1]['source'],window=window,
            before=g['regular'],after=forced['regular'],extended_before=g['extended'],extended_after=forced['extended'],
            base_digest=g['digest'],deploy_digest=forced['digest']))
    return rows

def natural(p,sc):
    row={k:brief(play(p,sc,config('zombie',sc,m))) for k,m in [('r22',None),('old','zombie-final'),('new','paired')]}
    matchup=gzread(OUT/'receipts'/('match-'+str(sc['seed'])+'.gz'))['result']
    assert row['r22']['digest']==matchup['r22']['r22']['digest']
    assert row['old']['digest']==matchup['zombie-final']['r22']['digest']
    return row

def main(stage):
    global first_seed
    games.initialize();games.WORK=WORK
    groups=gzread(OUT/'cohorts.json.gz')
    assert sha(OUT/'cohorts.json.gz')==read(OUT/'plan.json')['freeze']
    assert sha(BINARY)==read(OUT/'build.json')['runner']
    if stage in ['natural','pair-blind']:assert sha(MODELS/'paired.json')==read(OUT/'fit.json')['sha256']
    items=groups['match' if stage=='natural' else stage]
    first_seed=groups['match'][0]['seed']
    fn={'match':matchups,'augment':pairs,'pair-blind':pairs,'natural':natural}[stage]
    def job(sc):
        output=OUT/'receipts'/(stage+'-'+str(sc['seed'])+'.gz')
        if output.exists():return
        guard_disk()
        with games.corpus(sc) as p:
            result=fn(p,sc)
        gzsave(output,dict(seed=sc['seed'],signatures=games.signatures(sc),stage=stage,result=result))
    with ThreadPoolExecutor(8) as pool:
        tasks=[pool.submit(job,sc) for sc in items]
        for i,f in enumerate(as_completed(tasks),1):
            f.result()
            if i%8==0 or i==len(tasks):
                used,free=guard_disk()
                print(timestamp(),stage,i,'/',len(tasks),'bytes',used,free,flush=True)
if __name__=='__main__':main(sys.argv[1])

