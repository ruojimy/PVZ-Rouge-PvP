"""Run paired native continuations; receipts and frozen inputs allow exact resumption."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
import os
import subprocess
import time
from build_native import ROOT, BUILD, VERSION, dump, sha
from study_paths import BASE, OUT, BINARY, CONTESTED

SIDES=('plant','zombie')
SPAWN_VETO={'未能生成该单位，未扣除脑光或冷却','未能生成该植物，未扣除阳光或冷却'}
read=lambda p:json.loads(Path(p).read_text(encoding='utf8'))
FROZEN=ROOT/'test_results/ai-nn-home-options-20261118'
def opponent_models():
    release=read(BASE/'build.json')
    root=release['data_root']
    contract=json.loads(subprocess.check_output([BINARY,'--contract'],cwd=root))
    assert contract['fingerprint']==release['fingerprint']
    src={'plant':FROZEN/'card-support-pvp77-r4-20261124/models/plant-inherited.json',
         'zombie':FROZEN/'ranked-seven-20261120/battle/weights/macro.json'}
    report={}
    for side,path in src.items():
        d=read(path);old=d['behaviors'];new=contract['behaviors']
        assert d['format']=='pvz-deepset-hybrid-1' and d['enabled_heads'][0 if side=='plant' else 2]
        for i,row in enumerate(d['unit']['weight']):
            assert len(row)==len(old)+16
            d['unit']['weight'][i]=row[:16]+[row[16+old.index(k)] if k in old else 0. for k in new]
        d.update(behaviors=new,sim_fingerprint=contract['fingerprint'],rules_hash=contract['rules_hash'],catalog_hash=contract['catalog_hash'])
        target=OUT/('opponent-'+side+'.json');dump(target,d)
        report[side]={'source':str(path),'source_sha256':sha(path),'path':str(target),'sha256':sha(target),'new_behavior_inputs_zeroed':sorted(set(new)-set(old)),'retired_inputs':sorted(set(old)-set(new))}
    dump(OUT/'opponents.json',report)

def result_at(outcome):
    if not outcome['finished']:return 'T'
    d=outcome['result']
    if isinstance(d,dict) and d.get('winner') in SIDES:return d['winner']
    if isinstance(d,dict) and d.get('winner') in ('draw',None):return 'D'
    raise ValueError(outcome)

def receipt(label,foe,side,mode,tick=None,choice=None):
    tag=foe+'-'+mode
    if mode!='trace':tag+='-'+side
    if mode=='force':tag+=f'-{tick}-{choice}'
    return OUT/'games'/label/(tag+'.json')

def play(label,foe='r22',side='both',mode='trace',tick=None,choice=None):
    target=receipt(label,foe,side,mode,tick,choice)
    if target.exists():return read(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    root=read(BASE/'build.json')['data_root']
    config={'mode':mode,'side':side,'both_required':CONTESTED}
    if mode=='force':config.update(tick=tick,choice=choice)
    if mode in ('single','multi'):config['model']=str(OUT/('student-'+side+'.json'))
    cf=target.with_suffix('.config');dump(cf,config)
    corpus=BASE/'openings'/label
    opener=read(corpus/'opening.json')
    scratch=target.with_suffix('.jsonl')
    cmd=[BINARY,'--corpus',corpus,'--id','000','--out',scratch,'--no-records','--digest-every','0','--limit-seconds','1200','--control-hz','15']
    if foe!='r22':cmd+=['--planner','nn','--nn-seat',foe,'--model',OUT/('opponent-'+foe+'.json')]
    p=subprocess.run(cmd,cwd=root,env={**os.environ,'PVZ_BRANCH_CONFIG':str(cf)},capture_output=True,timeout=750)
    if p.returncode:raise RuntimeError((label,mode,p.stderr.decode('utf8','replace')[-1000:]))
    h,f=[json.loads(x) for x in scratch.read_text(encoding='utf8').splitlines()]
    assert not f['ai_error'],(label,mode,f['ai_error'])
    assert (f['finished'] or f['timeout']) and h['rules']==opener['rules'] and h['seed']==opener['seed'] and h['decks']==opener['decks']
    if foe!='r22':assert h['model_sha256']==read(OUT/'opponents.json')[foe]['sha256']
    data={'label':label,'seed':opener['seed'],'foe':foe,'side':side,'mode':mode,'regular':result_at(f['regular']),
          'extended':result_at(f),'seconds':f['time'],'digest':f['log_sha256'],'deployments':f['deployments'],
          'study':f['study'],'header_build':h['build'],'wall_seconds':json.loads(p.stdout.splitlines()[-1])['wall_seconds']}
    for actor in SIDES:
        study=data['study'][actor]
        for action in study['activity']:
            if action['error'] and action['error'] not in SPAWN_VETO:
                raise RuntimeError((label,actor,mode,'native experimental command rejected',action))
        for event in study['events']:
            if event['choice']==1 or (actor=='plant' and event['choice']==3):
                assert event['status']=='deployed' or (event['status']=='rejected' and any(
                    a['error'] in SPAWN_VETO for a in study['activity'])),(label,actor,event)
            if event.get('spawned'):
                assert event['built'] and event['grave_id'] and any(
                    row['command'].get('grave')==event['grave_id'] for row in study['activity'])
    if mode=='force':
        base=read(receipt(label,foe,'both','trace'))
        pair=lambda row:next(e for e in row['study'][side]['events'] if e['tick']==tick)
        old,new=pair(base),pair(data)
        assert new['choice']==choice and new['actions'][choice]['legal']
        for key in ('prefix','signal','features','actions'):assert old[key]==new[key],(label,side,tick,key)
        assert data['study'][side]['interventions']==1
    if mode in ('single','multi'):
        from learn import choose
        model=read(config['model'])
        for event in data['study'][side]['events']:assert event['choice']==choose(model,event),(label,event['tick'])
        assert data['study'][side]['interventions']<=(1 if mode=='single' else 8)
        data['student_sha256']=sha(config['model'])
    dump(target,data);cf.unlink();scratch.unlink()
    return data

def run_jobs(jobs,stage,lanes):
    jobs=list(dict.fromkeys(jobs)); total=len(jobs)
    print(stage,'jobs',total,'lanes',lanes,flush=True)
    start=time.monotonic()
    with ThreadPoolExecutor(lanes) as pool:
        pending={pool.submit(play,*j):j for j in jobs}
        for n,f in enumerate(as_completed(pending),1):
            try:f.result()
            except Exception:
                for other in pending:other.cancel()
                print('failed',pending[f],flush=True);raise
            if n%20==0 or n==total:
                info={'stage':stage,'complete':n,'total':total,'elapsed_s':round(time.monotonic()-start)}
                dump(OUT/'progress.json',info); print(info,flush=True)

def jobs_for(labels,foes):
    for label in labels:
        for foe in foes:
            row=read(receipt(label,foe,'both','trace'))
            for side in SIDES:
                if foe==side:continue
                for e in row['study'][side]['events']:
                    for i in (1,2,3):
                        if e['actions'][i]['legal']:yield (label,foe,side,'force',e['tick'],i)

def preflight():
    from pin_release import PIN
    opponent_models()
    if CONTESTED:
        dump(OUT/'plan.json',{'parent':sha(BASE/'plan.json'),'openings':sha(BASE/'splits.json'),
             'change':'Require both active alternatives to pass native placement in the same state. Also trigger when both first become legal during a two-second availability scan. Same two windows. No blind outcomes consulted.',
             'learner':'same architecture, training split and grouped margin selection as first-event study'})
    out=OUT/'preflight';out.mkdir(exist_ok=True)
    records=[];shipping=[]
    for label in ('train-000','train-001','train-002'):
        base=play(label)
        d=out/(label+'-reference.jsonl')
        args=[BUILD/'Release/reference_match.exe','--corpus',BASE/'openings'/label,'--id','000','--out',d,'--no-records','--digest-every','0','--limit-seconds','1200','--control-hz','15']
        proc=subprocess.run(args,cwd=read(BASE/'build.json')['data_root'],capture_output=True,timeout=500,check=True)
        f=json.loads(d.read_text(encoding='utf8').splitlines()[-1]);assert not f['ai_error'] and f['log_sha256']==base['digest']
        records.append({'opening':label,'digest':base['digest'],'terminal_tick':f['tick']})
        old=PIN/'release-linked/reference_match.exe'
        if not CONTESTED and old.exists():
            assert sha(old)==read(old.with_name('original-manifest.json'))['binary_sha256']
            legacy=out/(label+'-shipping-reference.jsonl')
            args[0]=old;args[args.index('--out')+1]=legacy
            subprocess.run(args,cwd=read(BASE/'build.json')['data_root'],capture_output=True,timeout=500,check=True)
            row=json.loads(legacy.read_text(encoding='utf8').splitlines()[-1])
            assert not row['ai_error'] and row['log_sha256']==base['digest']
            shipping.append({'opening':label,'digest':row['log_sha256'],'terminal_tick':row['tick']})
    dump(out/'equivalence.json',records)
    if shipping:dump(out/'shipping-equivalence.json',shipping)
    examples={}
    for label in read(BASE/'splits.json')['train']:
        if len(examples)==4:break
        trace=play(label)
        for side in SIDES:
            for event in trace['study'][side]['events']:
                for choice in (1,3):
                    tag=f'{side}-{choice}'
                    if tag in examples or not event['actions'][choice]['legal']:continue
                    branch=play(label,'r22',side,'force',event['tick'],choice)
                    outcome=next(e for e in branch['study'][side]['events'] if e['tick']==event['tick'])
                    examples[tag]={'opening':label,'tick':event['tick'],'status':outcome['status'],
                                   'receipt':str(receipt(label,'r22',side,'force',event['tick'],choice))}
    for key in ('plant-1','zombie-1'):
        assert examples.get(key,{}).get('status')=='deployed',examples
    dump(out/'commands.json',examples)

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['preflight','train','test','extended-test-forks']);p.add_argument('--lanes',type=int,default=10)
    args=p.parse_args();splits=read(BASE/'splits.json');train=splits['train']
    if args.stage=='preflight':preflight();return
    if args.stage=='train':
        assert (OUT/'preflight/equivalence.json').exists()
        run_jobs([(l,'r22','both','trace') for l in train],'development-baselines',args.lanes)
        run_jobs(jobs_for(train,['r22']),'development-branches',args.lanes);return
    evidence=read(OUT/'freeze.json')
    assert all(sha(OUT/('student-'+s+'.json'))==evidence[s]['sha256'] for s in SIDES)
    labels=splits['blind-a']+splits['blind-b']+splits['greedy']
    if args.stage=='test':
        run_jobs([(l,f,'both','trace') for l in labels for f in ('r22','plant','zombie')],'sealed-baselines',args.lanes)
        run_jobs([(l,foe,side,m) for l in labels for side in SIDES for foe in ('r22',SIDES[side=='plant']) for m in ('single','multi')],'sealed-play',args.lanes)
    elif args.stage=='extended-test-forks':
        run_jobs(jobs_for(labels,['r22']),'sealed-single-decision-branches',args.lanes)

if __name__=='__main__':main()

