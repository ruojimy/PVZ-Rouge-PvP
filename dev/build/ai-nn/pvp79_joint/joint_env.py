import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
import sys,json,gzip,shutil,hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
SRC=Path(__file__).resolve().parent
sys.path.insert(0,str(SRC.parent/'pvp79_squads'))
import study
from study import ROOT,OLD,MODELS,PIN,RELEASE,TRANSFER,VERSION,BINARY,games,save,read,sha,usage,disk_reason,timestamp
from learn import choose
import numpy as np
PREVIOUS=study.OUT
OUT=ROOT/'test_results/ai-joint-20261201'
WORK=OUT/'scratch'
REC=OUT/'receipts'
SIDES=('plant','zombie')
BUNDLE=RELEASE/'extract/data/pvp/ai/ranked-fast-heads.json'
STARTS={'plant':MODELS/'plant-final.json','spawn':PREVIOUS/'spawn.json','flags':PREVIOUS/'flags.json'}
CARDS=['zombie:黑路障僵尸','zombie:路灯花僵尸','zombie:盾卫僵尸','zombie:钩索僵尸']
ROOM=PIN/'b/Release/ranked_draft_room.exe'
def disk():
    n=usage(OUT);f=shutil.disk_usage(OUT).free
    if msg:=disk_reason(n,f):raise RuntimeError((msg,n,f))
    return n,f
def initialize():
    study.initialize();games.WORK=WORK;study.disk=disk
    manifest=read(TRANSFER/'build.json')
    assert sha(ROOM)==manifest['binaries']['ranked_draft_room'] and sha(BUNDLE)==manifest['draft_sha256']
    assert sha(BINARY)==read(PREVIOUS/'fit.json')['runner']
    assert all(sha(STARTS[k])==read(PREVIOUS/'fit.json')[k] for k in ['spawn','flags'])
    assert sha(STARTS['plant'])==read(OLD/'build.json')['frozen']['plant-final']
    assert sha(RELEASE/'PvZPvPNative.exe')==manifest['exe_sha256']
def write_receipt(path,data):
    b=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
    temp=path.with_suffix('.part')
    with temp.open('wb') as f:
        f.write(gzip.compress(b,compresslevel=3));f.flush();os.fsync(f.fileno())
    assert gzip.decompress(temp.read_bytes())==b
    os.replace(temp,path)
def get(path):
    return json.loads(gzip.decompress(path.read_bytes()))
def opposite(side):return 'zombie' if side=='plant' else 'plant'
def run_game(p,sc,plant,zombie,limit):
    pc={'side':'plant','start':(10,15,30,55)[sc['seed']%4],'path':[]}
    if plant:pc['model']=str(plant)
    card=next((c for c in sc['decks']['zombie'] if c in CARDS),'')
    zc={'side':'zombie','start':34,'path':[]}
    if zombie:
        pc['squad_model']=str(zombie['flags'])
        if card:zc.update(target_card=card,require_immediate=True,model=str(zombie['spawn']))
    pc['opponent']=zc
    f=study.native(p,sc,pc,limit=limit);out=study.compact(f);sq=f['squads']
    assert sq['verified']==sq['splits']
    for side,cfg in [('plant',pc),('zombie',zc)]:
        ev=f['study'][side]['events']
        w=read(Path(cfg['model'])) if cfg.get('model') else None
        assert all(e['choice']==(choose(w,e) if w else 0) for e in ev)
        for a in f['study'][side]['activity']:
            if a['error']:
                from run_games import SPAWN_VETO
                assert a['error'] in SPAWN_VETO
            else:assert any(d['side']==side and d['card']==a['command']['card'] and abs(d['tick']-round(a['t']*30))<=1 for d in f['deployments'])
        out[side+'_decisions']=[[e['tick'],e['choice'],e['status']] for e in ev]
    out.update(flag_splits=sq['verified'],flag_checks=sq['checks'],focused_card=card)
    return out
def reward(result,side):
    winner=result['regular']
    if winner==side:return 1.+.10*(1-min(600,result['end'])/600.)
    if winner==opposite(side):return -1.
    if winner=='D':return -.35
    assert winner=='T'
    return -.55+.04*float(np.clip((result['hp'][side]-result['hp'][opposite(side)])/40.,-1,1))

