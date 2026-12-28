"""Round-scoped incremental uploads, transfer leases and digest-verified return."""
from pathlib import Path
from datetime import datetime
import sys, time, os, zipfile
from drive_batch import read_json as read, write_json as save, sha256, copy_verified, accept_batch
rnd=Path(sys.argv[1]).resolve()
run=rnd.parent
root=Path(r'G:\我的云端硬盘\PVZ_Rouge_AI_Sync\pvp83-r3')
if not root.is_dir():raise FileNotFoundError('private Drive not mounted')
out=root/'outbox'/run.name/rnd.name
inbox=root/'inbox'/run.name/rnd.name
out.mkdir(parents=True,exist_ok=True)
ready=read(rnd/'cloud-ready.json')
lease=rnd/'cloud-transfer-lease.json'
plan=read(run/'plan.json')
if (rnd/'local-fallback-queued.json').exists():
    if (out/'ready.json').exists():(out/'ready.json').replace(out/'local-claim.json')
    save(rnd/'retired.json',{'time':time.time()})
    sys.exit(0)
if not (rnd/'published.json').exists() or not (out/'ready.json').exists() or not (out/'bundle.zip').exists():
    src=Path(ready['input'])
    if sha256(src)!=ready['bundle_sha256']:raise ValueError('modified source')
    base=None
    if rnd.name!='round01':
        first=run/'round01'
        base=read(first/'cloud-ready.json')['bundle_sha256']
        prior=read(first/'input/payload/manifest.json')['files']
        current=read(rnd/'input/payload/manifest.json')['files']
        delta=rnd/'delta.zip'
        with zipfile.ZipFile(src) as z,zipfile.ZipFile(delta,'w',zipfile.ZIP_DEFLATED) as dz:
            for name in z.namelist():
                if name=='manifest.json' or prior.get(name)!=current.get(name):dz.writestr(z.getinfo(name),z.read(name))
        src=delta
    spec={k:ready[k] for k in ('bundle_sha256','manifest_sha256','games')}
    spec.update(transfer_sha256=sha256(src),base=base,jobs=ready['cloud_jobs'],deadline=plan['deadline'],bytes=src.stat().st_size)
    copy_verified(src,out/'bundle.zip',spec['transfer_sha256'])
    if (out/'ready.json').is_file() and read(out/'ready.json')!=spec:raise ValueError('conflicting published freeze')
    save(out/'ready.json',spec)
    save(rnd/'published.json',spec)
marker,archive=inbox/'result.json',inbox/'result.zip'
claim=inbox/'claimed.json'
if claim.exists():
    info=read(claim)
    if info.get('input_sha256')==ready['bundle_sha256'] and info.get('gpu')=='NVIDIA L4':
        t=info['time']
        if -30<=time.time()-t<=240:
            expires=min(t+300,info['end']+90,datetime.fromisoformat(plan['deadline']).timestamp())
            save(lease,{'stage':True,'verified_device':info['gpu'],'last_seen':t,'expires':datetime.fromtimestamp(expires).astimezone().isoformat()})
if marker.exists() and archive.exists():
    m=read(marker)
    if m['input_sha256']!=ready['bundle_sha256'] or m['sha256']!=sha256(archive):raise ValueError('unverified cloud output')
    control=rnd/'heads-control/run-receipt.json'
    if control.exists() and read(control)['jobs_complete']==['P3_r4_focus_st5']:
        accept_batch(rnd,archive,m['sha256'])
    elif time.time()<marker.stat().st_mtime+3000:
        save(lease,{'stage':True,'expires':datetime.fromtimestamp(marker.stat().st_mtime+3000).astimezone().isoformat()})
