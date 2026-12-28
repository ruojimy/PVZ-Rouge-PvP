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

from campaign_supervisor import R3, ROOT, LEGACY_STUDY, COLLECT_FOLDER, timestamp, read, save, file_sha, existing_seeds

HERE=Path(__file__).resolve().parent
FULL_JOBS=['B3_ds5_bw15_l05','B4_ds5_bw15_l10','B5_st5_bw15_l05','B6_st5_bw15_l10','C4_d2_h128_p24','C5_d2_h128_2L_l10','D2_r3_only_st5']
# B7 has no head in the production research queue. With only the collected
# r2/r3 shards its teacher also duplicates B5's training weights.
TEACHER_JOBS=['B3_ds5_bw15_l05','B5_st5_bw15_l05','D2_r3_only_st5']
EVAL_JOBS=['B3_ds5_bw15_l05','B6_st5_bw15_l10','C5_d2_h128_2L_l10','D2_r3_only_st5']
LINEUP_JOBS=['P0_lineup_control','P1_lineup_st5','P2_lineup_st5_p24']
LINEUP_TEACHERS=['P0_lineup_control','P1_lineup_st5']
LINEUP_R4_FOCUS='P3_r4_focus_st5'
FUNCTION_JOBS=['P4_r4_unused_slots','P5_r4_functional_coverage']

def queue(run,ident,argv,min_ram=5.5):
    target=run/'queue'/f'{ident}.json'
    if not target.exists(): save(target,{'id':ident,'min_ram':min_ram,'argv':[str(x) for x in argv]})


def shard_records(folder,study=R3):
    entries=[]
    for meta in sorted((study/'shards'/folder).glob('*.jsonl.gz.meta.json')):
        name=meta.name.removesuffix('.meta.json'); path=meta.with_name(name)
        if path.exists():
            inf=read(meta);entries.append((path,int(inf['games'])))
    return entries


def choose_shards(plan=None):
    current_r4=R3.name=='ai-pvp83-r4'
    old=shard_records('r2-backfill',LEGACY_STUDY);smoke=shard_records('r3-smoke',LEGACY_STUDY);r3=shard_records('r3-collect',LEGACY_STUDY)
    if plan and plan.get('exploration_profile')=='plant_lineup':
        prefix=plan['collection_prefix']+'-'
        fresh=shard_records(COLLECT_FOLDER) if current_r4 else [x for x in r3 if x[0].name.startswith(prefix)]
        historical=r3 if current_r4 else [x for x in r3 if not x[0].name.startswith(prefix)]
        def spaced(entries,budget):
            if not entries or budget<=0:return []
            if sum(n for _,n in entries)<=budget:return entries
            stride=max(1,len(entries)/max(1,budget//50))
            selected=[]
            for ix in sorted({min(len(entries)-1,int(i*stride)) for i in range(1+int(len(entries)/stride))}):
                p,n=entries[ix]
                if n<=budget:selected.append((p,n));budget-=n
            return selected
        # Prioritize every new lineup and deployment-labeled game, with a
        # time-spaced cross-section of the previous pure r3 and r2 corpora.
        recent=[]; budget=22000 if current_r4 else 34000
        for x in reversed(fresh):
            if x[1]>budget:break
            recent.append(x);budget-=x[1]
        history=[] if current_r4 else spaced(old,min(6500,budget//4))
        budget-=sum(n for _,n in history)
        baseline=spaced(smoke+historical,budget)
        return history+baseline+list(reversed(recent)),sum(n for _,n in fresh)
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
    if R3.name=='ai-pvp83-r4':
        counts={'pvp83-r3':sum(k for p,k in entries if p.parent.name!='r4-collect'),'pvp83-r4':sum(k for p,k in entries if p.parent.name=='r4-collect')}
    else:
        counts={'pvp83-r2':sum(k for p,k in entries if p.parent.name=='r2-backfill'),'pvp83-r3':sum(k for p,k in entries if p.parent.name!='r2-backfill')}
    plan=read(run/'plan.json')
    lineup=plan.get('exploration_profile')=='plant_lineup'
    extra=[LINEUP_R4_FOCUS] if lineup and R3.name=='ai-pvp83-r4' and n>=2 else []
    head_jobs=LINEUP_JOBS+extra if lineup else FULL_JOBS
    teacher_jobs=LINEUP_TEACHERS+extra if lineup else TEACHER_JOBS
    if plan.get('function_ablation'):
        head_jobs=[LINEUP_R4_FOCUS,*FUNCTION_JOBS]
        teacher_jobs=[FUNCTION_JOBS[0]]
    save(rnd/'round-plan.json',{'round':n,'new_corpus_available':new_count,'games':sum(counts.values()),'source_games':counts,
          'shards':[str(p) for p,k in entries],'head_jobs':head_jobs,
          'teacher_jobs':teacher_jobs,'time':timestamp()})
    queue(run,f'10-r{n:02d}-prepare',[HERE/'prepare_bundle.py','--study',R3,'--out',rnd/'input',
          '--shard-plan',rnd/'round-plan.json'],4.8)


def publish_ready(run,rnd,n):
    if not (rnd/'input/bundle-receipt.json').exists() or (rnd/'cloud-ready.json').exists():return
    plan=read(run/'plan.json');lineup=plan.get('exploration_profile')=='plant_lineup'
    rule_tag='r4' if R3.name=='ai-pvp83-r4' else 'r3'
    batch=f'PvP83_{rule_tag}_lineup_{run.name.removeprefix("codex-")}_r{n:02d}' if lineup else f'PvP83_r3_campaign_r{n:02d}'
    rec=read(rnd/'input/bundle-receipt.json'); name=f'{batch}_input.zip'; inp=rnd/name
    rp=read(rnd/'round-plan.json');teacher_jobs=rp['teacher_jobs'];head_jobs=rp['head_jobs']
    cloud_mode='batch' if plan.get('function_ablation') else 'teachers'
    cloud_jobs=FUNCTION_JOBS if cloud_mode=='batch' else teacher_jobs
    if not inp.exists():shutil.copyfile(rnd/'input/bundle.zip',inp)
    assert file_sha(inp)==rec['bundle_sha256']
    notebook=rnd/f'{batch}_teachers_drive.ipynb'
    batch_id=f'{run.name}-r{n:02d}' if lineup else f'campaign-20261223-r{n:02d}'
    subprocess.run([sys.executable,str(HERE/'make_notebook.py'),'--out',str(notebook),'--batch-id',batch_id,
        '--bundle-sha',rec['bundle_sha256'],'--bundle-filename',name,'--mode',cloud_mode,'--seconds','1050','--batch','1024',
        '--teacher-batch','2048','--q-cap','0','--deadline',plan['deadline'],'--jobs',*cloud_jobs],check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    # Reuse the checked first-round direct notebook, replacing only the round ID and frozen fingerprint.
    template_run=LEGACY_STUDY/'campaigns/codex-20261223-2200' if lineup else run
    template=read(template_run/'round01/PvP83_r3_campaign_r01_teachers_direct.ipynb'); first=read(template_run/'round01/input/bundle-receipt.json')
    first_teacher_jobs=read(template_run/'round01/round-plan.json')['teacher_jobs']
    first_deadline=read(template_run/'plan.json')['deadline']
    original_jobs=','.join(repr(j) for j in first_teacher_jobs)
    current_jobs=','.join(repr(j) for j in cloud_jobs)
    for c in template['cells']:
        if c['cell_type']=='code':
            code=''.join(c['source']).replace('PvP83_r3_campaign_r01',batch).replace('campaign-20261223-r01',batch_id).replace(first['bundle_sha256'],rec['bundle_sha256']).replace(first_deadline,plan['deadline'])
            if original_jobs not in code:raise ValueError('Direct notebook teacher job list changed')
            code=code.replace(original_jobs,current_jobs)
            if cloud_mode=='batch':
                code=code.replace("'--mode','teachers'", "'--mode','batch'")
            compile(code,'notebook','exec');c['source']=code.splitlines(True)
        elif c['cell_type']=='markdown': c['source']=['# PvP83 r3 教师网络直传备用\n','先上传本轮冻结输入 ZIP。训练完成后从文件面板下载结果，并立即释放 L4。']
    direct=rnd/f'{batch}_teachers_direct.ipynb';template['metadata']['colab']['name']=direct.name;save(direct,template)
    if n>1 or lineup:
        # Incremental packing reuses the original 27k cache and only processes new shards.
        base=None if rule_tag=='r4' else LEGACY_STUDY/'campaigns/codex-20261223-2200/round08/input/payload' if lineup else R3/'cloud-queue/outbox/batch2-27k-20261222/payload'
        for i in range(n-1,0,-1):
            prev=run/f'round{i:02d}/input/payload'
            if (prev/'local-decisions-receipt.json').exists():base=prev;break
        args=[HERE/'prepare_local_decisions.py','--input',rnd/'input/payload']
        if base is not None:args+=['--reuse',base]
        queue(run,f'11-r{n:02d}-pack',args,5.5)
    if cloud_mode=='batch':
        payload=rnd/'input/payload'
        queue(run,f'12-r{n:02d}-heads-control',[payload/'trainer_v2.py','--input',payload,
              '--output',rnd/'heads-control','--mode','batch','--device','cuda','--batch','1024',
              '--teacher-batch','2048','--q-cap','0','--seconds','900','--jobs',LINEUP_R4_FOCUS],5.8)
    save(rnd/'cloud-ready.json',{'round':n,'input':str(inp),'drive_notebook':str(notebook),'direct_notebook':str(direct),
         'manifest_sha256':rec['manifest_sha256'],'bundle_sha256':rec['bundle_sha256'],'games':rec['games'],'source_games':rec['source_games'],
         'teacher_jobs':teacher_jobs,'head_jobs':head_jobs,'cloud_jobs':cloud_jobs,'cloud_mode':cloud_mode,
         'status':'ready_for_L4','time':timestamp()})


def reserve_eval_seeds(run,rnd,n,pairs=24,tag='tier1'):
    path=rnd/('eval-seeds.json' if tag=='tier1' else f'{tag}-seeds.json')
    if path.exists():return read(path)['base']
    used=existing_seeds();base=1700000000+n*20000000
    while True:
        proposed={base+s+i+1000000*o for s in (0,10000) for i in range(pairs) for o in range(8)}
        if not proposed&used:break
        base+=20000000
    assert max(proposed)<2**31
    registry=read(R3/'sealed-seeds.json');registry['seeds']=sorted(set(registry['seeds'])|proposed)
    registry['blocks'].append({'label':f'{run.name}-r{n:02d}-{tag}-offset-reserve','seeds':sorted(proposed),'note':'Evaluation and potential native opening retry seeds'})
    save(R3/'sealed-seeds.json',registry);save(path,{'base':base,'pairs':pairs,'reserve_count':len(proposed)});return base


def followup(run,rnd,n,remaining,status):
    receipt_path=rnd/'heads/run-receipt.json'
    if not receipt_path.exists() or remaining<300:return
    receipt=read(receipt_path);complete=set(receipt.get('jobs_complete',[]))
    task=status.get('task') or ''
    if task and (task=='002-round01-heads' or f'r{n:02d}-heads' in task):return
    if not complete:return
    gate=rnd/'heads/gate0-native/gate0-report.json'
    if read(run/'plan.json').get('function_ablation'):
        planned=set(read(rnd/'round-plan.json')['head_jobs'])
        if planned!=complete:return
    queue(run,f'20-r{n:02d}-gate',[R3/'scripts/gate0_native_verify.py',rnd/'heads','--seeds','590000041','590000042'],4.5)
    if not gate.exists() or not read(gate).get('all_jobs_passed_gate0'):return
    if task and '-eval' in task:return
    base=reserve_eval_seeds(run,rnd,n)
    lineup=read(run/'plan.json').get('exploration_profile')=='plant_lineup'
    planned_jobs=read(rnd/'round-plan.json')['head_jobs'] if lineup else EVAL_JOBS
    for job in planned_jobs:
        if job in complete and remaining>400:
            out=rnd/'evals'/job
            script='eval_league_r4.py' if R3.name=='ai-pvp83-r4' else 'eval_league_r3.py'
            sides=['plant'] if lineup else ['plant','zombie']
            sampling=['--stochastic-focal'] if lineup and R3.name=='ai-pvp83-r4' else []
            queue(run,f'30-r{n:02d}-eval-{job}',[R3/'scripts'/script,'--candidate',rnd/'heads/jobs'/job/'candidate-draft.json',
                   '--out',out,'--pairs','24','--sides',*sides,'--seed-base',str(base),'--workers','4','--seal-label',f'campaign-r{n:02d}-tier1',*sampling],4.0)
    reports=[]
    for path in sorted((rnd/'evals').glob('*/eval-report.json')):
        d=read(path);reports.append({'job':path.parent.name,'path':str(path),'panels':d['panels'],'candidate_sha256':d['candidate_sha256']})
    if reports:save(rnd/'evaluation-summary.json',{'round':n,'reports':reports,'promoted':False,'time':timestamp()})
    if lineup and R3.name=='ai-pvp83-r4' and len(reports)==len(planned_jobs):
        queue_lineup_confirmation(run,rnd,n,reports,remaining)


def queue_lineup_confirmation(run,rnd,n,reports,remaining):
    """Promising stochastic screens graduate to independent greedy promotion panels."""
    if remaining<1800:return
    functional=read(run/'plan.json').get('function_ablation',False)
    def eligible(panel,minimum,p_limit):
        return (panel['net']>=minimum and panel['mcnemar_p']<=p_limit and panel['timeouts'][1]<=panel['timeouts'][0]
                and panel['candidate_lineup']['early_defeats_120s']<=panel['anchor_lineup']['early_defeats_120s'])
    def functional_gain(panel):
        a,c=panel['anchor_lineup'],panel['candidate_lineup']
        roles=('small','defense','support','burst','area')
        used=lambda lineup:sum(lineup.get('deployed_role_slots',{}).get(role,0) for role in roles)
        return (c['big_slots_never_deployed']<=a['big_slots_never_deployed'] and used(c)>used(a))
    choice=rnd/'lineup-finalist.json'
    if not choice.exists():
        promising=[r for r in reports if eligible(r['panels']['plant'],3,1.)
                   and (not functional or (r['job'] in FUNCTION_JOBS and functional_gain(r['panels']['plant'])))]
        if not promising:return
        best=max(promising,key=lambda r:r['panels']['plant']['net'])
        save(choice,{'job':best['job'],'screen':best,'time':timestamp()})
    job=read(choice)['job'];candidate=rnd/'heads/jobs'/job/'candidate-draft.json';script=R3/'scripts/eval_league_r4.py'
    out64=rnd/'confirm-plant64';base=reserve_eval_seeds(run,rnd,n,64,'confirm64')
    queue(run,f'40-r{n:02d}-eval-confirm64',[script,'--candidate',candidate,'--out',out64,'--pairs','64','--sides','plant',
          '--seed-base',str(base),'--workers','4','--seal-label',f'{run.name}-r{n:02d}-confirm64'],4.)
    report64=out64/'eval-report.json'
    if remaining<7200 or not report64.exists():return
    confirmed=read(report64)['panels']['plant']
    if not eligible(confirmed,4,.05) or (functional and not functional_gain(confirmed)):return
    base=reserve_eval_seeds(run,rnd,n,400,'confirm400');out400=rnd/'confirm-plant400'
    queue(run,f'41-r{n:02d}-eval-confirm400',[script,'--candidate',candidate,'--out',out400,'--pairs','400','--sides','plant',
          '--seed-base',str(base),'--workers','4','--seal-label',f'{run.name}-r{n:02d}-confirm400'],4.)


def local_fallback(run,rnd,n,remaining):
    """Use available local compute if a requested cloud handoff cannot be made."""
    flag=run/'local-fallback-enabled.json'
    ready=rnd/'cloud-ready.json'
    if not flag.exists() or not ready.exists() or (rnd/'cloud-verified.json').exists() or remaining<1800:
        return
    age=time.time()-datetime.fromisoformat(read(ready)['time']).timestamp()
    if age<120 or (rnd/'local-fallback-queued.json').exists():return
    # A live browser operation may request a brief lease to finish a genuine
    # cloud return. An expired lease cannot hold the local GPU indefinitely.
    lease=rnd/'cloud-transfer-lease.json'
    if lease.exists() and datetime.fromisoformat(read(lease)['expires']).timestamp()>time.time():return
    rp=read(rnd/'round-plan.json');payload=rnd/'input/payload'
    queue(run,f'12-r{n:02d}-heads-local',[payload/'trainer_v2.py','--input',payload,'--output',rnd/'heads',
          '--mode','batch','--device','cuda','--batch','1024','--teacher-batch','2048','--q-cap','0',
          '--seconds',str(int(min(6600,remaining-900))),'--jobs',*rp['head_jobs']],5.8)
    save(rnd/'local-fallback-queued.json',{'time':timestamp(),'actual_device':'local CUDA','reason':read(flag).get('reason'),
                                         'jobs':rp['head_jobs']})


def finalize(run):
    # Preserve any committed native receipts from partial final blocks which were
    # not part of a flushed 50-game shard. No training is started after the deadline.
    sys.path.insert(0,str(R3/'scripts'))
    if R3.name=='ai-pvp83-r4':import verify_and_collect_r4 as c
    else:import verify_and_collect_r3 as c
    existing=set();seen=set();duplicate_rows=0;invalid=[];raw_rows=0
    sealed=set(read(R3/'sealed-seeds.json')['seeds']);added=0
    def eligible(rec):
        return (rec['seed'] not in sealed and rec['source_version']==read(run/'plan.json').get('source_version','pvp83-r3')
                and rec['split_role']=='train' and len(rec['history'])==30
                and all(len(rec['decks'][s])==len(set(rec['decks'][s]))==7 for s in ('plant','zombie')))
    prefix=read(run/'plan.json').get('collection_prefix','pvp83r3-campaign-20261223')
    for p in (R3/'shards'/COLLECT_FOLDER).glob(prefix+'-*.jsonl.gz'):
        with gzip.open(p,'rt',encoding='utf-8') as stream:
            for line in stream:
                rec=json.loads(line);raw_rows+=1;seed=rec['seed']
                if seed in seen:duplicate_rows+=1
                seen.add(seed)
                if eligible(rec):existing.add(seed)
                else:invalid.append({'path':str(p),'seed':seed})
    for folder in sorted((R3/'receipts').glob(prefix+'-*')):
        extra=[]
        for p in sorted(folder.glob('*.json')):
            rec=read(p)
            if rec['seed'] in seen:continue
            if not eligible(rec):
                invalid.append({'path':str(p),'seed':rec['seed']});continue
            seen.add(rec['seed'])
            existing.add(rec['seed']);extra.append(rec)
        if extra:
            c.write_r3_shard(R3/'shards'/COLLECT_FOLDER,folder.name+'-final-partial',extra,{'source_run':folder.name,'deadline_finalized':True});added+=len(extra)
    thermal=[json.loads(line) for line in (run/'telemetry.jsonl').read_text(encoding='utf-8').splitlines() if line]
    cpu=[row['cpu_c'] for row in thermal if row.get('cpu_c') is not None]
    gpu=[row['gpu_c'] for row in thermal if row.get('gpu_c') is not None]
    summary={'time':timestamp(),'deadline':read(run/'plan.json')['deadline'],'new_r3_verified_shards':len(existing),'finalized_partial_games':added,
             'raw_new_r3_rows':raw_rows+added,'duplicate_new_r3_rows':duplicate_rows,'invalid_new_r3_rows':invalid,
             'supervisor_status':read(run/'status.json'),'cloud_budget':read(run/'cloud-budget.json') if (run/'cloud-budget.json').is_file() else None,
             'cloud_session':read(run/'cloud-session-receipt.json') if (run/'cloud-session-receipt.json').is_file() else None,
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
    lineup=plan.get('exploration_profile')=='plant_lineup'
    first=run/'round01';p=first/'round-plan.json'
    if not lineup and not p.exists():save(p,{'round':1,'new_corpus_available':0,'games':27204,'head_jobs':FULL_JOBS,'teacher_jobs':TEACHER_JOBS,'time':timestamp()})
    while time.time()<end:
        remaining=end-time.time();status=read(run/'status.json');rounds=sorted(run.glob('round[0-9][0-9]'));errors=[]
        for rnd in rounds:
            n=int(rnd.name[5:]);
            try:
                if remaining>900:publish_ready(run,rnd,n)
                if lineup:local_fallback(run,rnd,n,remaining)
                followup(run,rnd,n,remaining,status)
            except Exception as exc:errors.append({'round':rnd.name,'error':repr(exc)})
        n=len(rounds);entries,new_count=choose_shards(plan)
        if lineup and n==0 and remaining>2700 and new_count>=500:
            try:prepare_round(run,1,entries,new_count)
            except Exception as exc:errors.append({'round':1,'error':repr(exc)})
        if n:
            latest=rounds[-1];rp=read(latest/'round-plan.json')
        latest_complete=n and ((latest/'cloud-verified.json').exists() or (latest/'heads/run-receipt.json').exists())
        # The first r4 freeze is intentionally small. Refresh it after another
        # 500 native games, then at 1500-game intervals so the L4 has useful
        # new training batches without waiting on a full 3000-game increment.
        increment=(500 if n==1 else 1500) if lineup and R3.name=='ai-pvp83-r4' else 3000
        if n and remaining>5400 and n<14 and new_count-int(rp['new_corpus_available'])>=increment and latest_complete:
            try:prepare_round(run,n+1,entries,new_count)
            except Exception as exc:errors.append({'round':n+1,'error':repr(exc)})
        ready=[str(r/'cloud-ready.json') for r in sorted(run.glob('round[0-9][0-9]')) if (r/'cloud-ready.json').exists() and not (r/'cloud-verified.json').exists() and not (r/'local-fallback-queued.json').exists()]
        save(run/'coordinator-status.json',{'time':timestamp(),'deadline':plan['deadline'],'state':'running','new_r3_committed':new_count,'rounds':len(rounds),'awaiting_L4':ready,'errors':errors})
        time.sleep(min(30,max(0,end-time.time())))
    for _ in range(60):
        if read(run/'status.json').get('state')=='stopped':break
        time.sleep(1)
    finalize(run);save(run/'coordinator-status.json',{'time':timestamp(),'state':'stopped','deadline':plan['deadline'],'summary':str(run/'campaign-summary.json')})

if __name__=='__main__':main()
