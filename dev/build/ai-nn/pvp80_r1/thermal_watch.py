"""Apply Windows EcoQoS to this run and reduce active simulation CPU use while hot."""
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT=Path(__file__).resolve().parents[3]
DIR=ROOT/'test_results/ai-pvp80-r1/reinforce-economy'
NATIVE={ROOT/'test_results/ai-pvp80-r1/build/Release'/f'{n}.exe' for n in ('ranked_draft_room','event_match','reference_match','native_cold_export')}
NATIVE.add(DIR/'room/b/Release/fast_room.exe')
API=ct.WinDLL('kernel32',use_last_error=True)
def api(name,result,*args):
    f=getattr(API,name);f.argtypes=args;f.restype=result
    return f
open_process=api('OpenProcess',wt.HANDLE,wt.DWORD,wt.BOOL,wt.DWORD)
close=api('CloseHandle',wt.BOOL,wt.HANDLE)
set_info=api('SetProcessInformation',wt.BOOL,wt.HANDLE,ct.c_int,ct.c_void_p,wt.DWORD)
get_info=api('GetProcessInformation',wt.BOOL,wt.HANDLE,ct.c_int,ct.c_void_p,wt.DWORD)

def eco(pid):
    handle=open_process(0x0200|0x1000,False,pid)
    if not handle:return False
    try:
        state=(wt.DWORD*3)(1,1,1)
        if not set_info(handle,4,ct.byref(state),ct.sizeof(state)):return False
        actual=(wt.DWORD*3)(1,0,0)
        return bool(get_info(handle,4,ct.byref(actual),ct.sizeof(actual)) and actual[1]&actual[2]&1)
    finally:close(handle)

def observe(pid):
    root=psutil.Process(pid)
    cfg=json.loads((DIR/'runtime-limits.json').read_bytes())
    cpus=cfg['logical_cpus']
    latest=max(DIR.glob('*-dispatch.json'),key=lambda p:p.stat().st_mtime,default=None)
    hot=bool(latest and json.loads(latest.read_bytes()).get('thermal_hold'))
    seen=set();tagged=set();maximum=0;minimum=150;hot_entries=int(hot);hot_seconds=0.;peak_lanes=0
    last=time.monotonic();out=DIR/'thermal-observations.json'
    seen_before=tagged_before=0
    if out.exists():
        previous=json.loads(out.read_bytes())
        maximum=previous['max_gpu_c'];minimum=previous['min_gpu_c']
        peak_lanes=previous['peak_native'];hot_entries=previous['thermal_events']
        hot_seconds=previous['cooling_seconds'];seen_before=previous['native_processes_seen']
        tagged_before=previous['verified_ecoqos_processes']
    while root.is_running():
        cfg=json.loads((DIR/'runtime-limits.json').read_bytes())
        cpus=cfg['logical_cpus']
        try:children=root.children(recursive=True)
        except psutil.NoSuchProcess:break
        now=time.monotonic()
        if hot:hot_seconds+=now-last
        last=now
        try:
            c=int(subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu','--format=csv,noheader,nounits'],
                timeout=4,creationflags=subprocess.CREATE_NO_WINDOW).strip())
            maximum=max(c,maximum);minimum=min(c,minimum)
            next_hot=(c>cfg['gpu_resume_c']) if hot else (c>=cfg['gpu_pause_c'])
            hot_entries+=int(next_hot and not hot);hot=next_hot
        except (ValueError,OSError,subprocess.SubprocessError):c=None
        allowed=cpus[::2] if hot else cpus
        if hot and c is not None and c>=cfg['gpu_pause_c']+4:allowed=cpus[::4]
        active=0
        for p in children+[root]:
            try:
                exe=Path(p.exe());is_native=exe in NATIVE
                if not is_native and not exe.name.lower().startswith('python'):continue
                key=(p.pid,p.create_time())
                if key not in tagged and eco(p.pid):tagged.add(key)
                if is_native:
                    active+=1;seen.add(key)
                    if p.cpu_affinity()!=allowed:p.cpu_affinity(allowed)
            except (psutil.NoSuchProcess,psutil.AccessDenied,OSError):pass
        peak_lanes=max(peak_lanes,active)
        data=dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),gpu_c=c,max_gpu_c=maximum,min_gpu_c=minimum,
            cooling=hot,thermal_events=hot_entries,cooling_seconds=round(hot_seconds),active_native=active,
            peak_native=peak_lanes,active_cpu_ids=allowed,pause_at_c=cfg['gpu_pause_c'],resume_at_c=cfg['gpu_resume_c'],
            native_processes_seen=seen_before+len(seen),verified_ecoqos_processes=tagged_before+len(tagged))
        temp=out.with_suffix('.part');temp.write_text(json.dumps(data,separators=(',',':')),encoding='utf8');os.replace(temp,out)
        time.sleep(8)

if __name__=='__main__':observe(int(sys.argv[1]))
