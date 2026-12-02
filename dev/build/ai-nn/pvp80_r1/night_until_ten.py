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
import cpu_midrank as study
import experiment as e
from cpu_budget import cap_job, configure_job, query_rate
from guard import awake, checked, disk_reason, finish_tree, new_job, usage
from gpu_refine import Sensor

BASE=study.STUDY/'night-20261202'
DEADLINE='2026-12-02T10:00:00+08:00'
END=datetime.fromisoformat(DEADLINE).timestamp()
SDK=Path(os.environ['ProgramFiles'])/'NVIDIA Corporation/FrameViewSDK/SDK/Public_Release'
HERE=Path(__file__).resolve()
CAPS=(4.17,8.33,12.5,16.67)


def event(kind,**fields):
    with (BASE/'events.jsonl').open('a',encoding='utf8') as f:
        f.write(json.dumps(dict(time=e.timestamp(),event=kind,**fields),ensure_ascii=False)+'\n')


def remove_own_scratch(work):
    dest=(work/'scratch').resolve()
    if dest != work.resolve()/'scratch' or work.resolve().parent.parent != BASE.resolve():
        raise ValueError('unexpected scratch directory')
    if dest.exists():
        if any(p.is_symlink() or p.is_junction() for p in (dest,*dest.rglob('*'))):
            raise ValueError('unexpected link in scratch')
        shutil.rmtree(dest)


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
    study.SEEDS={p:n+index*20000 for p,n in {'collect':311000000,'blind':611000000}.items()}
    count=(4 if index==0 else (16 if phase=='collect' else 8))
    sources=sorted(BASE.glob('round-*/collect.gz'))[-17:] if phase=='refit' else []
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
        fresh_files=sources,revision=f'pvp80-r1-night1202-{index:03}',on_budget=watch_cap)


def round_result(folder):
    models=e.read(folder/'refit.json')
    rows=e.get(folder/'blind.gz')
    training=e.get(folder/'collect.gz')
    assert set(r['seed'] for r in rows).isdisjoint(r['seed'] for r in training)
    panels={}
    for foe in ('all','r22','shipped'):
        group=[r for r in rows if foe=='all' or r['foe']==foe]
        wins=lambda arm:sum(r['games'][arm]['regular']=='zombie' for r in group)
        panels[foe]=dict(pairs=len(group),shipped=wins(0),candidate=wins(1),
            candidate_only=sum(r['games'][1]['regular']=='zombie' and r['games'][0]['regular']!='zombie' for r in group),
            shipped_only=sum(r['games'][0]['regular']=='zombie' and r['games'][1]['regular']!='zombie' for r in group),
            regular_results=[dict(Counter(r['games'][a]['regular'] for r in group)) for a in (0,1)])
    e.save(folder/'result.json',dict(at=e.timestamp(),train_pairs=len(training),blind=panels,model=models['policy'],
        validation=models['candidate'],baseline=models['baseline'],trained_pairs=models['train'],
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
        finish_tree(self.job,self.child)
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
    cpu=CpuSensor();gpu=Sensor(80);active=None
    checked(awake(0x80000001))
    index=0;gear=3;errors=0;last_adjust=last_metrics=last_disk=0.
    previous_cap=BASE/'cpu-cap.json'
    if previous_cap.exists():gear=CAPS.index(e.read(previous_cap)['percent'])
    next_start=hold_since=cool_since=0.
    current='';last_sample=None;recent=deque(maxlen=120)
    disk_bytes=free=0;disk_hold='';state='starting';why=''
    hold='';current_cpu=current_gpu=None;counts=0
    cfg=dict(e.read(study.STUDY/'runtime-limits.json'),max_workers=8,
             logical_cpus=[2,8,18,20],job_cpu_percent=16.67)
    e.save(BASE/'plan.json',dict(deadline=DEADLINE,version=e.VERSION,config=cfg,source='NVIDIA FrameView eCPUPkgTemp',
        seed_bases=[311000000,611000000],round_stride=20000,attempt_stride=1000,
        first_round=[4,4],later_rounds=[16,8],replay_pairs=240,recent_train_cap=256,
        cpu_peak_limit=97,sustained_hot_c=95,sustained_seconds=10,rolling_median_limit=90,
        rolling_seconds=55,gpu_limit=80,disk_gib=2,free_floor_gib=40))
    e.save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
    def status():
        e.save(BASE/'status.json',dict(time=e.timestamp(),pid=os.getpid(),deadline=DEADLINE,state=state,
            reason=why,round=index,phase=current,cpu_c=current_cpu,gpu_c=current_gpu,cpu_source='FrameView CPU package',
            native_cpu_percent=CAPS[gear],worker_pid=active.child.pid if active else None,
            phase_round_receipts=counts,study_bytes=disk_bytes,free_gib=round(free/2**30,2)))
    try:
        while time.time()<end:
            now=time.monotonic()
            sample=cpu.read()
            current_cpu=sample[1] if sample else None
            if sample and sample[0]!=last_sample:
                recent.append(sample);last_sample=sample[0]
            while recent and now-recent[0][0]>55:recent.popleft()
            value=ctypes.c_uint()
            current_gpu=(value.value if gpu.lib.nvmlDeviceGetTemperature(gpu.device,0,ctypes.byref(value))==0 else None)
            if now-last_disk>=10 or not last_disk:
                disk_bytes=usage(e.OUT);free=shutil.disk_usage(BASE).free;last_disk=now
                disk_hold=disk_reason(disk_bytes,free)
            battery=psutil.sensors_battery()
            why=disk_hold or ('battery' if battery and not battery.power_plugged else '')
            if not why and psutil.virtual_memory().available<2.5*2**30:why='RAM reserve'
            if not why:
                if current_cpu is None or current_gpu is None:why='waiting for fresh sensor'
                elif current_gpu>=80:why='GPU at 80 C'
                elif current_cpu>97:why='CPU above 97 C'
            hot=[c for t,c in recent if now-t<=12]
            if not why and len(hot)>=8 and recent[-1][0]-recent[0][0]>=10 and min(hot)>=95:why='CPU sustained 95 C'
            median=statistics.median(c for _,c in recent) if recent else None
            full=len(recent)>=35 and recent[-1][0]-recent[0][0]>49
            if active and not hold and not why and full and median>90 and now-last_adjust>=55:
                if gear:
                    gear-=1;last_adjust=now
                    e.save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
                    event('reduced_cpu',percent=CAPS[gear],median=median)
                else:why='sustained CPU heat at lowest quota'
            elif active and not hold and not why and full and median<=82 and gear<3 and now-last_adjust>=180:
                gear+=1;last_adjust=now;e.save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
                event('increased_cpu',percent=CAPS[gear],median=median)
            if why:
                if not hold:
                    hold_since=now;event('hold',reason=why,cpu_c=current_cpu,gpu_c=current_gpu)
                    if active and gear and why in ('CPU above 97 C','CPU sustained 95 C'):
                        gear-=1;last_adjust=now
                        e.save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
                        event('reduced_cpu',percent=CAPS[gear],reason=why)
                hold=why;cool_since=0
            elif hold:
                startup=not current and hold=='waiting for fresh sensor'
                cooling=[c for t,c in recent if now-t<=9]
                cool=current_cpu<=90 and current_gpu<=76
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
                        if gear:gear-=1;e.save(BASE/'cpu-cap.json',dict(percent=CAPS[gear]))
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
                    work.mkdir();e.save(work/'limits.json',cfg)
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
