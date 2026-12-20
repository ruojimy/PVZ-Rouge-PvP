"""Fit and evaluate version-pinned seat policies through the production draft and combat interfaces."""
from build_runner import HERE, ROOT, OUT, BUILD, read, sha
import os
import sys
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
sys.path.insert(0,str(HERE.parent/'pvp79_joint'))
import joint_draft as draft_api
import joint_weights as weights
from joint_env import save, get, write_receipt, games, reward, timestamp, opposite
from run_games import result_at
from guard import usage, disk_reason
from concurrent.futures import ThreadPoolExecutor, as_completed
from tempfile import TemporaryDirectory
from collections import Counter
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import numpy as np

PINNED_RELEASE=OUT/'pinned-release.json'
DEFAULT_RELEASE_MANIFEST=PINNED_RELEASE if PINNED_RELEASE.exists() else ROOT/'dist/latest-native-release.json'
RELEASE_MANIFEST=read(Path(os.environ.get('PVP80_RELEASE_MANIFEST',DEFAULT_RELEASE_MANIFEST)))
VERSION=os.environ.get('PVP80_VERSION','1.6.0.80-typed.20261201-r1')
RUN_STORAGE_GIB=float(os.environ.get('PVP80_RUN_STORAGE_GIB','2'))
FREE_FLOOR_GIB=float(os.environ.get('PVP80_FREE_FLOOR_GIB','40'))
RELEASE=Path(RELEASE_MANIFEST['release'])
SHIPPED=RELEASE/'extract/data/pvp/ai/seat-policy-v1.json'
MODELS=OUT/'models'
WORK=OUT/'scratch'
REC=OUT/'receipts'
BIN=BUILD/'Release'
SIDES=('plant','zombie')
BASE=None
PROFILE=None
NATIVE_BUDGET=None

def disk():
    used=usage(OUT)
    free=shutil.disk_usage(OUT).free
    reserve=256*1024**2
    reason='run_storage_limit' if used>=RUN_STORAGE_GIB*2**30-reserve else ('disk_free_floor' if free<=FREE_FLOOR_GIB*2**30+reserve else '')
    if reason:raise RuntimeError((reason,used,free))
    return used,free

def save_retry(path,value):
    # two supervisors may prepare at the same moment (WinError 32 on the shared .part file)
    import random as _r, time
    for k in range(30):
        try:return save(path,value)
        except PermissionError:
            time.sleep(.2+_r.random())
            if path.exists() and read(path)==value:return
    return save(path,value)


def prepare():
    global BASE,PROFILE,NATIVE_BUDGET
    assert RELEASE_MANIFEST['version']==VERSION
    manifest=read(OUT/'build.json')
    assert RELEASE_MANIFEST['exe_sha256']==manifest['exe']==sha(RELEASE/'PvZPvPNative.exe')
    current=read(ROOT/'dist/latest-native-release.json')
    assert sha(current['target'])==current['exe_sha256']
    if current['version']==VERSION:assert current['exe_sha256']==manifest['exe']
    assert all(sha(BIN/(k+'.exe'))==v for k,v in manifest['binaries'].items())
    for folder in [MODELS,WORK,REC]:folder.mkdir(exist_ok=True)
    PROFILE=read(SHIPPED)
    previous=ROOT/'test_results/ai-joint-20261201'
    paths=dict(weights.STARTS)
    if PROFILE.get('revision')=='joint-draft-old-combat-20261201':
        paths['draft']=previous/'models/joint-draft.json'
    assert all(sha(p)==PROFILE['origin_sha256'][k] and read(p)==PROFILE[k] for k,p in paths.items())
    packaged_keys=read(RELEASE/'extract/data/pvp/ai/ranked-fast-heads.json')['keys']
    assert packaged_keys==PROFILE['draft']['keys']
    draft=deepcopy(PROFILE['draft'])
    draft['build']=VERSION
    base_path=MODELS/'starting-draft.json'
    if not (base_path.exists() and read(base_path)==draft):save_retry(base_path,draft)
    for module in [draft_api,weights,games]:
        module.VERSION=VERSION;module.RELEASE=RELEASE
    os.environ['PVP_USERDATA']=str(WORK/'isolated-user')
    os.environ['PVZ_TEST_ROOT']=str(RELEASE)
    games.prepare.VERSION=VERSION
    games.WORK=WORK;games.TOOLS=BIN
    limits_path=OUT/'reinforce-economy/runtime-limits.json'
    if '--worker' in sys.argv and limits_path.exists() and (limits:=read(limits_path)).get('explicit_native_budget'):
        if NATIVE_BUDGET is None:
            from native_budget import NativeBudget
            from build_fast_room import EXE
            programs=[BIN/(name+'.exe') for name in ('event_match','reference_match','native_cold_export','ranked_draft_room')]
            NATIVE_BUDGET=NativeBudget(limits,[*programs,EXE])
            games.native_run=NATIVE_BUDGET.run;games.native_popen=NATIVE_BUDGET.popen
    games.HEADS=games.prepare.load_heads(base_path)
    draft_api.ROOM=BIN/'ranked_draft_room.exe'
    weights.OUT=OUT;weights.BUNDLE=base_path
    BASE=(base_path,games.HEADS)
    plan=dict(version=VERSION,policy_revision=PROFILE['revision'],policy_sha256=sha(SHIPPED),
              starting_hashes={'draft':sha(base_path),**{k:sha(v) for k,v in weights.STARTS.items()}},
              decks='Native ranked 7/7, 30 public picks/bans, clear daytime Home. Paired terrain seeds and native admission.',
              fixed='12 per seat, 6 vs pure r22 and 6 vs shipped. Identical cold state: shipped combat vs pure r22 on the focal seat.',
              basis='16 fresh top8 training drafts, last hidden layer chosen versus native first contrasts',
              fit='One crossed 2x2 round, four Hadamard axes, two fresh seeds per axis/seat. Opponents pure r22 and shipped. Reward terminal wins, downweight timeouts.',
              blind='16 seeds per seat: shipped vs draft only vs combat only vs joint. Half versus pure r22, half shipped. Half greedy and half sampled top8 in each panel.',
              seed_starts=dict(fixed=180010000,basis=180030000,train=180050000,blind=180080000),reserve_stride=1000000,
              train_limit=600,eval_regular=600,eval_limit=1200,workers=2,cap_gib=2,free_floor_gib=40)
    if (OUT/'plan.json').exists():assert read(OUT/'plan.json')==plan
    else:save_retry(OUT/'plan.json',plan)
    setup_atlas()

def scenes(seed,bundles,builtin,style):
    errors=[]
    for offset in range(12):
        scs={}
        for name,(bundle,heads) in bundles.items():
            sc,err=draft_api.draft(seed+1000000*offset,bundle,heads,builtin,style)
            if err:
                errors.append([name,seed+1000000*offset,err]);break
            scs[name]=sc
        else:
            assert len({v['terrain_hash'] for v in scs.values()})==1
            return scs,errors
    raise ValueError((seed,errors))

def setup_atlas():
    marker=OUT/'atlas.json'
    if not marker.exists():
        sc=scenes(180000001,{'base':BASE},[],'greedy')[0]['base']
        with TemporaryDirectory(dir=WORK) as d:
            p=Path(d);save(p/'opening.json',sc)
            cmd=[BIN/'native_cold_export.exe',p/'opening.json',p/'cold.json','--draw-only',p/'draw.json']
            h=json.loads(subprocess.check_output(cmd,cwd=RELEASE).splitlines()[-1])['atlas_sha256']
            path=games.TRANSFER/'atlas.bin'
            if sha(path)!=h:
                path=OUT/'atlas.bin'
                subprocess.run([*cmd[:3],path],cwd=RELEASE,check=True,capture_output=True)
            assert sha(path)==h
            save(marker,dict(path=str(path),sha256=h))
    item=read(marker)
    games.ATLAS=Path(item['path']);games.ATLAS_HASH=item['sha256']
    assert sha(games.ATLAS)==games.ATLAS_HASH

def game(p,sc,policy,pure,limit,reference=False,expected_revision=None):
    disk()
    dest=p/'out.jsonl'
    exe='reference_match' if reference else 'event_match'
    cmd=[BIN/(exe+'.exe'),'--corpus',p,'--id','000','--out',dest,'--no-records','--digest-every','0','--limit-seconds',str(limit),'--control-hz','15']
    env=dict(os.environ,PVZ_AI_POLICY=str(policy),PVZ_STUDY_PURE_R22=pure)
    proc=games.native_run(cmd,cwd=RELEASE,env=env,capture_output=True,timeout=1500)
    if proc.returncode:raise RuntimeError((sc['seed'],proc.returncode,proc.stderr.decode('utf8','replace')[-600:]))
    h,f=map(json.loads,dest.read_bytes().splitlines())
    if os.environ.get('PVP80_DELETE_SCRATCH','0')=='1':dest.unlink()
    assert (h['decks'],h['bans'],h['seed'])==(sc['decks'],sc['bans'],sc['seed']) and not f['ai_error']
    if reference:return f['log_sha256']
    revision=expected_revision if expected_revision is not None else read(policy)['revision']
    assert h['rules']==sc['rules'] and h['revision']==revision
    assert not any(s in f['decisions'] for s in SIDES if pure in ('both',s))
    return dict(regular=result_at(f['regular']),extended=result_at(f),end=f['time'],hp=f['hp'],digest=f['log_sha256'],
                deploy=f['deploy'],groups=f['groups'],decisions=f['decisions'],revision=h['revision'],pure=pure)

def checkpoint(label,fn):
    dest=REC/(label+'.gz')
    if dest.exists():
        data=get(dest);assert data['label']==label
        return data
    with TemporaryDirectory(dir=WORK,prefix='params-') as folder:
        disk();data=fn(Path(folder))
    data['label']=label;write_receipt(dest,data)
    return data

def parallel(jobs,fn,phase):
    with ThreadPoolExecutor(2) as pool:
        futures=[pool.submit(fn,*j) for j in jobs]
        rows=[]
        for i,f in enumerate(as_completed(futures),1):
            rows.append(f.result())
            if i%4==0 or i==len(futures):print(timestamp(),phase,i,'/',len(futures),flush=True)
    return sorted(rows,key=lambda r:r['label'])

def env_for(side,i):
    pure=i%4<2
    return ([opposite(side)] if pure else []),('greedy' if i%2==0 else 'top8'),(opposite(side) if pure else '')

def fixed(side,i):
    def run(_):
        builtin,style,foe=env_for(side,i)
        scs,rej=scenes(180010000+SIDES.index(side)*100+i,{'base':BASE},builtin,style);sc=scs['base']
        with games.corpus(sc) as p:
            shipped=game(p,sc,SHIPPED,foe,1200)
            pure=game(p,sc,SHIPPED,'both' if foe else side,1200)
            digest=None
            if not foe and i==2:
                digest=game(p,sc,SHIPPED,'',1200,reference=True)
                assert digest==shipped['digest'],('shipping mismatch',side,i,digest,shipped['digest'])
        return dict(side=side,style=style,foe=foe,opening=sc,rejected=rej,reference=digest,results={'shipped':shipped,'r22':pure})
    return checkpoint(f'fixed-{side}-{i:02}',run)

def child():
    prepare()
    parallel([(s,i) for s in SIDES for i in range(12)],fixed,'fixed')
    from fit import finish
    finish()

if __name__=='__main__':
    # Import by module name so training and the worker share a single configured environment.
    import experiment
    if sys.stdin.buffer.read(1)==b'G':experiment.child()
