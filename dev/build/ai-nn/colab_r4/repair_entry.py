"""Reissue the pinned cloud controller only. Verify queue logic and reconstructed payload without training."""
from pathlib import Path
from datetime import datetime
import sys,json,hashlib,zipfile,ast,time
from drive_batch import copy_verified, read_json as read, write_json as save,sha256
run=Path(sys.argv[1]).resolve()
rnd=run/'round03'
root=Path(r'G:\我的云端硬盘\PVZ_Rouge_AI_Sync\pvp83-r3')
out=root/'outbox'/run.name
assert not (root/'inbox'/run.name/'round03/result.json').exists()
spec=read(rnd/'published.json')
assert spec==read(out/'round03/ready.json')
assert sha256(rnd/'delta.zip')==spec['transfer_sha256']
m=read(rnd/'changes/manifest.json')
jobs=['P3_r4_focus_st5','P4_r4_unused_slots','P5_r4_functional_coverage','P6_r4_targeted']
jobs += [j+'_'+s for s in ('b','c') for j in jobs[1:]]
assert jobs==spec['jobs'] and len(set(jobs))==10
with zipfile.ZipFile(run/'round01/input/bundle.zip') as base,zipfile.ZipFile(rnd/'delta.zip') as patch:
    assert hashlib.sha256(patch.read('manifest.json')).hexdigest()==spec['manifest_sha256']
    for key,expected in m['files'].items():
        source=patch if key in patch.namelist() else base
        assert hashlib.sha256(source.read(key)).hexdigest()==expected
    code=patch.read('trainer_v2.py').decode('utf8')
    control={}
    for func in ast.parse(code).body:
        if isinstance(func,ast.FunctionDef) and func.name in ('job_config','configs'):
            exec(compile(ast.Module(body=[func],type_ignores=[]),'config','exec'),control)
            if func.name=='configs' and not 'original_configs' in control:control['original_configs']=control['configs']
    assert [x['id'] for x in control['configs']()]==jobs
source=(Path(__file__).parent/'drive_l4_worker.py').read_text('utf8')
cond='if not jobs or any(not re.fullmatch(r"P[45]_r4_[a-z_]+", job) for job in jobs):'
assert cond in source
source=source.replace(cond,'if jobs != '+repr(jobs)+':')
source=source.replace('    finally:\n        try:\n            drive.flush_and_unmount()',"""    except Exception as e:
        print('CLOUD ERROR',repr(e),flush=True)
        time.sleep(4)
        raise
    finally:
        try:
            drive.flush_and_unmount()""")
source+='\nAPPROVED='+repr({'round03':spec})+'\nrun('+repr(run.name)+', seconds=1800)\n'
compile(source,'worker','exec')
context={'outbox':out,'inbox':root/'inbox'/run.name,'APPROVED':{'round03':spec},'failed':{},'json':json}
from textwrap import dedent
chunk=dedent(source[source.index('            pending = ['):source.index('            result=inbox/source.name')])
exec('for _ in range(1):\n'+'\n'.join('    '+line for line in chunk.splitlines()),context)
assert context['jobs']==jobs
sha=hashlib.sha256(source.encode()).hexdigest()
name='worker-'+sha[:12]+'.py'
(run/name).write_bytes(source.encode())
copy_verified(run/name,out/name,sha)
entry=(run/'colab-entry.py.txt').read_text('utf8').replace('WORKER_FILENAME',name).replace('EXPECTED_HASH',sha)
(rnd/'entry-v2.py.txt').write_text(entry,encoding='utf8')
save(rnd/'cloud-only-plan-v2.json',dict(worker=name,sha256=sha,batch=spec,local_fallback=False,checked_files=len(m['files']),preflight=True))
print(name,sha,len(m['files']),len(jobs),'preflight OK')
