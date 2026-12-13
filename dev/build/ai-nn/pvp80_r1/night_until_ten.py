"""Single overnight run with a hard wall-clock deadline and resumable native ranked games."""
from collections import Counter, deque
import ctypes
from datetime import datetime
import json
import msvcrt
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from threading import Thread
import time
import psutil
import importlib
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'pvp83_unified'))
study=importlib.import_module(os.environ.get('PVP80_STUDY_MODULE','cpu_midrank'))
import experiment as e
from cpu_budget import cap_job, configure_job, query_rate
from guard import awake, checked, disk_reason, finish_tree, new_job, usage
from gpu_refine import Sensor

BASE=Path(os.environ.get('PVP80_RUN_DIR',study.STUDY/'night-20261202')).resolve()
DEADLINE=os.environ.get('PVP80_DEADLINE','2026-12-02T10:00:00+08:00')
END=datetime.fromisoformat(DEADLINE).timestamp()
SDK=Path(os.environ['ProgramFiles'])/'NVIDIA Corporation/FrameViewSDK/SDK/Public_Release'
HERE=Path(__file__).resolve()
CAPS=tuple(float(x) for x in os.environ.get('PVP80_CAPS','4.17,8.33,12.5,16.67').split(','))
RUN_TAG=os.environ.get('PVP80_RUN_TAG',BASE.name)
RUN_PREFIX=os.environ.get('PVP80_RUN_PREFIX','pvp80-r1')
COLLECT_SEED_BASE=int(os.environ.get('PVP80_COLLECT_SEED_BASE','311000000'))
BLIND_SEED_BASE=int(os.environ.get('PVP80_BLIND_SEED_BASE','611000000'))
CPU_PEAK_LIMIT=float(os.environ.get('PVP80_CPU_PEAK_C','97'))
CPU_HOT_C=float(os.environ.get('PVP80_CPU_HOT_C','95'))
CPU_SUSTAIN_SECONDS=float(os.environ.get('PVP80_CPU_SUSTAIN_SECONDS','10'))
CPU_MEDIAN_LIMIT=float(os.environ.get('PVP80_CPU_MEDIAN_C','90'))
CPU_MEDIAN_WINDOW=float(os.environ.get('PVP80_CPU_MEDIAN_WINDOW','55'))
GPU_LIMIT=float(os.environ.get('PVP80_GPU_LIMIT_C','80'))
GPU_RESUME_C=float(os.environ.get('PVP80_GPU_RESUME_C','79'))
RUN_STORAGE_GIB=float(os.environ.get('PVP80_RUN_STORAGE_GIB','2'))
FREE_FLOOR_GIB=float(os.environ.get('PVP80_FREE_FLOOR_GIB','40'))
DELETE_SCRATCH=os.environ.get('PVP80_DELETE_SCRATCH','0')=='1'
EVOLVE=os.environ.get('PVP80_EVOLVE','0')=='1'
ANCHOR_DRIFT=float(os.environ['PVP80_ANCHOR_DRIFT']) if os.environ.get('PVP80_ANCHOR_DRIFT') else None
BLIND_STYLE=os.environ.get('PVP80_BLIND_STYLE','top8')
BLIND_COUNT=int(os.environ.get('PVP80_BLIND_COUNT','8'))
INITIAL_PARENT=Path(os.environ['PVP80_INITIAL_PARENT']) if os.environ.get('PVP80_INITIAL_PARENT') else None
CPU_RAISE_C=float(os.environ.get('PVP80_CPU_RAISE_C','82'))
CPU_PEAK_REASON=f'CPU above {CPU_PEAK_LIMIT:g} C'
CPU_HOT_REASON=f'CPU sustained {CPU_HOT_C:g} C'
GPU_REASON=f'GPU at {GPU_LIMIT:g} C'


def save(path,obj):
    path=Path(path)
    tmp=path.with_suffix(path.suffix+'.part')
    text=json.dumps(obj,ensure_ascii=False,separators=(',',':'))
    for attempt in range(10):
        try:
            tmp.write_text(text,encoding='utf8')
            os.replace(tmp,path)
            return
        except PermissionError:
            if attempt==9:raise
            time.sleep(.15)


def run_disk_reason(used,free):
    reserve=256*1024**2
    if used>=RUN_STORAGE_GIB*2**30-reserve:return 'run_storage_limit'
    if free<=FREE_FLOOR_GIB*2**30+reserve:return 'disk_free_floor'
    return ''


def event(kind,**fields):
    with (BASE/'events.jsonl').open('a',encoding='utf8') as f:
        f.write(json.dumps(dict(time=e.timestamp(),event=kind,**fields),ensure_ascii=False)+'\n')


def remove_own_scratch(work):
    if not DELETE_SCRATCH:return
    dest=(work/'scratch').resolve()
    if dest != work.resolve()/'scratch' or work.resolve().parent.parent != BASE.resolve():
        raise ValueError('unexpected scratch directory')
    if dest.exists():
        if any(p.is_symlink() or p.is_junction() for p in (dest,*dest.rglob('*'))):
            raise ValueError('unexpected link in scratch')
        for attempt in range(20):
            try:
                shutil.rmtree(dest);return
            except PermissionError:
                time.sleep(.5)
        # A native child can hold a file briefly after exit; keep the scratch rather than stop the run.
        event('scratch_kept',work=work.name)


class CpuSensor:
    def __init__(self):
        self.proc=None
        self.sample=None
        self.gen=0
        self.started=0

    def start(self):
        self.close()
        self.started=time.monotonic()
        self.gen+=1
        generation=self.gen
        proc=self.proc=subprocess.Popen([str(HERE.with_name('frameview_temp.exe')),str(SDK),str(os.getpid())],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
        def feed():
            try:
                for line in proc.stdout:
                    c,age=map(float,line.split())
                    if generation!=self.gen:return
                    if 20<=c<=120 and 0<=age<5:self.sample=(time.monotonic()-age,c)
            finally:proc.stdout.close()
        Thread(target=feed,daemon=True).start()

    def read(self):
        now=time.monotonic()
        s=self.sample
        if s and now-s[0]<=5 and self.proc and self.proc.poll() is None:return s
        if not self.proc or now-self.started>20:self.start()
        return None

    def close(self):
        self.gen+=1
        self.sample=None
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        self.proc=None


def worker(index,phase,work):
    folder=work.parent
    study.D=folder;study.REC=folder/'receipts'
    study.SEEDS={p:n+index*20000 for p,n in {'collect':COLLECT_SEED_BASE,'blind':BLIND_SEED_BASE}.items()}
    study.BLIND_STYLE=BLIND_STYLE;study.ANCHOR_DRIFT=ANCHOR_DRIFT
    if EVOLVE:
        # The parent is the newest earlier generation that finished refitting.
        earlier=[f/'refit-draft.json' for f in sorted(BASE.glob('round-*')) if f.name<folder.name and (f/'refit.json').exists()]
        study.PARENT=earlier[-1] if earlier else INITIAL_PARENT
    count=(4 if index==0 else (16 if phase=='collect' else BLIND_COUNT))
    priors=[Path(x) for x in os.environ.get('PVP80_SEED_COLLECT_DIR','').split(';') if x]
    own=sorted(f/'collect.gz' for f in BASE.glob('round-*') if f.name<=folder.name and (f/'collect.gz').exists())
    sources=([q for d in priors for q in sorted(d.glob('round-*/collect.gz'))]+own)[-17:] if phase=='refit' else []
    def watch_cap(budget):
        def run():
            try:
                while True:
                    target=e.read(BASE/'cpu-cap.json')['percent']
                    assert target in CAPS
                    if budget.rate!=[5,round(target*100)]:
                        cap_job(budget.job,target)
                        budget.rate=query_rate(budget.job)
                    time.sleep(.5)
            except BaseException:
                os._exit(70)
        Thread(target=run,daemon=True).start()
    study.worker(phase,work,count=count,rotation=None if index==0 else index-1,
        fresh_files=sources,revision=f'{RUN_PREFIX}-{RUN_TAG}-{index:03}',on_budget=watch_cap)


def round_result(folder):
    if hasattr(study,'round_result'):return study.round_result(folder)
    models=e.read(folder/'refit.json')
    rows=e.get(folder/'blind.gz')
    training=e.get(folder/'collect.gz')
    assert set(r['seed'] for r in rows).isdisjoint(r['seed'] for r in training)
    panels={}
    def changed(r):
        return [a['card'] for a in r['openings']['sample']['draft_history']]!=[a['card'] for a in r['openings']['alternative']['draft_history']]
    for foe in ('all','r22','shipped','changed'):
        group=[r for r in rows if foe=='all' or (changed(r) if foe=='changed' else r['foe']==foe)]
        wins=lambda arm:sum(r['games'][arm]['regular']=='zombie' for r in group)
        panels[foe]=dict(pairs=len(group),shipped=wins(0),candidate=wins(1),
            candidate_only=sum(r['games'][1]['regular']=='zombie' and r['games'][0]['regular']!='zombie' for r in group),
            shipped_only=sum(r['games'][0]['regular']=='zombie' and r['games'][1]['regular']!='zombie' for r in group),
            regular_results=[dict(Counter(r['games'][a]['regular'] for r in group)) for a in (0,1)])
    save(folder/'result.json',dict(at=e.timestamp(),train_pairs=len(training),blind=panels,model=models['policy'],
        validation=models['candidate'],baseline=models['baseline'],trained_pairs=models['train'],
        blind_style=BLIND_STYLE,parent_draft=models.get('parent_draft'),drift_from_shipped=models.get('drift_from_shipped'),
        step_relative=models.get('step_relative'),drift_clipped=models.get('drift_clipped'),
        holdout=({k:models['holdout_own_collect'][k] for k in ('rows','parent','shipped')} if models.get('holdout_own_collect') else None),
        receipts=[e.sha(folder/(k+'.gz')) for k in ('collect','blind')]))


class Active:
    def __init__(self,index,phase,work,config):
        self.work=work
        self.log=(work/'worker.log').open('ab')
        try:
            self.job,self.child=new_job([psutil.Process().exe(),'-u','-X','utf8',str(HERE),'worker',str(index),phase,str(work)],
                self.log,configure=lambda h:configure_job(h,config))
        except BaseException:
            self.log.close();raise
        self.root=psutil.Process(self.child.pid)
        self.paused={}
        self.closed=False

    def freeze(self):
        # Stop the producer before enumerating children so it cannot launch a new simulation.
        for proc in [self.root]:
            if proc.pid not in self.paused:
                try:proc.suspend();self.paused[proc.pid]=proc
                except psutil.NoSuchProcess:pass
        try:children=self.root.children(recursive=True)
        except psutil.NoSuchProcess:children=[]
        for proc in children:
            if proc.pid not in self.paused:
                try:proc.suspend();self.paused[proc.pid]=proc
                except psutil.NoSuchProcess:pass

    def resume(self):
        for pid,proc in sorted(self.paused.items(),key=lambda item:item[0]==self.root.pid):
            try:proc.resume()
            except psutil.NoSuchProcess:pass
        self.paused.clear()

    def close(self):
        if self.closed:return
        self.closed=True
        try:
            finish_tree(self.job,self.child)
        finally:
            self.log.close()
            remove_own_scratch(self.work)


def phase_for(folder):
    for phase,marker in [('collect','collect.gz'),('refit','refit.json'),('blind','blind.gz')]:
        if not (folder/marker).exists():return phase
    return None


def run(end=END):
    BASE.mkdir(exist_ok=True)
    lock=(BASE/'run.lock').open('a+b')
    lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    cpu=CpuSensor();gpu=Sensor(GPU_LIMIT);active=None
    checked(awake(0x80000001))
    index=0;gear=len(CAPS)-1;errors=0;last_adjust=last_metrics=last_disk=0.
    previous_cap=BASE/'cpu-cap.json'
    if previous_cap.exists():gear=CAPS.index(e.read(previous_cap)['percent'])
    next_start=hold_since=cool_since=0.
    current='';last_sample=None;recent=deque(maxlen=max(120,int(CPU_SUSTAIN_SECONDS*4)))
    disk_bytes=free=0;disk_hold='';state='starting';why=''
    hold='';current_cpu=current_gpu=None;counts=0
    cfg=dict(e.read(study.STUDY/'runtime-limits.json'),max_workers=int(os.environ.get('PVP80_MAX_WORKERS','8')),
             logical_cpus=[int(x) for x in os.environ.get('PVP80_LOGICAL_CPUS','2,8,18,20').split(',')],job_cpu_percent=CAPS[-1],
             gpu_pause_c=GPU_LIMIT,gpu_resume_c=GPU_RESUME_C,threshold_updated=e.timestamp(),
             cpu_peak_limit=CPU_PEAK_LIMIT,sustained_hot_c=CPU_HOT_C,
             sustained_seconds=CPU_SUSTAIN_SECONDS,rolling_median_limit=CPU_MEDIAN_LIMIT,
             rolling_seconds=CPU_MEDIAN_WINDOW)
    save(BASE/'plan.json',dict(deadline=DEADLINE,version=e.VERSION,config=cfg,source='NVIDIA FrameView eCPUPkgTemp',
        seed_bases=[COLLECT_SEED_BASE,BLIND_SEED_BASE],round_stride=20000,attempt_stride=1000,
        first_round=[4,4],later_rounds=[16,8],replay_pairs=240,recent_train_cap=256,
        cpu_peak_limit=CPU_PEAK_LIMIT,sustained_hot_c=CPU_HOT_C,sustained_seconds=CPU_SUSTAIN_SECONDS,
        rolling_median_limit=CPU_MEDIAN_LIMIT,rolling_seconds=CPU_MEDIAN_WINDOW,
        gpu_limit=GPU_LIMIT,gpu_resume_c=GPU_RESUME_C,disk_gib=RUN_STORAGE_GIB,free_floor_gib=FREE_FLOOR_GIB))
    save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
    def status():
        save(BASE/'status.json',dict(time=e.timestamp(),pid=os.getpid(),deadline=DEADLINE,state=state,
            reason=why,round=index,phase=current,cpu_c=current_cpu,gpu_c=current_gpu,cpu_source='FrameView CPU package',
            native_cpu_percent=CAPS[gear],worker_pid=active.child.pid if active else None,
            phase_round_receipts=counts,study_bytes=disk_bytes,free_gib=round(free/2**30,2),
            storage_limit_gib=RUN_STORAGE_GIB,
            thermal=dict(cpu_peak_c=CPU_PEAK_LIMIT,cpu_sustained_c=CPU_HOT_C,
                cpu_sustained_seconds=CPU_SUSTAIN_SECONDS,cpu_median_limit_c=CPU_MEDIAN_LIMIT,
                gpu_limit_c=GPU_LIMIT,gpu_resume_c=GPU_RESUME_C)))
    try:
        while time.time()<end:
            now=time.monotonic()
            sample=cpu.read()
            current_cpu=sample[1] if sample else None
            if sample and sample[0]!=last_sample:
                recent.append(sample);last_sample=sample[0]
            while recent and now-recent[0][0]>max(CPU_MEDIAN_WINDOW,CPU_SUSTAIN_SECONDS+5):recent.popleft()
            value=ctypes.c_uint()
            current_gpu=(value.value if gpu.lib.nvmlDeviceGetTemperature(gpu.device,0,ctypes.byref(value))==0 else None)
            if now-last_disk>=10 or not last_disk:
                disk_bytes=usage(e.OUT);free=shutil.disk_usage(BASE).free;last_disk=now
                disk_hold=run_disk_reason(disk_bytes,free)
            battery=psutil.sensors_battery()
            why=disk_hold or ('battery' if battery and not battery.power_plugged else '')
            if not why and psutil.virtual_memory().available<2.5*2**30:why='RAM reserve'
            if not why:
                if current_cpu is None or current_gpu is None:why='waiting for fresh sensor'
                elif current_gpu>=GPU_LIMIT:why=GPU_REASON
                elif current_cpu>CPU_PEAK_LIMIT:why=CPU_PEAK_REASON
            hot=[c for t,c in recent if now-t<=CPU_SUSTAIN_SECONDS]
            # The sensor reports about once a second or slower, so require coverage rather than 2 Hz.
            if (not why and len(hot)>=max(8,int(CPU_SUSTAIN_SECONDS*.25)) and
                    recent[-1][0]-recent[0][0]>=CPU_SUSTAIN_SECONDS and min(hot)>=CPU_HOT_C):
                why=CPU_HOT_REASON
            window=[(t,c) for t,c in recent if now-t<=CPU_MEDIAN_WINDOW]
            median=statistics.median(c for _,c in window) if window else None
            full=len(window)>=35 and window[-1][0]-window[0][0]>CPU_MEDIAN_WINDOW-6
            if active and not hold and not why and CPU_MEDIAN_LIMIT<150 and full and median>CPU_MEDIAN_LIMIT and now-last_adjust>=55:
                if gear:
                    gear-=1;last_adjust=now
                    save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
                    event('reduced_cpu',percent=CAPS[gear],median=median)
                else:why='sustained CPU heat at lowest quota'
            elif active and not hold and not why and CPU_MEDIAN_LIMIT<150 and full and median<=CPU_RAISE_C and gear<len(CAPS)-1 and now-last_adjust>=180:
                gear+=1;last_adjust=now;save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
                event('increased_cpu',percent=CAPS[gear],median=median)
            if why:
                if not hold:
                    hold_since=now;event('hold',reason=why,cpu_c=current_cpu,gpu_c=current_gpu)
                    if active and gear and why in (CPU_PEAK_REASON,CPU_HOT_REASON):
                        gear-=1;last_adjust=now
                        save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
                        event('reduced_cpu',percent=CAPS[gear],reason=why)
                hold=why;cool_since=0
            elif hold:
                startup=not current and hold=='waiting for fresh sensor'
                cooling=[c for t,c in recent if now-t<=9]
                cool=current_cpu<=90 and current_gpu<=GPU_RESUME_C
                cool_since=(cool_since or now) if cool else 0
                if cool_since and ((startup and now-cool_since>=4) or
                        (now-cool_since>=8 and len(cooling)>=6 and statistics.median(cooling)<=85)):
                    hold='';event('resume',percent=CAPS[gear]);recent.clear()
            if hold:
                state='paused';why=hold
                if active:
                    active.freeze()
                    if now-hold_since>180:
                        active.close();active=None
                        if gear:gear-=1;save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
            else:
                if active and active.paused:active.resume()
                if active and active.child.poll() is not None:
                    rc=active.child.returncode;finished=active.work
                    active.close();active=None
                    event('phase_exit',phase=current,round=index,code=rc,work=finished.name)
                    if rc:
                        errors+=1;next_start=now+min(120,5*2**min(errors,5))
                        if errors>=4:
                            state='worker_error';why='four consecutive worker errors';break
                    else:errors=0
                if not active and now>=next_start and time.time()<end:
                    folder=BASE/f'round-{index:04}'
                    folder.mkdir(exist_ok=True);(folder/'receipts').mkdir(exist_ok=True)
                    current=phase_for(folder)
                    if current is None:
                        if not (folder/'result.json').exists():round_result(folder)
                        index+=1;continue
                    work=folder/(current+'-'+str(time.time_ns()))
                    work.mkdir();save(work/'limits.json',cfg)
                    active=Active(index,current,work,cfg)
                    event('phase_start',round=index,phase=current,pid=active.child.pid,percent=CAPS[gear])
                state='training' if active else 'retry_delay'
            if now-last_metrics>=3:
                counts=len(list((BASE/f'round-{index:04}'/'receipts').glob('*.gz')))
                with (BASE/'telemetry.jsonl').open('a') as f:
                    f.write(json.dumps([round(time.time(),2),current_cpu,current_gpu,state,CAPS[gear],index,current])+'\n')
                status();last_metrics=now
            time.sleep(min(.4,max(0,end-time.time())))
        else:state='deadline_reached';why=DEADLINE
    except BaseException as exc:
        state='supervisor_error';why=repr(exc);raise
    finally:
        try:
            if active:active.close();active=None
            cpu.close()
        finally:
            awake(0x80000000);status();event('stopped',state=state,reason=why)
            lock.close()


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='worker':
        if sys.stdin.buffer.read(1)==b'G':worker(int(sys.argv[2]),sys.argv[3],Path(sys.argv[4]))
    else:run()
