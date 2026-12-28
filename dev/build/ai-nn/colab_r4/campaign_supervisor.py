"""Deadline-bounded PvP83 r3 collection and local head-training supervisor.
Cloud work is handed in as verified teacher checkpoints through the local task queue.
All native workers and training subprocesses belong to kill-on-close Windows jobs.
"""
import argparse
from collections import deque
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime
import gzip
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import shutil
import site
import statistics
import subprocess
import sys
from threading import Thread
import time
import psutil

ROOT = Path(__file__).resolve().parents[3]
LEGACY_STUDY = ROOT/'test_results/ai-pvp83-r3'
R3 = Path(os.environ.get('PVZ_AI_STUDY', str(LEGACY_STUDY))).resolve()
COLLECT_FOLDER = 'r4-collect' if R3.name=='ai-pvp83-r4' else 'r3-collect'
HERE = Path(__file__).resolve().parent
WORKER = HERE/'campaign_worker.py'
GIB = 1024**3
API = ct.WinDLL('kernel32', use_last_error=True)

def api(name, result, *args):
    fun = getattr(API, name)
    fun.restype = result
    fun.argtypes = args
    return fun

create_job = api('CreateJobObjectW', wt.HANDLE, ct.c_void_p, wt.LPCWSTR)
assign = api('AssignProcessToJobObject', wt.BOOL, wt.HANDLE, wt.HANDLE)
open_process = api('OpenProcess', wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
is_in_job = api('IsProcessInJob', wt.BOOL, wt.HANDLE, wt.HANDLE, ct.POINTER(wt.BOOL))
set_info = api('SetInformationJobObject', wt.BOOL, wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD)
terminate = api('TerminateJobObject', wt.BOOL, wt.HANDLE, wt.UINT)
close = api('CloseHandle', wt.BOOL, wt.HANDLE)
awake = api('SetThreadExecutionState', wt.DWORD, wt.DWORD)

def checked(result):
    if not result:
        raise ct.WinError(ct.get_last_error())
    return result

class Basic(ct.Structure):
    _fields_ = [('process_time', ct.c_longlong), ('job_time', ct.c_longlong), ('flags', wt.DWORD),
                ('min_ws', ct.c_size_t), ('max_ws', ct.c_size_t), ('max_processes', wt.DWORD),
                ('affinity', ct.c_size_t), ('priority', wt.DWORD), ('scheduling', wt.DWORD)]

class Extended(ct.Structure):
    _fields_ = [('basic', Basic), ('io_counters', ct.c_ulonglong*6), ('process_memory',ct.c_size_t),
                ('job_memory',ct.c_size_t), ('peak_process',ct.c_size_t), ('peak_job',ct.c_size_t)]

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def save(path, data):
    path = Path(path)
    tmp = path.with_suffix(path.suffix+'.part')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    for i in range(20):
        try:
            os.replace(tmp,path)
            return
        except PermissionError:
            if i == 19: raise
            time.sleep(.1)

def timestamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')

def file_sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

class Sensor:
    def __init__(self):
        self.proc = None
        self.value = None
        self.started = 0
    def start(self):
        self.close()
        exe = HERE.parent/'pvp80_r1/frameview_temp.exe'
        sdk = Path(os.environ['ProgramFiles'])/'NVIDIA Corporation/FrameViewSDK/SDK/Public_Release'
        self.started = time.monotonic()
        proc = self.proc = subprocess.Popen([str(exe),str(sdk),str(os.getpid())], stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        def feed():
            for line in proc.stdout:
                try: temp, age = map(float,line.split())
                except ValueError: continue
                if self.proc is proc and 20 <= temp <= 120 and 0 <= age < 5:
                    self.value = (time.monotonic()-age,temp)
            proc.stdout.close()
        Thread(target=feed,daemon=True).start()
    def read(self):
        now = time.monotonic()
        if self.proc and self.proc.poll() is None and self.value and now-self.value[0] <= 5:
            return self.value
        if self.proc is None or now-self.started > 20:
            self.start()
        return None
    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait()
        self.proc = None
        self.value = None

class Job:
    def __init__(self, mode, file, log, cpus=None, percent=None, workers=None):
        self.handle = checked(create_job(None,None))
        self.proc = None
        self.log = log.open('ab')
        ready_file = log.with_name(f'{log.name}.{os.getpid()}.{time.time_ns()}.ready')
        worker_pid = None
        try:
            limits = Extended()
            limits.basic.flags = 0x2000  # KILL_ON_JOB_CLOSE
            if cpus:
                limits.basic.flags |= 0x10
                limits.basic.affinity = sum(1<<c for c in cpus)
            checked(set_info(self.handle,9,ct.byref(limits),ct.sizeof(limits)))
            if percent: self.cap(percent)
            # Launch the genuine interpreter instead of the Windows virtualenv
            # redirector, which can create another process before assignment.
            python = Path(sys.base_prefix)/f'python{sys.version_info.major}.{sys.version_info.minor}.exe'
            if not python.is_file():
                python = Path(sys.base_prefix)/'python.exe'
            if not python.is_file():
                raise FileNotFoundError(python)
            argv = [str(python),'-u','-X','utf8',str(WORKER),mode,str(file)]
            if workers: argv.append(str(workers))
            env = dict(os.environ, OMP_NUM_THREADS='2', MKL_NUM_THREADS='2', OPENBLAS_NUM_THREADS='2',
                       PVP83_CAMPAIGN_WORKER_READY=str(ready_file), PVP83_CAMPAIGN_PYTHON_EXE=str(python))
            env['PYTHONPATH'] = os.pathsep.join([*site.getsitepackages(),
                                                *filter(None,[env.get('PYTHONPATH')])])
            if mode == 'collect': env.update(OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
            self.proc = subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=self.log,stderr=subprocess.STDOUT,
                                         cwd=ROOT,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
            checked(assign(self.handle,int(self.proc._handle)))
            # The Windows virtualenv launcher can create the real Python
            # interpreter before Popen returns. Attach that interpreter too
            # before allowing it to spawn native or training subprocesses.
            deadline = time.monotonic() + 20
            while True:
                if self.proc.poll() is not None:
                    raise RuntimeError('Campaign worker exited before its handshake')
                try:
                    worker_pid = int(ready_file.read_text(encoding='ascii'))
                    break
                except (FileNotFoundError, PermissionError):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.05)
            worker = psutil.Process(worker_pid)
            if worker_pid != self.proc.pid and self.proc.pid not in {p.pid for p in worker.parents()}:
                raise RuntimeError('Campaign worker is not a child of the launcher')
            worker_handle = checked(open_process(0x1101,False,worker_pid))
            try:
                attached = wt.BOOL()
                checked(is_in_job(worker_handle,self.handle,ct.byref(attached)))
                if not attached.value:
                    checked(assign(self.handle,worker_handle))
                    checked(is_in_job(worker_handle,self.handle,ct.byref(attached)))
                if not attached.value:
                    raise RuntimeError('Campaign worker is outside its Windows job')
            finally:
                close(worker_handle)
            self.proc.stdin.write(b'G'); self.proc.stdin.close()
        except BaseException:
            if worker_pid is not None and worker_pid != self.proc.pid:
                try:
                    if self.proc.pid in {p.pid for p in psutil.Process(worker_pid).parents()}:
                        psutil.Process(worker_pid).kill()
                except psutil.NoSuchProcess:
                    pass
            self.stop(); raise
        finally:
            try: ready_file.unlink(missing_ok=True)
            except PermissionError: pass
    def cap(self, percent):
        control=(wt.DWORD*2)(5,round(percent*100))
        checked(set_info(self.handle,15,ct.byref(control),ct.sizeof(control)))
    def stop(self):
        if self.handle:
            terminate(self.handle,0); close(self.handle); self.handle=None
        if self.proc and self.proc.poll() is None:
            try: self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait()
        self.log.close()


def existing_seeds():
    seeds=set(read(R3/'sealed-seeds.json')['seeds'])
    folders=[LEGACY_STUDY/'shards'/f for f in ('r2-backfill','r3-smoke','r3-collect')]
    if R3 != LEGACY_STUDY:folders.append(R3/'shards'/COLLECT_FOLDER)
    for folder in folders:
        for shard in folder.glob('*.jsonl.gz'):
            with gzip.open(shard,'rt',encoding='utf-8') as stream:
                for line in stream:
                    seeds.add(json.loads(line)['seed'])
    return seeds


def init(run, deadline, profile='legacy'):
    run.mkdir(parents=True,exist_ok=False)
    for folder in ('queue','logs','blocks','league'):
        (run/folder).mkdir()
    for source in (R3/'league').glob('*.json'):
        shutil.copyfile(source,run/'league'/source.name)
    sources=[('codex-c5.json','local-C4C5-27k-20261222/jobs/C5_d2_h128_2L_l10/candidate-draft.json'),
             ('codex-c3.json','local-C3D2-recovery-27k-20261222/jobs/C3_d2_h192_2L/candidate-draft.json'),
             ('codex-l4-d2.json','cloud-L4-D2-20261222/jobs/D2_r3_only_st5/candidate-draft.json')]
    for name,path in sources: shutil.copyfile(LEGACY_STUDY/'cloud-queue/inbox'/path, run/'league'/name)
    if profile == 'plant_lineup':
        prior=LEGACY_STUDY/'campaigns/codex-20261223-2200/round02/heads/jobs'
        for name,job in [('codex-b3-zombie.json','B3_ds5_bw15_l05'),('codex-c4-plant.json','C4_d2_h128_p24')]:
            shutil.copyfile(prior/job/'candidate-draft.json',run/'league'/name)
    limits=read(R3/'runtime-limits.json'); save(run/'limits.json',limits)
    used=existing_seeds()
    span=40000
    base=1100000000
    while any(base+offset*1000000 <= seed < base+offset*1000000+span for seed in used for offset in range(12)):
        base+=20000000
    assert base+11000000+span < 2**31
    pinned=read(R3/'pinned-release.json')
    prefix=pinned['revision'].replace('-','')+'-campaign-'+run.name.removeprefix('codex-')
    plan={'deadline':deadline,'version':pinned['version'],'source_version':pinned['revision'],'start':timestamp(),
          'seed_base':base,'max_new_games':span,'block_games':250,'chunk_size':50,'meta_frac':.25 if profile=='plant_lineup' else .45,
          'collection_prefix':prefix,'exploration_profile':profile,
          'league':str(run/'league'),'league_sha256':{p.name:file_sha(p) for p in (run/'league').glob('*.json')},
          'limits':str(run/'limits.json'),'scratch':str(Path(os.environ['LOCALAPPDATA'])/'PVZNativeTestScratch'/pinned['revision']/run.name),
          'thermal':{'cpu_peak':100,'cpu_sustained':95,'cpu_sustained_seconds':30,'cpu_resume':85,'gpu_peak':90,'gpu_resume':82},
          'storage_cap_gib':25,'free_floor_gib':40,'collection_cpus':limits['logical_cpus'],'cpu_cap_start':16.67}
    save(run/'plan.json',plan)
    print(json.dumps(plan,ensure_ascii=False),flush=True)


def usage(path):
    return sum(p.stat().st_size for p in Path(path).rglob('*') if p.is_file())

def status(run, plan, start_epoch):
    if (run/'LOCAL-HOLD.json').exists():raise SystemExit('Thermal hold: no local training')
    end=datetime.fromisoformat(plan['deadline']).timestamp()
    lock=(run/'supervisor.lock').open('a+b'); lock.seek(0)
    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    state_path=run/'state.json'
    prefix=plan.get('collection_prefix','pvp83r3-campaign-20261223')
    state=read(state_path) if state_path.exists() else {'block':0,'completed_blocks':0,'cpu_cap':16.67,'errors':0,'tasks':{}}
    collect=None; task=None; task_spec=None; gpu_temp=None; gpu_time=0; hold=''; cool_since=0; ram_pause=False
    sensor=Sensor(); recent=deque(); last_cpu_stamp=0; last_sample=0; last_disk=0; last_cpu_adjust=0; last_status=0; used_gib=0; free_gib=0
    cap_levels=[4.17,8.33,12.5,16.67]
    log=run/'events.jsonl'
    def event(kind,**kw):
        with log.open('a',encoding='utf-8') as f: f.write(json.dumps({'time':timestamp(),'event':kind,**kw},ensure_ascii=False)+'\n')
    def save_state(): save(state_path,state)
    def stop_collect(reason):
        nonlocal collect
        if collect:
            event('collect_stop',reason=reason,pid=collect.proc.pid); collect.stop(); collect=None
    def stop_task(reason):
        nonlocal task,task_spec
        if task:
            event('task_stop',reason=reason,id=task_spec['id']); task.stop(); task=None; task_spec=None
    def rec_count(block):
        name=f'{prefix}-b{block:04d}'
        return len(list((R3/'receipts'/name).glob('*.json')))
    def block_path(block):
        name=f'{prefix}-b{block:04d}'
        path=run/'blocks'/f'{block:04d}.json'
        if not path.exists():
            spec={**plan,'run_name':name,'count':plan['block_games'],'seed_base':plan['seed_base']+block*plan['block_games']}
            save(path,spec)
        return path
    def next_task():
        for path in sorted((run/'queue').glob('*.json')):
            spec=read(path)
            prev=state['tasks'].get(spec['id'],{})
            if prev.get('result')=='complete': continue
            if prev.get('result')=='failed' and (prev.get('attempts',1)>=3 or time.time()-datetime.fromisoformat(prev['time']).timestamp()<90): continue
            return path,spec
        return None,None
    checked(awake(0x80000001)); event('supervisor_start',pid=os.getpid(),deadline=plan['deadline'])
    pending_since=0; last_task_retry=0; error_reason='deadline'
    task_ram_wait_until=0; task_ram_retry_at=0
    try:
        while time.time()<end:
            now=time.monotonic(); sample=sensor.read(); cpu=sample[1] if sample else None
            if sample and sample[0]!=last_cpu_stamp: recent.append(sample); last_cpu_stamp=sample[0]
            while recent and now-recent[0][0]>65: recent.popleft()
            if now-gpu_time>=4:
                try:
                    out=subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu','--format=csv,noheader,nounits'],timeout=3,creationflags=subprocess.CREATE_NO_WINDOW,text=True)
                    gpu_temp=float(out.splitlines()[0]); gpu_time=now
                except (ValueError,OSError,subprocess.SubprocessError): gpu_temp=None; gpu_time=now
            if now-last_disk>=30:
                free_gib=shutil.disk_usage(ROOT).free/GIB
                used_gib=(usage(run)+sum(usage(p) for p in (R3/'receipts').glob(prefix+'-*'))+sum(p.stat().st_size for p in (R3/'shards'/COLLECT_FOLDER).glob(prefix+'-*')))/GIB
                last_disk=now
            avail=psutil.virtual_memory().available/GIB; battery=psutil.sensors_battery(); hot=[c for t,c in recent if now-t<=30]
            reason=''
            if free_gib<plan['free_floor_gib'] or used_gib>plan['storage_cap_gib']: reason='disk_limit'
            elif battery and not battery.power_plugged: reason='battery'
            elif cpu is None or gpu_temp is None: reason='sensor_unavailable'
            elif cpu>=100: reason='cpu_peak'
            elif len(hot)>=20 and recent and now-recent[0][0]>=30 and min(hot)>=95: reason='cpu_sustained'
            elif gpu_temp>=90: reason='gpu_peak'
            if reason:
                if hold!=reason:
                    event('guard_hold',reason=reason,cpu=cpu,gpu=gpu_temp,ram=avail)
                    if reason.startswith('cpu') and state['cpu_cap']>cap_levels[0]:
                        state['cpu_cap']=cap_levels[cap_levels.index(state['cpu_cap'])-1];save_state()
                hold=reason; cool_since=0; stop_collect(hold); stop_task(hold)
            elif hold:
                cool_ok=cpu<=85 and gpu_temp<=82 and avail>=3.6
                cool_since=(cool_since or now) if cool_ok else 0
                if cool_since and now-cool_since>=12:
                    event('guard_resume',previous=hold,cpu=cpu,gpu=gpu_temp);hold='';recent.clear()
            if not hold and collect and recent and len(recent)>=40 and now-recent[0][0]>=55 and now-last_cpu_adjust>=180:
                median=statistics.median(c for _,c in recent)
                i=cap_levels.index(state['cpu_cap']); new=i-1 if median>91 and i>0 else i+1 if median<=82 and i<len(cap_levels)-1 else i
                if new!=i: state['cpu_cap']=cap_levels[new]; collect.cap(state['cpu_cap']); save_state(); event('cpu_cap',percent=state['cpu_cap'],median=median)
                last_cpu_adjust=now
            if not hold:
                if avail<3.4: stop_collect('ram_reserve'); ram_pause=True
                elif avail>=5.0: ram_pause=False
                if avail<2.5: stop_task('critical_ram'); last_task_retry=now+120
                if collect and collect.proc.poll() is not None:
                    rc=collect.proc.returncode; collect.stop();collect=None
                    count=rec_count(state['block']); event('collect_exit',block=state['block'],count=count,rc=rc)
                    if count>=plan['block_games']:
                        state['completed_blocks']+=1;state['block']+=1;state['errors']=0
                    else:
                        state['errors']+=1
                        if state['errors']>=4: event('collection_block_partial',block=state['block'],count=count);state['block']+=1;state['errors']=0
                    save_state();pending_since=now+3
                if task and task.proc.poll() is not None:
                    rc=task.proc.returncode; task.stop(); task=None; ident=task_spec['id']; event('task_exit',id=ident,code=rc)
                    old=state['tasks'].get(ident,{'attempts':1});old.update(result='complete' if rc==0 else 'failed',rc=rc,time=timestamp());state['tasks'][ident]=old;save_state();task_spec=None
                if not task and now>=last_task_retry:
                    path,spec=next_task()
                    if path:
                        required_ram=float(spec.get('min_ram',6.0))
                        if avail>=required_ram:
                            task=Job('task',path,run/'logs'/f"{spec['id']}.log");task_spec=spec
                            state['tasks'][spec['id']]={'attempts':state['tasks'].get(spec['id'],{}).get('attempts',0)+1,'result':'running','pid':task.proc.pid,'time':timestamp()};save_state();event('task_start',id=spec['id'],pid=task.proc.pid)
                            task_ram_wait_until=0;task_ram_retry_at=0
                        elif collect and now>=task_ram_retry_at:
                            stop_collect('prepare_work_ram');ram_pause=True
                            # Give Windows time to reclaim job memory. If the
                            # task still cannot fit, proceed with a smaller
                            # collection job and retry after a cooldown.
                            task_ram_wait_until=now+15;task_ram_retry_at=now+120
                if not collect and not ram_pause and avail>=5.0 and now>=max(pending_since,task_ram_wait_until) and state['block']*plan['block_games']<plan['max_new_games']:
                    path=block_path(state['block'])
                    workers=2 if avail<6.5 else 4 if task or avail<7 else 8
                    collect=Job('collect',path,run/'logs'/f"collect-{state['block']:04d}.log",plan['collection_cpus'],state['cpu_cap'],workers)
                    event('collect_start',block=state['block'],pid=collect.proc.pid,workers=workers,percent=state['cpu_cap'])
            if now-last_status>=10:
                current=rec_count(state['block']); status={'time':timestamp(),'deadline':plan['deadline'],'state':'paused' if hold else 'running','pid':os.getpid(),'cpu_c':cpu,'gpu_c':gpu_temp,'available_ram_gib':round(avail,2),'free_disk_gib':round(free_gib,1),'run_storage_gib':round(used_gib,3),'hold':hold,'block':state['block'],'completed_blocks':state['completed_blocks'],'current_block_receipts':current,'new_games_lower_bound':state['completed_blocks']*plan['block_games']+current,'collector_pid':collect.proc.pid if collect else None,'task':task_spec['id'] if task_spec else None,'task_pid':task.proc.pid if task else None,'cpu_cap':state['cpu_cap'],'tasks':state['tasks']};save(run/'status.json',status)
                with (run/'telemetry.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(status,ensure_ascii=False,separators=(',',':'))+'\n')
                last_status=now
            time.sleep(min(.5,max(0,end-time.time())))
    except BaseException as exc:
        error_reason=repr(exc);event('supervisor_error',error=error_reason);raise
    finally:
        stop_collect('deadline_or_supervisor_exit');stop_task('deadline_or_supervisor_exit');sensor.close();awake(0x80000000)
        save_state(); count=sum(len(list(p.glob('*.json'))) for p in (R3/'receipts').glob(prefix+'-*'))
        save(run/'final.json',{'time':timestamp(),'deadline':plan['deadline'],'reason':error_reason,'new_receipts':count,'state':state,'workers_terminated':True})
        save(run/'status.json',{'time':timestamp(),'deadline':plan['deadline'],'state':'stopped','reason':error_reason,'new_receipts':count,'tasks':state['tasks']});event('supervisor_end',reason=error_reason,new_receipts=count);lock.close()

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['init','run']);ap.add_argument('--run',type=Path,required=True);ap.add_argument('--deadline');ap.add_argument('--profile',choices=['legacy','plant_lineup'],default='legacy');a=ap.parse_args();run=a.run.resolve()
    if not run.is_relative_to(R3.resolve()):raise ValueError('Campaign must remain under project study directory')
    if a.mode=='init':init(run,a.deadline,a.profile)
    else:status(run,read(run/'plan.json'),time.time())
