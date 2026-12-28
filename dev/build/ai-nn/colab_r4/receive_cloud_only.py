"""Receive only signed-off JSON artifacts, never import code or tensor checkpoints from Drive."""
import hashlib,json,zipfile,sys,time,shutil,os
from datetime import datetime
from pathlib import Path
def read(p):return json.loads(p.read_text('utf-8'))
def sha(data):return hashlib.sha256(data).hexdigest()
def save(p,value):
    tmp=p.with_suffix(p.suffix+'.part')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),'utf-8')
    tmp.replace(p)
def now():return datetime.now().astimezone().isoformat(timespec='seconds')
run=Path(sys.argv[1]).resolve()
assert (run/'LOCAL-HOLD.json').is_file()
rnd=run/'round03'
root=Path(r'G:\我的云端硬盘\PVZ_Rouge_AI_Sync\pvp83-r3')/'inbox'/run.name/rnd.name
plan=read(rnd/'cloud-only-plan-v2.json')
spec=plan['batch']
assert spec==read(rnd/'published.json')
base=read(run/'round01/input/payload/base.json')
dest=rnd/'received'
dest.mkdir(exist_ok=True)
def verify_job(job,access):
    data={key:access(key) for key in ('candidate-draft.json','report.json','DONE')}
    model,report,done=[json.loads(data[k]) for k in ('candidate-draft.json','report.json','DONE')]
    assert report['input_sha256']==done['input_sha256']==spec['manifest_sha256']
    assert done['candidate_sha256']==sha(data['candidate-draft.json']) and done['report_sha256']==sha(data['report.json'])
    cfg=report['config']
    assert cfg['id']==job and cfg['plant_only'] and report['device']=='cuda'
    assert done['config_sha256']==sha(json.dumps(cfg,sort_keys=True,separators=(',',':')).encode())
    assert model['keys']==base['keys'] and model['zombie']==base['zombie']
    assert 0<=report['head']['plant']['export_max_abs_diff']<=.0001
    folder=dest/'jobs'/job
    folder.mkdir(parents=True,exist_ok=True)
    for name,payload in data.items():
        f=folder/name
        if f.exists() and f.read_bytes()!=payload:raise ValueError('Conflicting output '+job)
        if not f.exists():
            tmp=f.with_suffix(f.suffix+'.part')
            tmp.write_bytes(payload);tmp.replace(f)
    return {'candidate':done['candidate_sha256'],'seed':cfg['seed'],'public':report['head']['plant']['public_diagnostic']}
def receive():
    claim=read(root/'claimed.json') if (root/'claimed.json').exists() else None
    if claim:
        assert claim['input_sha256']==spec['bundle_sha256'] and claim['gpu']=='NVIDIA L4'
    state=dict(time=now(),local_training=False,claim=claim,deadline=spec['deadline'],verified=[],complete=False)
    for log in ('partial-train.log','failed-train.log'):
        if (root/log).is_file():shutil.copyfile(root/log,rnd/log)
    if not (root/'result.json').exists() or not (root/'result.zip').exists():
        for job in spec['jobs']:
            folder=root/'checkpoints/jobs'/job
            if not (folder/'DONE').exists():continue
            verify_job(job,lambda key:(folder/key).read_bytes())
            state['verified'].append(job)
        return state
    marker=read(root/'result.json')
    assert marker['input_sha256']==spec['bundle_sha256']
    archive=rnd/'l4-heads.zip'
    if not archive.exists():
        tmp=rnd/'l4-heads.pending'
        shutil.copyfile(root/'result.zip',tmp)
        assert sha(tmp.read_bytes())==marker['sha256']
        tmp.replace(archive)
    assert sha(archive.read_bytes())==marker['sha256']
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist())==len(set(z.namelist())) and all(f.file_size<30_000_000 for f in z.infolist())
        rc=json.loads(z.read('run-receipt.json'))
        proc=json.loads(z.read('process-receipt.json'))
        assert rc['gpu']==proc['gpu']=='NVIDIA L4' and rc['device']=='cuda' and rc['mode']=='batch'
        assert proc['input_sha256']==spec['bundle_sha256'] and proc['returncode']==0
        assert rc['manifest_sha256']==spec['manifest_sha256'] and rc['games']==spec['games']
        assert rc['jobs_requested']==spec['jobs'] and sorted(rc['jobs_complete'])==sorted(spec['jobs'])
        info={job:verify_job(job,lambda key:z.read(f'jobs/{job}/{key}')) for job in spec['jobs']}
        for key in ('train.log','run-receipt.json','process-receipt.json'):(dest/key).write_bytes(z.read(key))
    save(rnd/'cloud-verified.json',dict(verified_at=now(),archive_sha256=marker['sha256'],receipt=rc,details=info,native_evaluated=False))
    state.update(complete=True,verified=list(info))
    return state
limit=min(datetime.fromisoformat(spec['deadline']).timestamp(),time.time()+3900)
while True:
    try:
        s=receive()
        save(rnd/'receive-status.json',s)
        print(now(),len(s['verified']),s['complete'],flush=True)
        if s['complete']:break
    except Exception as e:
        import traceback
        traceback.print_exc()
        if '--watch' not in sys.argv:raise
    if '--watch' not in sys.argv or time.time()>limit:break
    time.sleep(75)
