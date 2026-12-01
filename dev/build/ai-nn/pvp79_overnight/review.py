"""Review the current run at fixed milestones and publish options for the next wave."""
from common import *
import gzip
import msvcrt
import shutil
import subprocess
import time
from collections import Counter
import psutil

DEFAULT={'revision':0,'workers':8,'margins':{'plant':.12,'zombie':.12},
         'later_zombie':False,'later_plant':False,'extra_drafts':False}
def control():
    path=OUT/'control.json'
    return read(path) if path.exists() else DEFAULT
def summarize():
    st=read(OUT/'state.json') if (OUT/'state.json').exists() else {}
    recent=sorted((OUT/'train').glob('*.json.gz'))[-48:]
    counts=Counter();stats={s:Counter() for s in ('plant','zombie')}
    for p in recent:
        d=json.loads(gzip.decompress(p.read_bytes()));counts[d['core']]+=1
        for s,v in d['sides'].items():
            side=stats[s];side['openings']+=1;side['eligible']+=bool(v['rows'])
            for row in v['rows']:
                side['second']+=bool(row['path'])
                for y in row['target']:
                    if y is None:continue
                    side['alternatives']+=1;side['changed']+=y!=0;side['positive']+=y>0
    val={s:Counter() for s in stats}
    for h in st.get('history',[])[-3:]:
        for s in stats:val[s].update(h['validation'][s]['candidate'])
    return {'time':timestamp(),'completed_waves':st.get('wave',0),'all_training_openings':sum(1 for _ in (OUT/'train').glob('*.json.gz')),
            'recent_core_counts':dict(counts),'train':stats,'validation_last_three':val,'disk':read(OUT/'status.json'),
            'last_progress':read(OUT/'progress.json') if (OUT/'progress.json').exists() else {}}
def decide(snapshot,previous,index):
    next_options={**previous,'revision':index,'margins':dict(previous['margins'])};reasons=[]
    for s,r in snapshot['train'].items():
        if r['openings']>=12:
            sparse=r['positive']<max(4,.055*r['alternatives']) or r['eligible']<.45*r['openings']
            next_options['later_'+s]=sparse
            if sparse:reasons.append(s+' additional later training opportunities')
        v=snapshot['validation_last_three'][s]
        if v['n']>=16 and v['lost']>v['gained']:
            next_options['margins'][s]=min(.36,round(previous['margins'][s]+.06,2))
            reasons.append(s+' raise intervention margin after lost wins')
        elif v['n']>=16 and not v['acted'] and r['positive']>=6:
            next_options['margins'][s]=max(.06,round(previous['margins'][s]-.03,2))
            reasons.append(s+' lower inactive margin given positive development evidence')
    cores=snapshot['recent_core_counts'];n=sum(cores.values())
    if n>=12:
        next_options['extra_drafts']=max(cores.values())/n>.30 or len(cores)<7
        if next_options['extra_drafts']:reasons.append('more candidate drafts for underrepresented cores')
    disk=snapshot['disk']
    next_options['workers']=4 if disk['free_bytes']<FLOOR+8*GIB or disk['bytes_used']>LIMIT*.70 else 8
    if next_options['workers']!=previous['workers']:reasons.append('adjust simultaneous workspaces for disk headroom')
    return next_options,reasons

def schedule():
    path=OUT/'review-schedule.json'
    if path.exists():return read(path)
    pid=read(OUT/'status.json')['guard_pid'];start=psutil.Process(pid).create_time()
    epochs=[start+i*9000 for i in (1,2,3) if start+i*9000<END]
    record={'start':datetime.fromtimestamp(start,TZ).isoformat(),'times':[datetime.fromtimestamp(t,TZ).isoformat(timespec='seconds') for t in epochs],
            'epochs':epochs,'deadline':datetime.fromtimestamp(END,TZ).isoformat()}
    save(path,record);return record

def watch():
    lock=(OUT/'review.lock').open('a+b');lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    times=schedule();directory=OUT/'reviews';directory.mkdir(exist_ok=True)
    # The first worker was already collecting counterfactuals when the review
    # schedule was requested. Hand off only after it commits its first wave.
    upgrade=OUT/'review-handoff.json'
    if upgrade.exists():
        original=read(upgrade)
        while time.time()<END and not (OUT/'state.json').exists():
            if not psutil.pid_exists(original['pid']):break
            time.sleep(3)
        if time.time()<END and psutil.pid_exists(original['pid']):
            child=psutil.Process(original['pid'])
            if abs(child.create_time()-original['birth'])<.01 and str(HERE/'worker.py') in child.cmdline() and '--guarded' in child.cmdline():
                child.terminate()
        upgrade.unlink(missing_ok=True)
    for i,t in enumerate(times['epochs'],1):
        receipt=directory/f'{i:02d}.json'
        if receipt.exists():continue
        while time.time()<t:time.sleep(min(45,t-time.time()))
        if time.time()>=END:return
        snap=summarize();old=control();opts,reasons=decide(snap,old,i)
        save(OUT/'control.json',opts)
        save(receipt,{'index':i,'planned':times['times'][i-1],'snapshot':snap,'prior':old,'next':opts,
                      'reasons':reasons or ['hold settings at this checkpoint']})
    lock.close()
if __name__=='__main__':
    if '--check' in sys.argv:
        snap=summarize();print(schedule()['times']);print(decide(snap,control(),1))
    else:watch()
