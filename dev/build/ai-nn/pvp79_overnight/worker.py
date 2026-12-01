"""Run resumable train/validation waves. The parent owns the time and disk limits."""
from common import *
import gzip
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from itertools import count
import games
import review
from learn import network

SIDES=('plant','zombie')
TRAIN=OUT/'train'
EVIDENCE=OUT/'evaluation'
OPTIONS=review.DEFAULT
def put_gz(p,obj):
    tmp=p.with_suffix('.part')
    tmp.write_bytes(gzip.compress(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode(),compresslevel=3))
    os.replace(tmp,p)
def get_gz(p):return json.loads(gzip.decompress(p.read_bytes()))
def status(**fields):save(OUT/'progress.json',dict(time=timestamp(),**fields))
def signatures(sc):return games.signatures(sc)

def planned(wave,split,count_wanted,counts,excluded):
    folder=OUT/'drafts';folder.mkdir(exist_ok=True)
    path=folder/f'{wave:04d}-{split}.json.gz'
    if path.exists():return get_gz(path)
    local=set(excluded);tally=counts.copy();result=[]
    offsets={'train':0,'validation':40000,'blind-a':90000,'blind-b':130000}
    start=81200000+wave*200000+offsets[split]
    for k in range(count_wanted*12):
        sc=games.pick(start+k*32,split=='train',tally,local,OPTIONS['extra_drafts'])
        if not sc:continue
        result.append(sc);local.update(signatures(sc));tally[games.core(sc)]+=1
        if len(result)==count_wanted:break
    if len(result)!=count_wanted:raise RuntimeError('insufficient distinct legal drafts')
    put_gz(path,result);return result

def collect(wave,group,scenarios,operation,outdir):
    outdir.mkdir(exist_ok=True)
    failures=OUT/'failures';failures.mkdir(exist_ok=True)
    def one(sc):
        file=outdir/f"{wave:04d}-{group}-{sc['seed']}.json.gz"
        failed=failures/(file.stem+'.json')
        if failed.exists():return None
        if not file.exists():
            errors=[]
            for attempt in range(2):
                try:
                    with games.corpus(sc) as p:record=operation(p,sc)
                    break
                except Exception as exc:
                    errors.append(type(exc).__name__+' '+str(exc)[:1200])
            else:
                save(failed,{'wave':wave,'split':group,'seed':sc['seed'],'errors':errors,'time':timestamp()})
                return None
            put_gz(file,{'seed':sc['seed'],'core':games.core(sc),'signature':signatures(sc),'sides':record})
        return get_gz(file)
    result=[]
    with ThreadPoolExecutor(min(OPTIONS['workers'],len(scenarios))) as pool:
        for done,fut in enumerate(as_completed([pool.submit(one,sc) for sc in scenarios]),1):
            record=fut.result()
            if record is not None:result.append(record)
            status(wave=wave,stage=group,complete=done,valid=len(result),total=len(scenarios))
    return result

def train_game(p,sc):
    result={s:games.sample(p,sc,s,OPTIONS['later_'+s]) for s in SIDES}
    assert result['plant']['base']['digest']==result['zombie']['base']['digest']
    return result

def compared(p,sc,paths):
    out={}
    for s in SIDES:
        base=games.match(p,sc,s)
        results={'base':games.compact(base)}
        for key,models in paths.items():
            results[key]=games.compact(games.match(p,sc,s,model=models[s])) if models[s] else results['base']
        out[s]=results
    assert out['plant']['base']['digest']==out['zombie']['base']['digest']
    return out

def score(records,side,policy):
    wins=added=lost=timeout=acted=0
    for r in records:
        d=r['sides'][side];base=d['base'];g=d[policy];win=g['regular']==side
        wins+=win;added+=win and base['regular']!=side;lost+=not win and base['regular']==side
        timeout+=g['regular']=='T';acted+=any(x[1] for x in g['actions'])
    return dict(n=len(records),wins=wins,gained=added,lost=lost,timeouts=timeout,acted=acted)

def model_paths(models,key):
    out={}
    for s,m in models.items():
        path=WORK/(key+'-'+s+'.json')
        if m:save(path,m)
        out[s]=path if m else None
    return out

def fit(records):
    trained={};stats={}
    for s in SIDES:
        rows=[r for g in records for r in g['sides'][s]['rows']]
        n=sum(t not in (None,0) for r in rows for t in r['target'])
        stats[s]=dict(openings=len(records),rows=len(rows),nonzero=n,second=sum(bool(r['path']) for r in rows))
        if not rows:trained[s]=None;continue
        model=network(rows);model.update(side=s,margin=OPTIONS['margins'][s],feature_version='public-decks-threat-v1')
        trained[s]=model
    return trained,stats

def run():
    global OPTIONS
    games.initialize()
    for d in (TRAIN,EVIDENCE):d.mkdir(exist_ok=True)
    stfile=OUT/'state.json'
    state=read(stfile) if stfile.exists() else {'wave':0,'champions':dict.fromkeys(SIDES),'history':[]}
    for wave in count(state['wave']+1):
        if time.time()>=END:return
        wave_dir=OUT/'wave-options';wave_dir.mkdir(exist_ok=True)
        policy_file=wave_dir/f'{wave:04d}.json'
        if not policy_file.exists():save(policy_file,review.control())
        OPTIONS=read(policy_file)
        excluded=set();counts=Counter()
        for file in sorted((OUT/'drafts').glob('*.json.gz')):
            if int(file.name.split('-')[0])>=wave:continue
            for sc in get_gz(file):
                excluded.update(signatures(sc))
                if '-train.' in file.name:counts[games.core(sc)]+=1
        # The two public snow-sled examples are diagnostics only.
        for label in ('blind-b-002','blind-b-007'):excluded.update(signatures(games.read(games.TRANSFER/'openings'/label/'opening.json')))
        status(wave=wave,stage='draft-train')
        scenarios=planned(wave,'train',6 if wave==1 else 12,counts,excluded)
        collect(wave,'train',scenarios,train_game,TRAIN);excluded.update(k for sc in scenarios for k in signatures(sc))
        data=[get_gz(p) for p in sorted(TRAIN.glob('*.json.gz'))]
        status(wave=wave,stage='fit',openings=len(data))
        models,stats=fit(data);save(OUT/'latest.json',{'wave':wave,'time':timestamp(),'stats':stats,'models':models})
        candidates=model_paths(models,'candidate');champions=model_paths(state['champions'],'prior')
        def evaluate(split,n,paths):
            opens=planned(wave,split,n,counts,excluded);excluded.update(k for sc in opens for k in signatures(sc))
            return collect(wave,split,opens,lambda p,sc:compared(p,sc,paths),EVIDENCE)
        paths={'candidate':candidates,'incumbent':champions}
        checks=evaluate('validation',8,paths)
        history={'wave':wave,'options':OPTIONS,'train':stats,'validation':{},'promoted':{},'blind':{}}
        proposed=dict(state['champions'])
        for s in SIDES:
            scores={k:score(checks,s,k) for k in ('base','candidate','incumbent')}
            c,i,b=[scores[k] for k in ('candidate','incumbent','base')]
            promote=len(checks)==8 and models[s] is not None and c['wins']>max(i['wins'],b['wins']) and c['lost']<=i['lost']
            if promote:proposed[s]=models[s]
            history['validation'][s]=scores;history['promoted'][s]=promote
        # Blind batches are inspected only after the selection above, never used for training or promotion.
        if wave==1 or wave%3==0:
            final=model_paths(proposed,'selected')
            for split in ('blind-a','blind-b'):
                records=evaluate(split,8,{'candidate':candidates,'selected':final})
                history['blind'][split]={s:{k:score(records,s,k) for k in ('base','candidate','selected')} for s in SIDES}
            pairs={}
            for label in ('blind-b-002','blind-b-007'):
                sc=read(TRANSFER/'openings'/label/'opening.json')
                with games.corpus(sc) as p:
                    pairs[label]={k:games.compact(games.match(p,sc,'zombie',model=m,probe=True)) for k,m in
                                  [('baseline',None),('candidate',candidates['zombie']),('selected',final['zombie'])]}
            history['snow_pair']=pairs
        state={'wave':wave,'time':timestamp(),'champions':proposed,'history':(state['history']+[history])[-100:]}
        save(stfile,state);save(OUT/'scorecard.json',history)
if __name__=='__main__':
    if '--guarded' in sys.argv and sys.stdin.buffer.read(1)!=b'G':sys.exit(2)
    run()
