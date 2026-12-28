"""Read-only recovery of approved training rows, then freeze one GPU-only batch. No local training, no native games."""
import sys,os,hashlib,json,gzip,zipfile,time,shutil
from pathlib import Path
from datetime import datetime
os.environ['OPENBLAS_NUM_THREADS']='1'
from corpus import read_json as read, write_json as save, sha256, validate_row
from drive_batch import copy_verified
here=Path(__file__).resolve().parent
run=Path(sys.argv[1]).resolve()
study=run.parent.parent
assert (run/'LOCAL-HOLD.json').exists()
root=Path(r'G:\我的云端硬盘\PVZ_Rouge_AI_Sync\pvp83-r3')
assert root.is_dir()
rnd=run/'round03'
rnd.mkdir(exist_ok=True)
assert not (rnd/'published.json').exists()
plan=read(run/'plan.json')
assert datetime.fromisoformat(plan['deadline']).timestamp()>time.time()+600
orig=run/'round01/input/payload'
manifest=read(orig/'manifest.json')
assert sha256(orig/'manifest.json')=='6ae08a027c94231cd105f071cabbc0b504dea03cbe13fb5ac98a03b65844b66d'
base=read(orig/'base.json')
original=run/'round01/input/bundle.zip'
assert sha256(original)=='f04b987f4344224ba739e0d0996dbb04f7301602a5479bf8df58079f6e460cae'
for key in manifest['files']:
    assert sha256(orig/key)==manifest['files'][key],key
ids={k:i for i,k in enumerate(base['keys'])}
owner=[('plant','zombie').index(k) for k in base['sides']]
sealed=set(read(study/'sealed-seeds.json')['seeds'])
seen=set()
for name in manifest['shards']:
    with gzip.open(orig/name,'rt',encoding='utf8') as f:
        for line in f:
            seed=json.loads(line)['seed']
            assert seed not in sealed and seed not in seen
            seen.add(seed)
    time.sleep(.02)
assert len(seen)==manifest['games']
count=len(seen)
valid=dup=0
invalid=[]
payload=rnd/'changes'
payload.mkdir(exist_ok=True)
extra=payload/'after-first-freeze-r4.jsonl.gz'
with gzip.open(extra,'wt',compresslevel=1,encoding='utf8') as g:
    for path in sorted((study/'receipts').glob(plan['collection_prefix']+'-b*/*.json')):
        try:
            row=read(path)
            assert row['source_version']=='pvp83-r4' and row['source_run']==path.parent.name and row['sample_kind']=='collect'
            assert row['sampler_version']=='r4-functional-lineup-v4' and row['split_role']=='train'
            assert row['seed'] not in sealed and set(row['game']['deployments'])=={'plant','zombie'}
            validate_row(row,ids,owner,('pvp83-r3','pvp83-r4'))
            if row['seed'] in seen:
                dup+=1
                continue
            g.write(json.dumps(row,separators=(',',':'),ensure_ascii=False)+'\n')
            valid+=1
            seen.add(row['seed'])
        except Exception as e:
            invalid.append([str(path.relative_to(study)),str(e)[:150]])
        if valid%40==0:time.sleep(.06)
save(rnd/'recovery.json',dict(prior=count,valid_new=valid,excluded_overlap=dup,damaged_or_rejected=invalid,total=len(seen)))
print('validated',count,valid,dup,len(invalid),flush=True)
assert valid>=750
code=(here/'trainer_v2.py').read_text('utf8')
probe=(here/'replicate.py').read_text('utf8')
native=(here/'verify_and_collect_r4.py').read_text('utf8')
roles=native[native.index('CONTINUOUS_ATTACKS ='):native.index('def structured_plant_pick')].replace('SUPPORT','DRAFT_SUPPORT')
wrapper=probe[probe.index('base_adjust='):probe.index('tr.configs=paired')]
extra_code='''
import sys
tr=sys.modules[__name__]
base_fit=fit_head
original_configs=configs
def configs():
    all_jobs=[]
    for j in original_configs():
        if j['id'].startswith(('P3_','P4_','P5_')):
            all_jobs.append(j)
    all_jobs.append(dict(all_jobs[-1],id='P6_r4_targeted',targeted_v1=True))
    for letter,seed in [('b',83261222),('c',83261223)]:
        for j in all_jobs[1:4]:
            all_jobs.append(dict(j,id=j['id']+'_'+letter,seed=seed))
    return all_jobs
'''
code=code[:code.index('if __name__ == "__main__":')]+roles+extra_code+wrapper+'\nmain()\n'
compile(code,'trainer_v2.py','exec')
(payload/'trainer_v2.py').write_text(code,encoding='utf8',newline='\n')
manifest['shards'].append(extra.name)
manifest.update(games=len(seen),sealed_seeds=sorted(sealed),source_games={'pvp83-r4':len(seen)})
for fn in ('trainer_v2.py',extra.name):manifest['files'][fn]=sha256(payload/fn)
save(payload/'manifest.json',manifest)
delta=rnd/'delta.zip'
with zipfile.ZipFile(delta,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
    for fn in ('trainer_v2.py',extra.name,'manifest.json'):z.write(payload/fn,fn)
with zipfile.ZipFile(delta) as z: assert z.testzip() is None
jobs=['P3_r4_focus_st5','P4_r4_unused_slots','P5_r4_functional_coverage','P6_r4_targeted']
jobs += [j+'_'+s for s in ('b','c') for j in jobs[1:]]
spec=dict(bundle_sha256=sha256(delta),transfer_sha256=sha256(delta),manifest_sha256=sha256(payload/'manifest.json'),
          games=len(seen),base=sha256(original),jobs=jobs,deadline=plan['deadline'],bytes=delta.stat().st_size)
worker=(here/'drive_l4_worker.py').read_text('utf8').replace('if not jobs or any(not re.fullmatch(r"P[45]_r4_[a-z_]+", job) for job in jobs):','if jobs != '+repr(jobs)+':')
worker+='\nAPPROVED='+repr({'round03':spec})+'\nrun('+repr(run.name)+', seconds=1800)\n'
compile(worker,'worker','exec')
digest=hashlib.sha256(worker.encode()).hexdigest()
name='worker-'+digest[:12]+'.py'
(run/name).write_bytes(worker.encode())
entry=(run/'colab-entry.py.txt').read_text('utf8').replace('WORKER_FILENAME',name).replace('EXPECTED_HASH',digest)
compile(entry,'entry','exec')
(rnd/'entry.py.txt').write_text(entry,encoding='utf8')
save(rnd/'cloud-only-plan.json',dict(worker=name,sha256=digest,batch=spec,local_fallback=False))
drive=root/'outbox'/run.name
assert (drive/'round01/bundle.zip').stat().st_size==original.stat().st_size
assert not (drive/rnd.name/'ready.json').exists()
copy_verified(delta,drive/rnd.name/'bundle.zip',spec['transfer_sha256'])
copy_verified(run/name,drive/name,digest)
save(drive/rnd.name/'ready.json',spec)
save(rnd/'published.json',spec)
print(name,digest,spec['bytes'],len(jobs),flush=True)
