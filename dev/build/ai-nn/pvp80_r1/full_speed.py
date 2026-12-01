"""Verify the accelerated native picker and choose the width for complete draft-to-result work."""
from pace import DEST,phase,map_jobs,supervise
from build_fast_room import EXE
import experiment as e
from experiment import read,save,get,sha,timestamp
import sys
import time

def validate():
    e.prepare()
    assert sha(EXE)==read(DEST/'room/build.json')['exe']
    r0=read(DEST/'speed.json');best=r0['workers']
    old=e.OUT/'draft-branches/receipts'
    rows=[get(old/f'train-{i:02}.gz') for i in range(24)]
    jobs=[(r,) for r in rows]
    def repeat(r):
        start=time.perf_counter()
        sc,err=e.draft_api.draft(r['seed'],*e.BASE,['plant'] if r['foe']=='r22' else [],'top8',fast_room=binary)
        assert not err
        original=r['openings']['sample']
        if sc!=original:
            for k in sc:
                if sc[k]!=original[k]:
                    raise ValueError(('opening differs',r['seed'],k,[(a,b) for a,b in zip(sc[k],original[k]) if a!=b][:2] if isinstance(sc[k],list) else 'diff'))
        picked=time.perf_counter()
        with e.games.corpus(sc) as p:out=e.game(p,sc,e.SHIPPED,r['results']['sample']['pure'],1200)
        assert out==r['results']['sample']
        return dict(seed=r['seed'],digest=out['digest'],draft_seconds=picked-start,simulation_seconds=time.perf_counter()-picked)
    runs=[]
    # Same complete games and public draft trajectories at every width. Keep a
    # genuine four-lane legacy control and measure the algorithm change separately.
    for fast,width in [(False,4),(True,4)]+[(True,n) for n in sorted({best,20,24} - {4})]:
        binary=EXE if fast else None
        name=('fast' if fast else 'legacy')+f'-full-{width}'
        target=DEST/(name+'.json')
        if not target.exists():
            phase(name,width);started=time.perf_counter()
            checks=map_jobs(repeat,jobs,width)
            seconds=time.perf_counter()-started
            save(target,dict(fast=fast,width=width,seconds=seconds,rate=len(jobs)*60/seconds,rows=checks))
        result=read(target);assert result['width']==width and len(result['rows'])==len(jobs)
        runs.append(result)
        print(timestamp(),name,round(result['rate'],2),'complete games/min',flush=True)
    winner=max((r for r in runs if r['fast']),key=lambda r:r['rate'])
    save(DEST/'full-speed.json',dict(time=timestamp(),workers=winner['width'],matched_seeds=len(rows),
        native_actions_per_run=len(rows)*30,complete_matches=len(rows)*len(runs),rate=winner['rate'],
        end_to_end_speedup=winner['rate']/runs[0]['rate'],runs=[{k:v for k,v in r.items() if k!='rows'} for r in runs]))
if __name__=='__main__':
    if '--worker' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':validate()
    else:supervise('full_speed.py','full-speed-driver')
