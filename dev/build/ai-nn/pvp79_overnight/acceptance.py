"""One-time final holdout for the frozen research selections; never feeds the learner."""
from common import *
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import shutil
import time
import subprocess
import games
import guard
from worker import score,put_gz,get_gz

DEST=OUT/'acceptance'
def work():
    games.initialize()
    scratch=DEST/'scratch';scratch.mkdir(exist_ok=True);games.WORK=scratch
    st=read(OUT/'state.json'); latest=read(OUT/'latest.json')
    chosen={}
    for s,m in st['champions'].items():
        chosen[s]=DEST/(s+'.json') if m else None
        if m:save(chosen[s],m)
    save(DEST/'freeze.json',{'time':timestamp(),'wave':st['wave'],'last_fit':latest['wave'],'sha256':{s:games.sha(p) if p else 'r22' for s,p in chosen.items()}})
    excluded=set();labels={}
    for f in (OUT/'drafts').glob('*.json.gz'):
        for sc in get_gz(f):excluded.update(games.signatures(sc))
    for i,group in enumerate(('a','b')):
        opened=[]
        for j in range(320):
            sc=games.pick(98100000+i*100000+j*32,False,Counter(),excluded)
            if sc:
                opened.append(sc);excluded.update(games.signatures(sc))
            if len(opened)==16:break
        assert len(opened)==16
        put_gz(OUT/'drafts'/('0000-acceptance-'+group+'.json.gz'),opened);labels[group]=opened
    def one(sc):
        with games.corpus(sc) as p:
            res={}
            for s in ('plant','zombie'):
                base=games.match(p,sc,s);g=games.match(p,sc,s,model=chosen[s]) if chosen[s] else base
                res[s]={'base':games.compact(base),'selected':games.compact(g)}
            assert res['plant']['base']['digest']==res['zombie']['base']['digest']
            return {'seed':sc['seed'],'sides':res}
    together=[];by={}
    for group,opens in labels.items():
        with ThreadPoolExecutor(6) as pool:batch=list(pool.map(one,opens))
        put_gz(DEST/(group+'.json.gz'),batch);together+=batch;by[group]=batch
    by['all']=together
    snow={}
    for label in ('blind-b-002','blind-b-007'):
        sc=read(TRANSFER/'openings'/label/'opening.json')
        with games.corpus(sc) as p:
            snow[label]={k:games.compact(games.match(p,sc,'zombie',model=m,probe=True)) for k,m in [('base',None),('selected',chosen['zombie'])]}
    save(DEST/'results.json',{'time':timestamp(),'wave':st['wave'],'scores':{k:{s:{policy:score(rows,s,policy)
        for policy in ('base','selected')} for s in ('plant','zombie')} for k,rows in by.items()},'snow_pair':snow})
def supervise():
    DEST.mkdir(exist_ok=True);start=datetime(2026,12,1,9,20,tzinfo=TZ).timestamp()
    while time.time()<start:time.sleep(min(45,max(.01,start-time.time())))
    if time.time()>=END or guard.disk_reason(guard.usage(OUT),shutil.disk_usage(OUT).free):return
    with (DEST/'worker.log').open('wb') as log:
        h,p=guard.new_job([sys.executable,'-X','utf8',str(HERE/'acceptance.py'),'--child'],log)
        try:
            while p.poll() is None and time.time()<END and not guard.disk_reason(guard.usage(OUT),shutil.disk_usage(OUT).free):
                time.sleep(max(0,min(5,END-time.time())))
        finally:
            guard.finish_tree(h,p)
            scratch=DEST/'scratch'
            if scratch.resolve()==DEST.resolve()/'scratch' and scratch.exists():shutil.rmtree(scratch)
if __name__=='__main__':
    if '--child' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':work()
    else:supervise()
