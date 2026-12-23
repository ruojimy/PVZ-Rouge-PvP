"""Stage future corpus freezes and local verification tasks up to the campaign deadline.
The browser operator performs the bounded L4 teacher runs when a cloud-ready receipt exists.
"""
import argparse
import gzip
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import time

from campaign_supervisor import R3, ROOT, timestamp, read, save, file_sha, existing_seeds

HERE=Path(__file__).resolve().parent
FULL_JOBS=['B3_ds5_bw15_l05','B4_ds5_bw15_l10','B5_st5_bw15_l05','B6_st5_bw15_l10','C4_d2_h128_p24','C5_d2_h128_2L_l10','D2_r3_only_st5']
# B7 has no head in the production research queue. With only the collected
# r2/r3 shards its teacher also duplicates B5's training weights.
TEACHER_JOBS=['B3_ds5_bw15_l05','B5_st5_bw15_l05','D2_r3_only_st5']
EVAL_JOBS=['B3_ds5_bw15_l05','B6_st5_bw15_l10','C5_d2_h128_2L_l10','D2_r3_only_st5']

def queue(run,ident,argv,min_ram=5.5):
    target=run/'queue'/f'{ident}.json'
    if not target.exists(): save(target,{'id':ident,'min_ram':min_ram,'argv':[str(x) for x in argv]})


def shard_records(folder):
    entries=[]
    for meta in sorted((R3/'shards'/folder).glob('*.jsonl.gz.meta.json')):
        name=meta.name.removesuffix('.meta.json'); path=meta.with_name(name)
        if path.exists():
            inf=read(meta);entries.append((path,int(inf['games'])))
    return entries


def choose_shards():
    old=shard_records('r2-backfill');smoke=shard_records('r3-smoke');r3=shard_records('r3-collect')
    orig=[x for x in r3 if not x[0].name.startswith('pvp83r3-campaign-20261223-')]
    fresh=[x for x in r3 if x[0].name.startswith('pvp83r3-campaign-20261223-')]
    all_entries=old+smoke+orig+fresh;all_new=sum(n for _,n in fresh)
    if sum(n for _,n in all_entries)<=34000:return all_entries,all_new
    # Keep r2 diverse collection, all original r3, and both recent and spaced
    # campaign shards. The full corpus remains intact for future experiments.
    core_old=[x for x in old if '-collect-' in x[0].name]
    base=core_old+smoke+orig; budget=34000-sum(n for _,n in base)
    chosen=[];recent=[];remaining=budget
    for x in reversed(fresh):
        if sum(n for _,n in recent)+x[1]>budget//2:break
        recent.append(x);remaining-=x[1]
    early=[x for x in fresh if x not in recent]
    if early and remaining>0:
        stride=max(1,len(early)/max(1,remaining//50))
        indices=sorted({min(len(early)-1,int(i*stride)) for i in range(1+int(len(early)/stride))})
        for i in indices:
            x=early[i]
            if x[1]<=remaining:chosen.append(x);remaining-=x[1]
    for x in reversed(early):
        if x not in chosen and x[1]<=remaining:chosen.append(x);remaining-=x[1]
    return base+sorted(chosen+recent,key=lambda x:x[0].name),all_new


def prepare_round(run,n,entries,new_count):
    rnd=run/f'round{n:02d}';rnd.mkdir(exist_ok=False)
    counts={'pvp83-r2':sum(k for p,k in entries if p.parent.name=='r2-backfill'),'pvp83-r3':sum(k for p,k in entries if p.parent.name!='r2-backfill')}
    save(rnd/'round-plan.json',{'round':n,'new_corpus_available':new_count,'games':sum(counts.values()),'source_games':counts,
          'shards':[str(p) for p,k in entries],'head_jobs':FULL_JOBS,'teacher_jobs':TEACHER_JOBS,'time':timestamp()})
    queue(run,f'10-r{n:02d}-prepare',[HERE/'prepare_bundle.py','--study',R3,'--out',rnd/'input',
          '--shard-plan',rnd/'round-plan.json'],4.8)


def publish_ready(run,rnd,n):
    if not (rnd/'input/bundle-receipt.json').exists() or (rnd/'cloud-ready.json').exists():return
    rec=read(rnd/'input/bundle-receipt.json'); name=f'PvP83_r3_campaign_r{n:02d}_input.zip'; inp=rnd/name
    rp=read(rnd/'round-plan.json');teacher_jobs=rp['teacher_jobs'];head_jobs=rp['head_jobs']
    if not inp.exists():shutil.copyfile(rnd/'input/bundle.zip',inp)
    assert file_sha(inp)==rec['bundle_sha256']
    notebook=rnd/f'PvP83_r3_campaign_r{n:02d}_teachers_drive.ipynb'
    subprocess.run([sys.executable,str(HERE/'make_notebook.py'),'--out',str(notebook),'--batch-id',f'campaign-20261223-r{n:02d}',
        '--bundle-sha',rec['bundle_sha256'],'--bundle-filename',name,'--mode','teachers','--seconds','900','--batch','1024',
        '--teacher-batch','2048','--q-cap','0','--deadline',read(run/'plan.json')['deadline'],'--jobs',*teacher_jobs],check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    # Reuse the checked first-round direct notebook, replacing only the round ID and frozen fingerprint.
    template=read(run/'round01/PvP83_r3_campaign_r01_teachers_direct.ipynb'); first=read(run/'round01/input/bundle-receipt.json')
    first_teacher_jobs=read(run/'round01/round-plan.json')['teacher_jobs']
    original_jobs=','.join(repr(j) for j in first_teacher_jobs)
    current_jobs=','.join(repr(j) for j in teacher_jobs)
    for c in template['cells']:
        if c['cell_type']=='code':
            code=''.join(c['source']).replace('campaign_r01',f'campaign_r{n:02d}').replace('campaign-20261223-r01',f'campaign-20261223-r{n:02d}').replace(first['bundle_sha256'],rec['bundle_sha256'])
            if original_jobs not in code:raise ValueError('Direct notebook teacher job list changed')
            code=code.replace(original_jobs,current_jobs);compile(code,'notebook','exec');c['source']=code.splitlines(True)
        elif c['cell_type']=='markdown': c['source']=['# PvP83 r3 教师网络直传备用\n','先上传本轮冻结输入 ZIP。训练完成后从文件面板下载结果，并立即释放 L4。']
    direct=rnd/f'PvP83_r3_campaign_r{n:02d}_teachers_direct.ipynb';template['metadata']['colab']['name']=direct.name;save(direct,template)
    if n>1:
        # Incremental packing reuses the original 27k cache and only processes new shards.
        base=R3/'cloud-queue/outbox/batch2-27k-20261222/payload'
        for i in range(n-1,1,-1):
            prev=run/f'round{i:02d}/input/payload'
            if (prev/'local-decisions-receipt.json').exists():base=prev;break
        queue(run,f'11-r{n:02d}-pack',[HERE/'prepare_local_decisions.py','--input',rnd/'input/payload','--reuse',base],5.5)
    save(rnd/'cloud-ready.json',{'round':n,'input':str(inp),'drive_notebook':str(notebook),'direct_notebook':str(direct),
         'manifest_sha256':rec['manifest_sha256'],'bundle_sha256':rec['bundle_sha256'],'games':rec['games'],'source_games':rec['source_games'],
         'teacher_jobs':teacher_jobs,'head_jobs':head_jobs,'status':'ready_for_L4','time':timestamp()})


def reserve_eval_seeds(run,rnd,n):
    path=rnd/'eval-seeds.json'
    if path.exists():return read(path)['base']
    used=existing_seeds();base=1700000000+n*20000000
    while True:
        proposed={base+s+i+1000000*o for s in (0,10000) for i in range(24) for o in range(8)}
        if not proposed&used:break
        base+=20000000
    assert max(proposed)<2**31
    registry=read(R3/'sealed-seeds.json');registry['seeds']=sorted(set(registry['seeds'])|proposed)
    registry['blocks'].append({'label':f'campaign-r{n:02d}-tier1-offset-reserve','seeds':sorted(proposed),'note':'Evaluation and potential native opening retry seeds'})
    save(R3/'sealed-seeds.json',registry);save(path,{'base':base,'pairs':24,'reserve_count':len(proposed)});return base


def followup(run,rnd,n,remaining,status):
    receipt_path=rnd/'heads/run-receipt.json'
    if not receipt_path.exists() or remaining<300:return
    receipt=read(receipt_path);complete=set(receipt.get('jobs_complete',[]))
    task=status.get('task') or ''
    if task and (task=='002-round01-heads' or f'r{n:02d}-heads' in task):return
    if not complete:return
    gate=rnd/'heads/gate0-native/gate0-report.json'
    queue(run,f'20-r{n:02d}-gate',[R3/'scripts/gate0_native_verify.py',rnd/'heads','--seeds','590000041','590000042'],4.5)
    if not gate.exists() or not read(gate).get('all_jobs_passed_gate0'):return
    if task and '-eval' in task:return
    base=reserve_eval_seeds(run,rnd,n)
    for job in EVAL_JOBS:
        if job in complete and remaining>400:
            out=rnd/'evals'/job
            queue(run,f'30-r{n:02d}-eval-{job}',[R3/'scripts/eval_league_r3.py','--candidate',rnd/'heads/jobs'/job/'candidate-draft.json',
                   '--out',out,'--pairs','24','--sides','plant','zombie','--seed-base',str(base),'--workers','4','--seal-label',f'campaign-r{n:02d}-tier1'],4.0)
    reports=[]
    for path in sorted((rnd/'evals').glob('*/eval-report.json')):
        d=read(path);reports.append({'job':path.parent.name,'path':str(path),'panels':d['panels'],'candidate_sha256':d['candidate_sha256']})
    if reports:save(rnd/'evaluation-summary.json',{'round':n,'reports':reports,'promoted':False,'time':timestamp()})


def finalize(run):
    # Preserve any committed native receipts from partial final blocks which were
    # not part of a flushed 50-game shard. No training is started after the deadline.
    sys.path.insert(0,str(R3/'scripts'));import verify_and_collect_r3 as c
    existing=set();seen=set();duplicate_rows=0;invalid=[];raw_rows=0
    sealed=set(read(R3/'sealed-seeds.json')['seeds']);added=0
    def eligible(rec):
        return (rec['seed'] not in sealed and rec['source_version']=='pvp83-r3'
                and rec['split_role']=='train' and len(rec['history'])==30
                and all(len(rec['decks'][s])==len(set(rec['decks'][s]))==7 for s in ('plant','zombie')))
    for p in (R3/'shards/r3-collect').glob('pvp83r3-campaign-20261223-*.jsonl.gz'):
        with gzip.open(p,'rt',encoding='utf-8') as stream:
            for line in stream:
                rec=json.loads(line);raw_rows+=1;seed=rec['seed']
                if seed in seen:duplicate_rows+=1
                seen.add(seed)
                if eligible(rec):existing.add(seed)
                else:invalid.append({'path':str(p),'seed':seed})
    for folder in sorted((R3/'receipts').glob('pvp83r3-campaign-20261223-*')):
        extra=[]
        for p in sorted(folder.glob('*.json')):
            rec=read(p)
            if rec['seed'] in seen:continue
            if not eligible(rec):
                invalid.append({'path':str(p),'seed':rec['seed']});continue
            seen.add(rec['seed'])
            existing.add(rec['seed']);extra.append(rec)
        if extra:
            c.write_r3_shard(R3/'shards/r3-collect',folder.name+'-final-partial',extra,{'source_run':folder.name,'deadline_finalized':True});added+=len(extra)
    thermal=[json.loads(line) for line in (run/'telemetry.jsonl').read_text(encoding='utf-8').splitlines() if line]
    cpu=[row['cpu_c'] for row in thermal if row.get('cpu_c') is not None]
    gpu=[row['gpu_c'] for row in thermal if row.get('gpu_c') is not None]
    summary={'time':timestamp(),'deadline':read(run/'plan.json')['deadline'],'new_r3_verified_shards':len(existing),'finalized_partial_games':added,
             'raw_new_r3_rows':raw_rows+added,'duplicate_new_r3_rows':duplicate_rows,'invalid_new_r3_rows':invalid,
             'supervisor_status':read(run/'status.json'),'cloud_budget':read(run/'cloud-budget.json'),
             'temperature':{'samples':len(thermal),'cpu_peak_c':max(cpu,default=None),'gpu_peak_c':max(gpu,default=None),
                            'cpu_samples_at_least_95c':sum(v>=95 for v in cpu),'gpu_samples_at_least_90c':sum(v>=90 for v in gpu)},
             'rounds':[],'formal_promotion':False}
    for rnd in sorted(run.glob('round[0-9][0-9]')):
        summary['rounds'].append({'round':rnd.name,'input':read(rnd/'input/bundle-receipt.json') if (rnd/'input/bundle-receipt.json').exists() else None,
            'cloud':read(rnd/'cloud-verified.json') if (rnd/'cloud-verified.json').exists() else None,
            'heads':read(rnd/'heads/run-receipt.json') if (rnd/'heads/run-receipt.json').exists() else None,
            'evaluation':read(rnd/'evaluation-summary.json') if (rnd/'evaluation-summary.json').exists() else None,
            'confirmations':[{'path':str(p),'report':read(p)} for p in sorted(rnd.glob('confirm-*/eval-report.json'))]})
    save(run/'campaign-summary.json',summary)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--run',type=Path,required=True);a=ap.parse_args();run=a.run.resolve();plan=read(run/'plan.json');end=datetime.fromisoformat(plan['deadline']).timestamp()
    first=run/'round01';p=first/'round-plan.json'
    if not p.exists():save(p,{'round':1,'new_corpus_available':0,'games':27204,'head_jobs':FULL_JOBS,'teacher_jobs':TEACHER_JOBS,'time':timestamp()})
    while time.time()<end:
        remaining=end-time.time();status=read(run/'status.json');rounds=sorted(run.glob('round[0-9][0-9]'));errors=[]
        for rnd in rounds:
            n=int(rnd.name[5:]);
            try:
                if remaining>900:publish_ready(run,rnd,n)
                followup(run,rnd,n,remaining,status)
            except Exception as exc:errors.append({'round':rnd.name,'error':repr(exc)})
        latest=rounds[-1]; n=len(rounds); rp=read(latest/'round-plan.json'); entries,new_count=choose_shards()
        if remaining>5400 and n<14 and new_count-int(rp['new_corpus_available'])>=3000 and (latest/'cloud-verified.json').exists():
            try:prepare_round(run,n+1,entries,new_count)
            except Exception as exc:errors.append({'round':n+1,'error':repr(exc)})
        ready=[str(r/'cloud-ready.json') for r in sorted(run.glob('round[0-9][0-9]')) if (r/'cloud-ready.json').exists() and not (r/'cloud-verified.json').exists()]
        save(run/'coordinator-status.json',{'time':timestamp(),'deadline':plan['deadline'],'state':'running','new_r3_committed':new_count,'rounds':len(rounds),'awaiting_L4':ready,'errors':errors})
        time.sleep(min(30,max(0,end-time.time())))
    for _ in range(60):
        if read(run/'status.json').get('state')=='stopped':break
        time.sleep(1)
    finalize(run);save(run/'coordinator-status.json',{'time':timestamp(),'state':'stopped','deadline':plan['deadline'],'summary':str(run/'campaign-summary.json')})

if __name__=='__main__':main()
