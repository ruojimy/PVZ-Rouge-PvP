"""Paired single-choice interventions during native PvP80 zombie drafts."""
import experiment as e
from experiment import HERE,OUT,SIDES,SHIPPED,read,save,sha,get,write_receipt,games,game,timestamp
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import sys
import numpy as np

DEST=OUT/'draft-branches'
REC=DEST/'receipts'
STEPS=(2,3,8,6,7,12,18,24,2,3,10,6,7,14,19,26)
SPLITS={'train':(181310000,48),'validation':(181410000,16),'blind':(181510000,32)}

def setup():
    e.prepare()
    assert read(OUT/'parallel-bench/result.json')['workers']==4
    REC.mkdir(parents=True,exist_ok=True)
    plan=dict(version=e.VERSION,parent=sha(SHIPPED),workers=4,splits=SPLITS,
        room='native ranked, daytime Home, clear, 7 cards on both seats, 30 public actions',
        intervention='sampled top8 vs native top1 at one zombie action. When sampled top1, compare against a prespecified rank in 2..8. Same prefix and subsequent random numbers.',
        steps_zero_based=STEPS,opponents='equal complete native r22 and shipped PvP80, including draft and combat',
        utility='regular victory 1 plus up to .15 for earlier resolution; loss -1; draw -.4; at 600s unfinished -.65 (eventual win -.35, eventual loss -.85)',
        fit='128 paired bootstrap logistic residual fits of the frozen zombie output layer, paired seed is resampling unit. Fixed shrinkage. Ordinary sampled top8 and greedy native blind evaluation.',
        validation='16 held-out branching seeds; compare predicted preference with realized paired terminal advantage. Do not tune on blind games.',
        blind='32 new seeds: each opponent faces 12 top8 + 4 greedy, compare against shipped. Combat frozen for both teams.',
        cap_gib=2,free_floor_gib=40)
    p=DEST/'plan.json'
    if p.exists():assert read(p)==__import__('json').loads(__import__('json').dumps(plan))
    else:save(p,plan)

def checkpoint(label,fn):
    p=REC/(label+'.gz')
    if p.exists():
        r=get(p);assert r['label']==label
        return r
    e.disk();r=fn();r['label']=label;write_receipt(p,r)
    return r

def pool(fn,jobs,tag):
    with ThreadPoolExecutor(4) as executor:
        futures=[executor.submit(fn,*args) for args in jobs];rows=[]
        for i,f in enumerate(as_completed(futures),1):
            rows.append(f.result())
            if i%8==0 or i==len(futures):print(timestamp(),tag,i,'/',len(futures),flush=True)
    return sorted(rows,key=lambda r:r['label'])

def utility(g):
    if g['regular']=='zombie':return 1+.15*(1-min(600,g['end'])/600)
    if g['regular']=='plant':return -1.
    if g['regular']=='D':return -.4
    assert g['regular']=='T'
    return {'zombie':-.35,'plant':-.85,'T':-.65,'D':-.65}[g['extended']]

def branch_pair(split,i):
    seed0=SPLITS[split][0]+i
    step=STEPS[i%len(STEPS)]
    builtin=['plant'] if (i//2+i%2)%2==0 else []
    pure='plant' if builtin else ''
    def run():
        rejected=[]
        for offset in range(12):
            seed=seed0+offset*1000000
            scenes={};choices=[]
            for arm in ['sample','alternative']:
                def choose(n,act,st,top,rank):
                    if n!=step:return rank
                    assert act['side']=='zombie'
                    if len(top)<2:return rank
                    alt=1 if rank!=1 else 2+(i//2+3*(i//16))%(len(top)-1)
                    chosen=rank if arm=='sample' else alt
                    choices.append(dict(candidates=top,native=top[0],sample_rank=rank,alternative_rank=alt,chosen=top[chosen-1]))
                    return chosen
                sc,err=e.draft_api.draft(seed,*e.BASE,builtin,'top8',branch=choose)
                if err or len(choices)!=len(scenes)+1:
                    rejected.append(dict(seed=seed,arm=arm,reason=err or 'fewer than two legal choices'));break
                scenes[arm]=sc
            if len(scenes)==2:break
        else:raise RuntimeError(('no admitted pair',split,i,rejected))
        a,b=scenes.values();x,y=choices
        assert a['terrain_hash']==b['terrain_hash'] and a['draft_history'][:step]==b['draft_history'][:step]
        assert x['candidates']==y['candidates'] and x['sample_rank']==y['sample_rank'] and x['chosen']!=y['chosen']
        assert a['draft_history'][step]['card']==x['chosen'] and b['draft_history'][step]['card']==y['chosen']
        results={}
        for k,sc in scenes.items():
            with games.corpus(sc) as p:results[k]=game(p,sc,SHIPPED,pure,1200)
        target=utility(results['sample'])-utility(results['alternative'])
        return dict(seed=seed,foe='r22' if builtin else 'shipped',step=step,choices=choices,openings=scenes,
                    rejected=rejected,results=results,utility_difference=target)
    return checkpoint(f'{split}-{i:02}',run)

def main():
    setup()
    train=pool(branch_pair,[('train',i) for i in range(SPLITS['train'][1])],'training pairs')
    validation=pool(branch_pair,[('validation',i) for i in range(SPLITS['validation'][1])],'validation pairs')
    from branch_fit import fit,blind,report
    fit(train,validation)
    evaluation=pool(blind,[(i,) for i in range(SPLITS['blind'][1])],'blind')
    report(train,validation,evaluation)

if __name__=='__main__':
    if '--launch' in sys.argv:
        from launch import main as guarded
        guarded('branches.py','branch-')
    elif sys.stdin.buffer.read(1)==b'G':
        import branches
        branches.main()
