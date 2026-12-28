from campaign_coordinator import *
import sys
run=Path(sys.argv[1])
plan=read(run/'plan.json')
assert plan['deadline']=='2026-12-25T15:00:00+08:00'
entries,total=choose_shards(plan)
for n in (1,2):
    batch=[(p,k) for p,k in entries if n==2 or p.parent.name=='r4-collect']
    if not (run/f'round{n:02d}/round-plan.json').exists():
        prepare_round(run,n,batch,total)
    print(n,len(batch),sum(k for p,k in batch),total)
