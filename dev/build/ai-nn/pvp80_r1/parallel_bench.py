"""Time two native matches versus four on identical PvP80 drafts, cold states and policies."""
import experiment as e
from experiment import OUT,REC,HERE,SHIPPED,SIDES,games,sha,save,read,get,game,env_for,scenes,disk,timestamp
from guard import new_job,finish_tree,awake,checked
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
import subprocess
import msvcrt
import shutil
import sys
import time
import psutil

DEST=OUT/'parallel-bench'
ACTIVE=DEST/'active.json'
SCORES=DEST/'throughput.json'

def trial(side,i):
    origin=get(REC/f'fixed-{side}-{i:02}.gz')
    builtin,style,foe=env_for(side,i)
    seed=180010000+SIDES.index(side)*100+i
    openers,_=scenes(seed,{'base':e.BASE},builtin,style)
    sc=openers['base'];assert sc==origin['opening']
    with games.corpus(sc) as p:
        actual=game(p,sc,SHIPPED,foe,1200)
    assert actual==origin['results']['shipped'],(side,i,actual,origin['results']['shipped'])
    return actual['digest']

def worker():
    e.prepare()
    rows=[]
    # Cross the order so a warm second run cannot by itself favor four lanes.
    for block,width in [(0,2),(0,4),(1,4),(1,2)]:
        keys=[(s,i) for i in range(block*4,block*4+4) for s in SIDES]
        active=dict(block=block,workers=width,started=timestamp())
        save(ACTIVE,active)
        start=time.perf_counter()
        with ThreadPoolExecutor(width) as pool:
            fs=[pool.submit(trial,*pair) for pair in keys]
            hashes=[f.result() for f in fs]
        seconds=time.perf_counter()-start
        row=dict(**active,keys=keys,digests=hashes,seconds=seconds,games_per_minute=len(keys)*60/seconds)
        rows.append(row);save(SCORES,rows)
        print(timestamp(),'throughput',block,width,round(seconds,2),flush=True)
    save(ACTIVE,dict(done=True))

def gpu():
    cmd=['nvidia-smi','--query-gpu=utilization.gpu,temperature.gpu,power.draw,memory.used','--format=csv,noheader,nounits']
    try:
        values=subprocess.check_output(cmd,timeout=3,creationflags=subprocess.CREATE_NO_WINDOW,text=True).splitlines()[0].split(',')
        return dict(zip(['gpu_pct','gpu_c','gpu_w','vram_mib'],map(float,values)))
    except (OSError,subprocess.SubprocessError,ValueError):return {}

def monitor():
    assert (OUT/'verification.json').exists()
    DEST.mkdir(exist_ok=True)
    samples=[];peak=0;floor=shutil.disk_usage(OUT).free
    with (OUT/'driver.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        checked(awake(0x80000001))
        try:
            with (DEST/'worker.log').open('ab') as log:
                job,proc=new_job([sys.executable,'-X','utf8',str(HERE/'parallel_bench.py'),'--worker'],log)
                try:
                    psutil.cpu_percent()
                    while proc.poll() is None:
                        used,free=disk();peak=max(peak,used);floor=min(floor,free)
                        mem=psutil.virtual_memory().available
                        if mem<3*2**30:raise RuntimeError('available physical memory below 3 GiB during concurrency trial')
                        if ACTIVE.exists():
                            tag=read(ACTIVE)
                            if 'workers' in tag:
                                samples.append(dict(**tag,time=timestamp(),available_bytes=mem,cpu_pct=psutil.cpu_percent(),**gpu()))
                        time.sleep(2)
                    if proc.returncode:raise RuntimeError(('benchmark worker',proc.returncode))
                finally:
                    finish_tree(job,proc)
                    save(DEST/'sensors.json',dict(samples=samples,peak_storage=peak,minimum_free_disk=floor))
        finally:awake(0x80000000)
    rows=read(SCORES);assert len(rows)==4
    ratios=[]
    for block in [0,1]:
        a,b=sorted([r for r in rows if r['block']==block],key=lambda r:r['workers'])
        assert a['keys']==b['keys'] and a['digests']==b['digests']
        ratios.append(a['seconds']/b['seconds'])
    summary={}
    for width in [2,4]:
        w=[s for s in samples if s['workers']==width]
        summary[str(width)]=dict(games_per_minute=16*60/sum(r['seconds'] for r in rows if r['workers']==width),
            cpu_mean_pct=mean(s['cpu_pct'] for s in w),minimum_free_ram_gib=min(s['available_bytes'] for s in w)/2**30)
        if readings:=[s for s in w if 'gpu_pct' in s]:
            summary[str(width)].update(gpu_mean_pct=mean(s['gpu_pct'] for s in readings),gpu_max_c=max(s['gpu_c'] for s in readings))
    gain=summary['4']['games_per_minute']/summary['2']['games_per_minute']
    selected=4 if min(ratios)>1 and gain>=1.15 and summary['4']['minimum_free_ram_gib']>=4 else 2
    save(DEST/'result.json',dict(version=e.VERSION,matched_roster=16,games=32,ratios=ratios,summary=summary,
        speedup=gain,workers=selected,peak_storage=peak,minimum_free_disk=floor,ended=timestamp()))

if __name__=='__main__':
    if '--worker' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':worker()
    else:monitor()
