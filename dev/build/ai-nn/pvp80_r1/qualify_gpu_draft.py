"""Matched CPU/GPU replay of real ranked public states. Include native legality and Python CPU time."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import time
import psutil

psutil.Process().cpu_affinity([20])
psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
import experiment as e
from build_fast_room import EXE
import gpu_draft as gpu

def replay(scenes,bundle,heads,scorer):
    env=dict(os.environ,PVZ_RANKED_FAST_HEADS=str(bundle),PVZ_TEST_ROOT=str(e.RELEASE))
    digest=hashlib.sha256()
    with subprocess.Popen([EXE],cwd=e.RELEASE,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as room:
        proc=psutil.Process(room.pid)
        def total_cpu():
            t=proc.cpu_times()
            return time.process_time(),t.user+t.system
        def ask(op,**kw):
            room.stdin.write(json.dumps(dict(op=op,**kw),ensure_ascii=False,separators=(',',':')).encode()+b'\n')
            room.stdin.flush();line=room.stdout.readline()
            if not line:raise RuntimeError(room.stderr.read().decode('utf8','replace')[-600:])
            out=json.loads(line)
            if isinstance(out,dict) and 'error' in out:raise RuntimeError(out['error'])
            return out
        try:
            start=time.perf_counter();py0,native0=total_cpu()
            for sc in scenes:
                st=ask('start',seed=sc['seed'],map=sc['map'],night=sc['night'],weather=sc['weather'])
                assert st['terrain']['terrain_hash']==sc['terrain_hash']
                for step in sc['draft_history']:
                    action=st['action']
                    opts=(ask('ranked_options',count=8,groups=[]) if scorer is None
                          else scorer.options(ask,bundle,heads,st,action,8,[]))
                    digest.update(json.dumps(opts['top'],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
                    st=ask('act',key=step['card'])
                assert st['history']==sc['draft_history'] and st['decks']==sc['decks'] and st['rules']==sc['rules']
            py1,native1=total_cpu()
            return dict(digest=digest.hexdigest(),wall_seconds=time.perf_counter()-start,
                        python_cpu=py1-py0,native_cpu=native1-native0,total_cpu=py1-py0+native1-native0)
        finally:room.stdin.close()

def main():
    assert e.sha(e.RELEASE/'PvZPvPNative.exe')==e.read(e.OUT/'build.json')['exe']
    assert e.sha(EXE)==e.read(gpu.DEST/'room/build.json')['exe']
    paths=[e.OUT/'models/starting-draft.json',e.OUT/'draft-branches/models/ranked-fast-heads.json',gpu.DEST/'models/ranked-fast-heads.json']
    e.games.prepare.VERSION=e.VERSION
    scenes=[]
    for i in (1,2,9,20,43,88):
        row=e.get(gpu.DEST/'receipts'/f'train-{i:03}-0-0.gz')
        assert row['admitted'] and row['split']=='train'
        scenes.append(row['opening'])
    scorer=gpu.DraftScorer()
    all_runs=[];sums={'cpu':0.,'gpu':0.};walls={'cpu':0.,'gpu':0.}
    for i,p in enumerate(paths):
        heads=e.games.prepare.load_heads(p)
        # Initialize resident model buffers before timing either steady-state backend.
        assert replay(scenes[:1],p,heads,None)['digest']==replay(scenes[:1],p,heads,scorer)['digest']
        for order in (('cpu','gpu'),('gpu','cpu')):
            tested={}
            for name in order:
                tested[name]=replay(scenes,p,heads,scorer if name=='gpu' else None)
                sums[name]+=tested[name]['total_cpu'];walls[name]+=tested[name]['wall_seconds']
            assert tested['cpu']['digest']==tested['gpu']['digest'],('ordered top eight differs',p,order)
            all_runs.append(dict(policy=e.sha(p),order=order,results=tested))
            print(e.timestamp(),p.parent.name,order,{k:round(v['total_cpu'],3) for k,v in tested.items()},flush=True)
    ratio=sums['cpu']/sums['gpu']
    report=dict(time=e.timestamp(),implementation=e.sha(Path(gpu.__file__)),native=e.sha(EXE),release=e.VERSION,
        compared_public_states=len(paths)*len(scenes)*30,distinct_scene_seeds=[s['seed'] for s in scenes],
        repeated_rankings_per_backend=2*len(paths)*len(scenes)*30,top_k=8,policies=[e.sha(p) for p in paths],
        modes='Matched forward and reverse order, one efficiency core, wall and CPU time include native legality, state advancement and caller.',
        cpu_seconds=sums,wall_seconds=walls,cpu_reduction_fraction=1-sums['gpu']/sums['cpu'],
        cpu_time_ratio=ratio,enabled=ratio>1.03 and walls['gpu']<=1.10*walls['cpu'],runs=all_runs,gpu=scorer.report())
    e.save(gpu.QUALIFIED,report)
    print('qualification',report['enabled'],'CPU ratio',ratio,'wall',walls,flush=True)

if __name__=='__main__':main()
