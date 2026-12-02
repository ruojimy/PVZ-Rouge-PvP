"""Run native training lanes with bounded CPU affinity and gradual, RAM-aware admission."""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import os
import subprocess
import time

import psutil
from experiment import OUT,read,save,timestamp

DIR=OUT/'reinforce-economy'
LIMITS=DIR/'runtime-limits.json'
GIB=1024**3

def width(planned):
    return min(planned,read(LIMITS)['max_workers']) if LIMITS.exists() else planned

def restrict_worker(config):
    process=psutil.Process()
    cpus=config['logical_cpus']
    assert 1<=len(set(cpus))==len(cpus)<=config['max_workers'] and set(cpus)<=set(process.cpu_affinity())
    process.cpu_affinity(cpus)
    process.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    assert sorted(process.cpu_affinity())==sorted(cpus)

def gpu_temperature():
    try:
        value=subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu','--format=csv,noheader,nounits'],
            creationflags=subprocess.CREATE_NO_WINDOW,timeout=4).decode().splitlines()[0]
        return int(value)
    except (ValueError,IndexError,OSError,subprocess.SubprocessError):
        return None

def collect(fn,jobs,planned,progress=True):
    config=read(LIMITS)
    maximum=min(planned,config['max_workers'])
    restrict_worker(config)
    meter={}
    if config.get('enforce_job_affinity'):
        from cpu_budget import query_limits,query_rate,job_cpu_seconds
        rate=query_rate()
        mask=query_limits().basic.affinity
        assert rate==[5,round(config['job_cpu_percent']*100)] and mask==sum(1<<n for n in config['logical_cpus']),(rate,mask)
        meter=dict(rate_readback=rate,job_affinity_mask=mask)
        cpu_start=job_cpu_seconds()
    pending=iter(jobs);next_job=next(pending,None)
    active={};out=[];recent=[];peak=0;max_temp=0;low_ram=1000.;hot=False
    name=read(DIR/'active.json')['name']
    start=last_tick=time.monotonic();lane_seconds=0.;last_probe=0.;last_save=0.
    import experiment
    native_budget=experiment.NATIVE_BUDGET
    native_start=native_budget.stats()['cpu_seconds'] if native_budget else 0.
    def update_meter(elapsed):
        if meter:meter['worker_job_cpu_pct']=100*(job_cpu_seconds()-cpu_start)/max(.01,elapsed)/psutil.cpu_count()
        if native_budget:
            info=native_budget.stats()
            meter.update(native_job_cpu_pct=100*(info['cpu_seconds']-native_start)/max(.01,elapsed)/psutil.cpu_count(),native_job=info)
    with ThreadPoolExecutor(maximum) as pool:
        while next_job is not None or active:
            now=time.monotonic()
            lane_seconds+=(now-last_tick)*len(active);last_tick=now
            avail=psutil.virtual_memory().available/GIB;low_ram=min(low_ram,avail)
            if now-last_probe>=12:
                config=read(LIMITS)
                temp=gpu_temperature();last_probe=now
                if temp is not None:
                    max_temp=max(max_temp,temp)
                    hot=temp>config['gpu_resume_c'] if hot else temp>=config['gpu_pause_c']
            # Count newly launched lanes as reserved until Windows has committed their initial allocation.
            recent=[t for t in recent if now-t<2.]
            free_for_new=avail-config['reserve_ram_gib']-.6*len(recent)
            slots=max(0,int(free_for_new/.6))
            if not active and avail>=config['single_lane_min_ram_gib']:slots=max(1,slots)
            if hot:slots=0
            for _ in range(min(slots,maximum-len(active),2)):
                if next_job is None:break
                future=pool.submit(fn,*next_job)
                active[future]=next_job;recent.append(now)
                next_job=next(pending,None)
            peak=max(peak,len(active))
            if now-last_save>=12 or (next_job is None and not active):
                update_meter(now-start)
                save(DIR/(name+'-dispatch.json'),dict(time=timestamp(),pid=os.getpid(),maximum=maximum,
                    active=len(active),peak=peak,completed=len(out),jobs=len(jobs),affinity=config['logical_cpus'],
                    max_gpu_c=max_temp,thermal_hold=hot,min_ram_gib=low_ram,average_lanes=lane_seconds/max(.01,now-start),**meter))
                last_save=now
            if not active:
                if next_job is not None:time.sleep(1.)
                continue
            done,_=wait(active,timeout=.5,return_when=FIRST_COMPLETED)
            for future in done:
                args=active.pop(future)
                try:out.append(future.result())
                except Exception as err:
                    print(timestamp(),'failed job',args,repr(err),flush=True)
                    for other in active:other.cancel()
                    raise
                if progress and (len(out)%16==0 or len(out)==len(jobs)):
                    print(timestamp(),len(out),'/',len(jobs),'fresh jobs',flush=True)
    update_meter(time.monotonic()-start)
    save(DIR/(name+'-dispatch.json'),dict(time=timestamp(),pid=os.getpid(),maximum=maximum,active=0,peak=peak,
        completed=len(out),jobs=len(jobs),affinity=config['logical_cpus'],max_gpu_c=max_temp,thermal_hold=hot,
        min_ram_gib=low_ram,average_lanes=lane_seconds/max(.01,time.monotonic()-start),**meter))
    return out
