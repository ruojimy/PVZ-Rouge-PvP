from pathlib import Path
from datetime import datetime
import json,sys,time
def enqueue(rnd):
    run=rnd.parent
    remaining=datetime.fromisoformat(json.loads((run/'plan.json').read_text('utf-8'))['deadline']).timestamp()-time.time()
    if remaining<2400:return
    for seed in (83261222,83261223):
        ident=f'13-r{rnd.name[-2:]}-paired-{seed}'
        p=run/'queue'/f'{ident}.json'
        if p.exists():continue
        args=[Path(__file__).with_name('replicate.py').resolve(),'--input',rnd/'input/payload',
              '--output',rnd/f'replicate-{seed}','--mode','batch','--device','cuda','--batch','1024',
              '--teacher-batch','2048','--q-cap','0','--seconds','2400','--jobs','P4_r4_unused_slots','P5_r4_functional_coverage']
        if rnd.name not in ('round01','round02'):args.append('P6_r4_targeted')
        tmp=p.with_suffix('.part')  # do not expose incomplete queue entries
        tmp.write_text(json.dumps(dict(id=ident,min_ram=5.8,argv=list(map(str,args)))),encoding='utf-8')
        tmp.replace(p)
if __name__=='__main__':
    for r in sys.argv[1:]:enqueue(Path(r).resolve())
