from common import *
from collections import Counter
from contextlib import contextmanager
from tempfile import TemporaryDirectory,mkdtemp
import hashlib
import subprocess
import prepare
from build_native import sha
from learn import utility,choose
from run_games import result_at,SPAWN_VETO

TOOLS=PIN/'b/Release'
ATLAS=TRANSFER/'atlas.bin'
HEADS=None
ATLAS_HASH=None
native_popen=subprocess.Popen
native_run=subprocess.run
def initialize():
    global HEADS,ATLAS_HASH
    prepare.VERSION=VERSION;prepare.BUILD=PIN/'b'
    HEADS=prepare.load_heads(RELEASE/'extract/data/pvp/ai/ranked-fast-heads.json')
    ATLAS_HASH=sha(ATLAS)
    build=read(OUT/'build.json')
    assert sha(BUILD/'Release/event_match.exe')==build['native_sha256']
    assert sha(RELEASE/'extract/data/pvp/ai/ranked-fast-heads.json')==build['draft_sha256']
    WORK.mkdir(exist_ok=True)

def core(opening):
    p,z=(opening['decks'][s] for s in ('plant','zombie'))
    pc=next((tag for tag,card in [('tentacle','secret:触手'),('cabbage','secret:卷心菜'),('free-soil','secret:无土栽培')] if card in p),'mixed')
    zc='sled-lantern' if {'zombie:路灯花僵尸','zombie:雪橇车小队'}<=set(z) else 'sled' if 'zombie:雪橇车小队' in z else 'lantern' if 'zombie:路灯花僵尸' in z else 'other'
    return pc+'/'+zc

def pick(seed,training,counts,excluded,extra=False):
    offers=[]
    for offset in range(24):
        probs=(.60,.23,.12,.05) if not training or offset%3==0 else (.29,.20,.15,.12,.09,.07,.05,.03)
        sc=prepare.draft(seed+offset,RELEASE,HEADS,probabilities=probs,anchor_native=True)
        if sc and not any(key in excluded for key in signatures(sc)):
            offers.append(sc)
            if len(offers)>=(5 if extra and training else 3 if training else 1):break
    if not offers:return None
    return min(offers,key=lambda sc:counts[core(sc)])

def signatures(sc):
    return tuple(s+'|'+'|'.join(sorted(sc['decks'][s])) for s in ('plant','zombie'))

@contextmanager
def scratch_dir(prefix):
    if os.environ.get('PVP80_DELETE_SCRATCH','0')=='1':
        with TemporaryDirectory(prefix=prefix,dir=WORK) as tmp:yield Path(tmp)
    else:
        yield Path(mkdtemp(prefix=prefix,dir=WORK))

@contextmanager
def corpus(sc):
    with scratch_dir('seed-') as tmp:
        p=Path(tmp);save(p/'opening.json',sc)
        proc=native_run([TOOLS/'native_cold_export.exe',p/'opening.json',p/'cold.json','--draw-only',p/'draw.json'],
                            cwd=RELEASE,capture_output=True,check=True,timeout=120)
        assert json.loads(proc.stdout.splitlines()[-1])['atlas_sha256']==ATLAS_HASH
        cold=read(p/'cold.json');rules=sc['rules']
        assert rules['build']==VERSION and rules['ranked'] and rules['plant_slots']==rules['zombie_slots']==7 and not rules['extra_slot']
        assert cold['battle']['mode']=='duel' and cold['battle']['rules']==rules and cold['battle']['bans']==sc['bans']
        assert all(cold['players'][s]['deck']==sc['decks'][s] for s in ('plant','zombie'))
        save(p/'index.json',{'entries':[{**sc,'id':'000','cold':'cold.json','draw':'draw.json'}],'atlas':Path(os.path.relpath(ATLAS,p)).as_posix()})
        yield p

def match(p,sc,side,path=(),model=None,probe=False,training_later=False):
    config={'side':side,'mode':'night','path':path,'start':10 if probe else (10,15,30,55)[sc['seed']%4]}
    if training_later and sc['seed']%3!=0:
        config['start']=(40,90,150,210)[sc['seed']%4]
    if model:config['model']=str(model)
    if probe:config['probe_tick']=492
    cf=p/'path.json';log=p/'game.jsonl';save(cf,config)
    proc=subprocess.run([BUILD/'Release/event_match.exe','--corpus',p,'--id','000','--out',log,'--no-records','--digest-every','0',
                         '--limit-seconds','1200','--control-hz','15'],cwd=RELEASE,env={**os.environ,'PVZ_BRANCH_CONFIG':str(cf)},
                        capture_output=True,timeout=600)
    if proc.returncode:raise RuntimeError(proc.stderr.decode('utf8','replace')[-600:])
    header,footer=[json.loads(line) for line in log.read_text(encoding='utf8').splitlines()]
    if os.environ.get('PVP80_DELETE_SCRATCH','0')=='1':log.unlink()
    assert not footer['ai_error'] and header['seed']==sc['seed'] and header['decks']==sc['decks'] and header['rules']==sc['rules']
    st=footer['study'][side];events=st['events']
    assert len(events)<=(2 if side=='plant' else 1)
    if model:
        weights=read(model)
        assert all(choose(weights,e)==e['choice'] for e in events)
    else:assert len(events)>=len(path) and all(events[i]['choice']==k for i,k in enumerate(path))
    for a in st['activity']:
        if a['error']:
            assert a['error'] in SPAWN_VETO;continue
        tick=round(30*a['t']);c=a['command']
        assert any(it['card']==c['card'] and it['side']==side and abs(it['tick']-tick)<=1 for it in footer['deployments'])
    return {'regular':result_at(footer['regular']),'extended':result_at(footer),'digest':footer['log_sha256'],'events':events}

def compact(g):
    return {k:v for k,v in g.items() if k!='events'}|{'actions':[(e['tick'],e['choice'],e['status']) for e in g['events']]}

def sample(p,sc,side,later=False):
    base=match(p,sc,side,training_later=later);rows=[];games=1
    def branch(parent,path,depth):
        nonlocal games
        if len(parent['events'])<=depth:return
        event=parent['events'][depth];arms={0:parent}
        for k in (1,2,3):
            if not event['actions'][k]['legal']:continue
            g=match(p,sc,side,(*path,k),training_later=later);games+=1
            for j in range(depth+1):
                assert g['events'][j]['prefix']==parent['events'][j]['prefix']
                assert g['events'][j]['features']==parent['events'][j]['features']
            arms[k]=g
        rows.append({'label':str(sc['seed']),'event':event,'path':path,'target':[utility(arms[k],side)-utility(parent,side) if k in arms else None for k in (1,2,3)],
                     'outcomes':{k:compact(g) for k,g in arms.items()}})
        if depth==0 and side=='plant':
            for k,g in arms.items():branch(g,(k,),1)
    branch(base,(),0)
    return {'base':compact(base),'rows':rows,'games':games}
