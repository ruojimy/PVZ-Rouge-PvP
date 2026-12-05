"""Counterfactual PvP80 policy improvement for zombie opening bans and the remaining draft."""
from pace import DEST,map_jobs,phase,supervise
from build_fast_room import EXE
from branches import utility
import experiment as e
from experiment import OUT,SHIPPED,save,read,get,write_receipt,sha,timestamp,games
from collections import Counter
from pathlib import Path
import json
import os
import random
import subprocess
import sys
import time

REC=DEST/'receipts'
MODELS=DEST/'models'
SPLITS={'train':(184210000,192),'validate':(184410000,32),'blind':(184610000,64)}
REPLAY=Path(os.environ.get('PVP80_REPLAY_DIR',OUT/'draft-branches'))
CLASS_KEYS=[]
ATTACK={'shoot','laser','mortar','chili','squash','ash','doom','cannon','chomp','mine','spike','flying56','reed61'}

def setup():
    e.prepare()
    for p in [REC,MODELS]:p.mkdir(exist_ok=True)
    assert sha(EXE)==read(DEST/'room/build.json')['exe']
    old=read(REPLAY/'freeze.json')
    assert sha(REPLAY/'models/seat-policy-v1.json')==old['policy'] and old['parent']==sha(SHIPPED)
    raw=subprocess.check_output([EXE],input=b'{"op":"catalog"}\n',cwd=e.RELEASE)
    cards=json.loads(raw.splitlines()[-1])['cards']
    producers=sorted(k for k,c in cards.items() if k.startswith('plant:') and c.get('producer'))
    attacks=sorted(k for k,c in cards.items() if k.startswith('plant:') and not c.get('producer') and c.get('behavior') in ATTACK and c.get('damage',0)>0)
    assert {'plant:向日葵','plant:双子向日葵'}<=set(producers) and {'plant:杨桃','plant:寒冰辣椒'}<=set(attacks)
    CLASS_KEYS[:]=[producers,attacks]
    plan=dict(version=e.VERSION,parent=sha(SHIPPED),previous_challenger=old['policy'],room=sha(EXE),splits=SPLITS,
        rules='ranked daytime Home, seven vs seven, 30 native picks/bans; legal checks and simulation use the pinned PvP80 libraries',
        actions='Three quarters target step 3 or 7 (economic producer vs damage dealer). If one category is unavailable, take a documented ordinary legal pair on the same seed. Remaining quarter covers other zombie draft phases.',
        credit='At one public state, change only the immediate action, hold both policies, subsequent random variates and terrain seed constant, play to 1200s with separate 600s result.',
        replay='48 previous training pairs only; earlier validation and blind sets excluded',
        gpu='bootstrap terminal-utility gradient, frozen hidden activations plus contextual score-layer gradients; fit on public inputs, no opponent ID; distill other decisions and select by weakest opponent validation gain',
        validation='32 independent paired scenarios; choose one candidate before opening blind. Maximum .65 train-logit-unit RMS drift, validation also considers .5 shrink.',
        blind='64 independent seeds; per opposing policy 8 greedy and 24 sampled top8; compare shipped, previous challenger and selected candidate; all combat heads frozen to shipped.',
        classes=CLASS_KEYS,workers=read(DEST/'full-speed.json')['workers'],reserve_stride=1000000,cap_gib=2,free_floor_gib=40)
    path=DEST/'training-plan.json'
    if path.exists():assert read(path)==json.loads(json.dumps(plan))
    else:save(path,plan)
    return plan['workers']

def intervention(i):
    pair=i//2;stratum=pair%4
    if stratum<3:return (2 if (pair//4+stratum)%2==0 else 6),True
    return (3,8,19,12,22,14,24,26,7,10,18,28)[(pair//4)%12],False

class Choice:
    def __init__(self,i,seed,arm):
        self.step,target=intervention(i)
        self.groups=CLASS_KEYS if target else []
        self.arm=arm;self.seed=seed;self.info=None
    def select(self,action,top,groups,rank):
        assert action['side']=='zombie'
        rng=random.Random(self.seed*43+701)
        if self.groups and all(groups):
            assert action['kind']=='ban' and action['category']=='plant'
            options=[rng.choices(g,weights=[.60,.27,.13][:len(g)],k=1)[0] for g in groups]
            kind='economy-vs-attack'
        elif len(top)>=2:
            other=1 if rank!=1 else rng.randrange(2,len(top)+1)
            options=[top[rank-1],top[other-1]]
            kind='group-unavailable' if self.groups else 'ordinary'
        else:
            options=[top[0],top[0]];kind='no-contrast'
        self.info=dict(kind=kind,options=options,top=top,groups=groups,natural_rank=rank,chosen=options[self.arm])
        return self.info['chosen']

def cached(label,fn):
    path=REC/(label+'.gz')
    if path.exists():
        data=get(path);assert data['label']==label
        return data
    out=fn();out['label']=label;write_receipt(path,out)
    return out

def play_arm(split,i,arm,attempt):
    seed=SPLITS[split][0]+i+attempt*1000000
    pure='plant' if i%2==0 else ''
    def run():
        branch=Choice(i,seed,arm);start=time.perf_counter()
        sc,err=e.draft_api.draft(seed,*e.BASE,[pure] if pure else [],'top8',fast_room=EXE,intervention=branch)
        picked=time.perf_counter()
        result=dict(split=split,i=i,arm=arm,seed=seed,step=branch.step,choice=branch.info,foe='r22' if pure else 'shipped',
                    admitted=False,draft_seconds=picked-start)
        if err or branch.info is None or branch.info['kind']=='no-contrast':
            return dict(result,reason=err or 'no legal contrast')
        with games.corpus(sc) as p:g=e.game(p,sc,SHIPPED,pure,1200,expected_revision=e.PROFILE['revision'])
        return dict(result,opening=sc,game=g,admitted=True,simulation_seconds=time.perf_counter()-picked)
    return cached(f'{split}-{i:03}-{arm}-{attempt}',run)

def collect(width):
    todo=[(split,i) for split in ('train','validate') for i in range(SPLITS[split][1])]
    pairs={};invalid=[]
    phase('reinforcement-collection',width)
    start=time.perf_counter();new_games=0
    for attempt in range(8):
        if not todo:break
        jobs=[(s,i,a,attempt) for s,i in todo for a in (0,1)]
        # Put expensive r22 drafts across the queue rather than leaving all of them at the tail.
        fresh={(s,i,a) for s,i,a,k in jobs if not (REC/f'{s}-{i:03}-{a}-{k}.gz').exists()}
        pending=[j for j in jobs if j[:3] in fresh]
        rows=[play_arm(*job) for job in jobs if job[:3] not in fresh]
        if rows:print(timestamp(),'reused',len(rows),'saved receipts;',len(pending),'remaining jobs',flush=True)
        if pending:rows.extend(map_jobs(play_arm,pending,width))
        new_games+=sum(r['admitted'] and (r['split'],r['i'],r['arm']) in fresh for r in rows)
        index={(r['split'],r['i'],r['arm']):r for r in rows};retry=[]
        for s,i in todo:
            a,b=[index[s,i,n] for n in (0,1)]
            if not a['admitted'] or not b['admitted']:
                invalid.append(dict(seed=a['seed'],arms=[r['label'] for r in (a,b)],reasons=[r.get('reason') for r in (a,b)]));retry.append((s,i));continue
            step=a['step'];x=a['opening'];y=b['opening']
            assert a['seed']==b['seed'] and a['choice']['options']==b['choice']['options'] and a['choice']['top']==b['choice']['top']
            assert x['terrain_hash']==y['terrain_hash'] and x['draft_history'][:step]==y['draft_history'][:step]
            assert a['choice']['chosen']!=b['choice']['chosen']
            assert all(r['opening']['draft_history'][step]['card']==r['choice']['chosen'] for r in (a,b))
            pairs[s,i]=dict(seed=a['seed'],foe=a['foe'],step=step,kind=a['choice']['kind'],source=s,
                openings={'sample':x,'alternative':y},choices=[a['choice'],b['choice']],
                results={'sample':a['game'],'alternative':b['game']},labels=[a['label'],b['label']],
                utility_difference=utility(a['game'])-utility(b['game']))
        todo=retry
    assert not todo
    elapsed=time.perf_counter()-start
    out={s:[pairs[s,i] for i in range(SPLITS[s][1])] for s in ('train','validate')}
    info=dict(time=timestamp(),pairs={s:len(rs) for s,rs in out.items()},invalid=invalid,
         kinds={s:dict(Counter(r['kind'] for r in rs)) for s,rs in out.items()},new_games_this_invocation=new_games,elapsed_this_invocation=elapsed)
    path=DEST/'collection.json'
    if not path.exists() or new_games:save(path,info)
    return out

def run():
    from cool_pool import width as runtime_width
    width=runtime_width(setup());pairs=collect(width)
    from economy_fit import fit,evaluate
    fit(pairs);evaluate(pairs,width)
if __name__=='__main__':
    if '--worker' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':
            import economy_rl
            economy_rl.run()
    else:supervise('economy_rl.py','training')
