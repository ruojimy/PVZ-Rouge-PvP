"""Calibrate PvP80 native rollouts on archived real matches and meter the training run."""
import experiment as e
from experiment import HERE,OUT,SHIPPED,save,read,sha,get,timestamp
from guard import new_job,finish_tree,awake,checked
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from collections import defaultdict
import msvcrt
import os
import psutil
import sys
import time

DEST=OUT/'reinforce-economy'
WIDTHS=(4,8,12,16,20,24)
GIB=1024**3
ACTIVE=DEST/'active.json'
THERMAL_HOLD=DEST/'thermal-hold.json'

def phase(name,width):
    save(ACTIVE,dict(name=name,workers=width,time=timestamp()))
    print(timestamp(),name,'workers',width,flush=True)

def map_jobs(fn,jobs,width,progress=True):
    from cool_pool import LIMITS,collect
    if LIMITS.exists():return collect(fn,jobs,width,progress)
    # A lane runs just one native process at a time. Defer new launches during transient
    # memory pressure without interrupting a deterministic draft or a game in progress.
    def run(args):
        while psutil.virtual_memory().available<3*GIB:time.sleep(.35)
        return fn(*args)
    with ThreadPoolExecutor(width) as pool:
        futures={pool.submit(run,j):j for j in jobs}
        out=[]
        for i,f in enumerate(as_completed(futures),1):
            try:
                out.append(f.result())
            except Exception as err:
                print(timestamp(),'failed job',futures[f],repr(err),flush=True)
                for pending in futures:pending.cancel()
                raise
            if progress and (i%16==0 or i==len(futures)):
                print(timestamp(),i,'/',len(futures),flush=True)
    return out

def roster():
    source=OUT/'draft-branches/receipts'
    available=defaultdict(list)
    for p in sorted([*source.glob('train-*.gz'),*source.glob('validation-*.gz')]):
        row=get(p)
        for k in ['sample','alternative']:
            result=row['results'][k]
            if 100<=result['end']<=370:
                available[row['foe']].append((p.name,k,result['end']))
                break
    assert all(len(available[k])>=20 for k in ('r22','shipped'))
    # 40 distinct seeds, both opponents, descending duration to reduce tail imbalance.
    cases=sorted(available['r22'][:20]+available['shipped'][:20],key=lambda c:-c[2])
    return cases

def calibrate():
    e.prepare()
    source=OUT/'draft-branches/receipts'
    cases=roster()
    def play(name,arm,_):
        row=get(source/name);sc=row['openings'][arm];expected=row['results'][arm]
        with e.games.corpus(sc) as p:
            actual=e.game(p,sc,SHIPPED,expected['pure'],1200)
        assert actual==expected,(name,arm,expected,actual)
        return (name,actual['digest'])
    trials=[]
    for width in WIDTHS:
        dest=DEST/f'scale-{width:02}.json'
        if dest.exists():
            r=read(dest);assert r['cases']==[list(c) for c in cases] and r['width']==width
        else:
            phase('scale-'+str(width),width)
            start=time.perf_counter()
            checks=sorted(map_jobs(play,cases,width,False))
            elapsed=time.perf_counter()-start
            r=dict(width=width,cases=cases,elapsed=elapsed,games_per_minute=60*len(cases)/elapsed,checks=checks)
            save(dest,r);r=read(dest)
        assert len(r['checks'])==len(cases) and (not trials or r['checks']==trials[0]['checks'])
        trials.append(r)
        print(timestamp(),'measured',width,round(r['games_per_minute'],2),'games/min',flush=True)
    best=max(trials,key=lambda t:t['games_per_minute'])
    save(DEST/'speed.json',dict(time=timestamp(),cases=len(cases),workers=best['width'],
         rates={str(t['width']):t['games_per_minute'] for t in trials},
         speedup=best['games_per_minute']/trials[0]['games_per_minute'],matches=len(cases)*len(trials),
         scope='cold export and full native match from the same archived drafts; drafting timed separately in training'))

def supervise(script,tag):
    DEST.mkdir(parents=True,exist_ok=True)
    path=DEST/(tag+'-resources.json')
    agg=read(path) if path.exists() else {}
    with (OUT/'driver.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        if THERMAL_HOLD.exists():
            print(timestamp(),'training paused for cooling',flush=True)
            return
        checked(awake(0x80000001))
        try:
            with (DEST/(tag+'.log')).open('ab') as log:
                from cool_pool import LIMITS
                from cpu_budget import configure_job,query_limits,query_rate
                config=read(LIMITS) if LIMITS.exists() else {}
                setup=(lambda job:configure_job(job,config)) if config.get('job_cpu_percent') else None
                job,child=new_job([psutil.Process().exe(),'-X','utf8',str(HERE/script),'--worker'],log,configure=setup)
                try:
                    if setup:
                        save(DEST/(tag+'-cpu-cap.json'),dict(time=timestamp(),worker=child.pid,
                            hard_cap_percent=config['job_cpu_percent'],rate_readback=query_rate(job),
                            affinity_mask=query_limits(job).basic.affinity,readback_verified=True))
                    psutil.cpu_percent()
                    while child.poll() is None:
                        if THERMAL_HOLD.exists():
                            print(timestamp(),'stopping this training job for cooling',flush=True)
                            break
                        used,free=e.disk()
                        mem=psutil.virtual_memory().available
                        if mem<1.25*GIB:raise MemoryError(('available RAM',mem))
                        step=read(ACTIVE)['name'] if ACTIVE.exists() else 'setup'
                        cpu=psutil.cpu_percent()
                        item=agg.setdefault(step,dict(samples=0,cpu_sum=0,cpu_peak=0,min_ram_gib=1e5,peak_bytes=0,min_disk_gib=1e5))
                        item['samples']+=1;item['cpu_sum']+=cpu;item['cpu_peak']=max(item['cpu_peak'],cpu)
                        item['min_ram_gib']=min(item['min_ram_gib'],mem/GIB)
                        item['peak_bytes']=max(item['peak_bytes'],used);item['min_disk_gib']=min(item['min_disk_gib'],free/GIB)
                        if item['samples']%5==1:save(path,agg)
                        time.sleep(2.)
                    if child.returncode:raise RuntimeError((tag,child.returncode))
                finally:finish_tree(job,child);save(path,agg)
        finally:awake(0x80000000)

if __name__=='__main__':
    if '--worker' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':calibrate()
    else:supervise('pace.py','calibration')
