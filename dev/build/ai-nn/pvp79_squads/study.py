import sys
from pathlib import Path
SRC=Path(__file__).resolve().parent
sys.path.insert(0,str(SRC.parent/'pvp79_paired'))
from setup_study import OUT as OLD, MODELS, NIGHT, ROOT, PIN, PREV, VERSION, RELEASE, TRANSFER, gzread, gzsave, sha, read, save, usage,disk_reason
import games
import os,json,subprocess,shutil,gzip,zlib,time
from common import timestamp
from run_games import result_at
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter

OUT=ROOT/'test_results/ai-squads-nonsled-20261201'
WORK=OUT/'scratch'
BUILD=OUT/'build'
BINARY=BUILD/'Release/event_match.exe'
SLED='zombie:雪橇车小队'
def save(path,obj):
    tmp=path.with_suffix(path.suffix+'.part')
    with tmp.open('wb') as stream:
        stream.write(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode('utf8'))
        stream.flush();os.fsync(stream.fileno())
    os.replace(tmp,path)
def initialize():
    games.initialize();games.WORK=WORK
    assert read(ROOT/'dist/latest-native-release.json')['version']==VERSION
def disk():
    n=usage(OUT);f=shutil.disk_usage(OUT).free
    reason=disk_reason(n,f)
    if reason:raise RuntimeError((reason,n,f))
    return n,f
def native(p,sc,cf,bin=None,limit=1200,tele=False):
    disk();cfg=p/'cfg.json';out=p/'game.jsonl';save(cfg,cf)
    cmd=[bin or BINARY,'--corpus',p,'--id','000','--out',out,'--no-records','--digest-every','0','--limit-seconds',str(limit),'--control-hz','15']
    if tele:cmd+=['--telemetry']
    proc=subprocess.run(cmd,cwd=RELEASE,env={**os.environ,'PVZ_BRANCH_CONFIG':str(cfg)},capture_output=True,timeout=1200)
    if proc.returncode:raise RuntimeError((sc['seed'],proc.stderr.decode('utf8','replace')[-800:]))
    h,f=map(json.loads,out.read_bytes().splitlines());out.unlink()
    assert (h['decks'],h['seed'],h['rules'],h['bans'])==(sc['decks'],sc['seed'],sc['rules'],sc['bans']) and not f['ai_error']
    return f
def compact(f):
    return dict(regular=result_at(f['regular']),extended=result_at(f),digest=f['log_sha256'],end=f['time'],
        deploy=dict(Counter(x['side'] for x in f['deployments'])),hp=f['hp'])
def stage(name,scenes,fn,lanes=8):
    def one(sc):
        dest=OUT/'receipts'/(name+'-'+str(sc['seed'])+'.gz')
        if dest.exists():
            try:
                cached=gzread(dest)
                if cached['seed']!=sc['seed'] or 'data' not in cached:raise ValueError('receipt mismatch')
                return
            except (OSError,EOFError,ValueError,KeyError,zlib.error):
                dest.rename(dest.with_suffix('.'+str(time.time_ns())+'.corrupt'))
        with games.corpus(sc) as p:r=fn(p,sc)
        payload=json.dumps({'seed':sc['seed'],'data':r},ensure_ascii=False,separators=(',',':')).encode()
        tmp=dest.with_suffix('.part')
        with tmp.open('wb') as fp:
            fp.write(gzip.compress(payload,compresslevel=3))
            fp.flush();os.fsync(fp.fileno())
        if gzip.decompress(tmp.read_bytes())!=payload:raise OSError('receipt readback mismatch')
        os.replace(tmp,dest)
    with ThreadPoolExecutor(min(2,lanes)) as pool:
        tasks=[pool.submit(one,sc) for sc in scenes]
        for i,f in enumerate(as_completed(tasks),1):
            f.result()
            if i%16==0 or i==len(tasks):print(timestamp(),name,i,len(tasks),flush=True)

