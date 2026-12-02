"""Limit aggregate CPU scheduling time of an existing Windows training job."""
import ctypes as ct
from ctypes import wintypes as wt
import datetime
import json
import os
from pathlib import Path
import sys
import time

import psutil

API=ct.WinDLL('kernel32',use_last_error=True)
def api(name,result,*args):
    f=getattr(API,name);f.argtypes=args;f.restype=result
    return f
create=api('CreateJobObjectW',wt.HANDLE,ct.c_void_p,wt.LPCWSTR)
close=api('CloseHandle',wt.BOOL,wt.HANDLE)
set_info=api('SetInformationJobObject',wt.BOOL,wt.HANDLE,ct.c_int,ct.c_void_p,wt.DWORD)
get_info=api('QueryInformationJobObject',wt.BOOL,wt.HANDLE,ct.c_int,ct.c_void_p,wt.DWORD,ct.c_void_p)
open_process=api('OpenProcess',wt.HANDLE,wt.DWORD,wt.BOOL,wt.DWORD)
in_job=api('IsProcessInJob',wt.BOOL,wt.HANDLE,wt.HANDLE,ct.POINTER(wt.BOOL))
assign=api('AssignProcessToJobObject',wt.BOOL,wt.HANDLE,wt.HANDLE)

def checked(result):
    if not result:raise ct.WinError(ct.get_last_error())
    return result

def cap_job(job,percent):
    assert 0<percent<=100
    requested=(wt.DWORD*2)(5,round(percent*100))
    checked(set_info(job,15,ct.byref(requested),ct.sizeof(requested)))
    assert query_rate(job)==list(requested)

def query_rate(job=None):
    actual=(wt.DWORD*2)()
    checked(get_info(job,15,ct.byref(actual),ct.sizeof(actual),None))
    return list(actual)

def query_limits(job=None):
    from guard import Extended
    limits=Extended()
    checked(get_info(job,9,ct.byref(limits),ct.sizeof(limits),None))
    return limits

def configure_job(job,config):
    cap_job(job,config['job_cpu_percent'])
    limits=query_limits(job)
    mask=sum(1<<cpu for cpu in config['logical_cpus'])
    limits.basic.flags|=0x10
    limits.basic.affinity=mask
    checked(set_info(job,9,ct.byref(limits),ct.sizeof(limits)))
    actual=query_limits(job)
    assert actual.basic.affinity==mask and actual.basic.flags&0x10

def job_cpu_seconds(job=None):
    class Accounting(ct.Structure):
        _fields_=[('user',ct.c_longlong),('kernel',ct.c_longlong),('period_user',ct.c_longlong),
                  ('period_kernel',ct.c_longlong),('page_faults',wt.DWORD),('total',wt.DWORD),
                  ('active',wt.DWORD),('terminated',wt.DWORD)]
    data=Accounting()
    checked(get_info(job,1,ct.byref(data),ct.sizeof(data),None))
    return (data.user+data.kernel)/1e7

def attach(job,process):
    handle=checked(open_process(0x0100|0x0001|0x1000,False,process.pid))
    try:
        yes=wt.BOOL()
        checked(in_job(handle,job,ct.byref(yes)))
        if not yes.value:checked(assign(job,handle))
        checked(in_job(handle,job,ct.byref(yes)))
        assert yes.value
    finally:close(handle)

def monitor(pid,percent):
    root=psutil.Process(pid)
    assert any(Path(a).name=='economy_rl.py' for a in root.cmdline()) and '--worker' in root.cmdline()
    job=checked(create(None,None))
    evidence=Path(__file__).resolve().parents[3]/'test_results/ai-pvp80-r1/reinforce-economy/live-cpu-cap.json'
    known=set();peak=0;unavailable_total=0
    try:
        cap_job(job,percent)
        attach(job,root)
        while root.is_running():
            try:children=root.children(recursive=True)
            except psutil.NoSuchProcess:break
            verified=0;unavailable=[]
            for child in children:
                try:
                    attach(job,child);known.add((child.pid,child.create_time()));verified+=1
                except (ProcessLookupError,psutil.NoSuchProcess):continue
                except OSError as exc:
                    # A console host or a child in the process of exiting can refuse a
                    # handle. Retain the root job, record the gap and retry next sample.
                    if child.is_running():
                        unavailable.append(dict(pid=child.pid,winerror=getattr(exc,'winerror',None)))
            unavailable_total+=len(unavailable)
            peak=max(peak,verified)
            info=dict(time=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),worker=pid,
                hard_cap_percent=percent,rate_readback=query_rate(job),verified_live_children=verified,
                peak_verified_children=peak,verified_processes=len(known),unavailable_children=unavailable,
                total_unavailable_observations=unavailable_total)
            temp=evidence.with_suffix('.part')
            temp.write_text(json.dumps(info,separators=(',',':')),encoding='utf8');os.replace(temp,evidence)
            time.sleep(3)
    finally:close(job)

if __name__=='__main__':monitor(int(sys.argv[1]),float(sys.argv[2]))
