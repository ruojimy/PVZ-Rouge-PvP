"""Verify the cloud teacher artifact and enqueue strictly teacher-backed local heads."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import zipfile
from datetime import datetime

ROOT=Path(__file__).resolve().parents[3]
R3=ROOT/'test_results/ai-pvp83-r3'

def digest(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def read(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def write(path,obj):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.part');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--round',type=Path,required=True);ap.add_argument('--archive',type=Path,required=True);ap.add_argument('--sha256',required=True);ap.add_argument('--jobs',nargs='+',required=True);ap.add_argument('--verify-jobs',nargs='*',default=[]);ap.add_argument('--seconds',type=int,default=3600);ap.add_argument('--queue-id',required=True);a=ap.parse_args()
    rnd=a.round.resolve();run=rnd.parent
    studies=[R3.resolve(),(ROOT/'test_results/ai-pvp83-r4').resolve()]
    assert any(rnd.is_relative_to(study) for study in studies) and (run/'plan.json').exists()
    assert digest(a.archive)==a.sha256.lower(),'Cloud archive digest mismatch'
    bundle=read(rnd/'input/bundle-receipt.json');payload=rnd/'input/payload'
    sys.path.insert(0,str(payload));from trainer_v2 import configs,teacher_id
    wanted=set(a.jobs)|set(a.verify_jobs)
    selected=[dict(c,batch=1024,teacher_batch=2048,q_cap=0,precision='fp32') for c in configs() if c['id'] in wanted]
    assert len(selected)==len(wanted), 'Unknown requested configuration'
    expected={teacher_id(c):c for c in selected}
    staging=rnd/'cloud-return'; staging.mkdir(exist_ok=False)
    with zipfile.ZipFile(a.archive) as z:
        assert z.testzip() is None
        for member in z.infolist():
            p=PurePosixPath(member.filename)
            assert not p.is_absolute() and '..' not in p.parts and '\\' not in member.filename
            assert p.parts[0] in ('teachers','train.log','run-receipt.json','process-receipt.json')
        z.extractall(staging)
    proc=read(staging/'process-receipt.json');receipt=read(staging/'run-receipt.json')
    assert proc['input_sha256']==bundle['bundle_sha256'] and proc['returncode']==0
    assert receipt['manifest_sha256']==bundle['manifest_sha256'] and receipt['games']==bundle['games']
    assert receipt['mode']=='teachers' and 'L4' in receipt['gpu']
    complete={x['teacher']:x['checkpoint_sha256'] for x in receipt['teachers_complete']}
    heads=rnd/'heads';heads.mkdir(exist_ok=False);(heads/'teachers').mkdir()
    proofs={}
    for name,cfg in expected.items():
        assert name in complete, f'Teacher ensemble not complete: {name}'
        cp=staging/'teachers'/f'{name}.pt'; meta=staging/'teachers'/f'{name}.json'; info=read(meta)
        assert info['teacher']==name and info['input_sha256']==bundle['manifest_sha256']
        assert len(info['members'])==cfg['members'] and len(info['excluded_folds'])==cfg['members']
        assert teacher_id(info['config'])==name, 'Teacher config differs from requested job'
        assert digest(cp)==info['checkpoint_sha256']==complete[name], 'Teacher checkpoint digest mismatch'
        for x in (cp,meta): shutil.copyfile(x,heads/'teachers'/x.name)
        proofs[name]={'checkpoint_sha256':complete[name],'architecture':cfg['architecture'],'members':cfg['members'],'validation_r3':info['validation_r3']}
    shutil.copyfile(a.archive,rnd/'cloud-teachers.zip')
    proof={'time':datetime.now().astimezone().isoformat(),'manifest_sha256':bundle['manifest_sha256'],'games':bundle['games'],'cloud_archive_sha256':a.sha256,'cloud_gpu':receipt['gpu'],'cloud_seconds':receipt['elapsed_seconds'],'teachers':proofs,'head_jobs':a.jobs}
    write(rnd/'cloud-verified.json',proof)
    args=[str(payload/'trainer_v2.py'),'--input',str(payload),'--output',str(heads),'--mode','batch','--device','cuda','--batch','1024','--teacher-batch','2048','--q-cap','0','--require-teachers','--seconds',str(a.seconds),'--jobs',*a.jobs]
    # Packed decision caches and compact game rows reduce the host working set.
    # The independent supervisor still stops work at its critical-RAM floor.
    task={'id':a.queue_id,'min_ram':5.8,'argv':args};write(run/'queue'/f'{a.queue_id}.json',task)
    print(json.dumps(proof,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
