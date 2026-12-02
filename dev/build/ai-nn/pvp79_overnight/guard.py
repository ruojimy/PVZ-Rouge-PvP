"""Bound one Windows process tree by wall clock and disk use, keeping committed results."""
from common import *
import ctypes as ct
from ctypes import wintypes as wt
import msvcrt
import shutil
import subprocess
import time
from tempfile import TemporaryDirectory

kernel=ct.WinDLL('kernel32',use_last_error=True)
def api(name,ret,*args):
    f=getattr(kernel,name);f.argtypes=args;f.restype=ret;return f
create=api('CreateJobObjectW',wt.HANDLE,wt.LPVOID,wt.LPCWSTR)
assign=api('AssignProcessToJobObject',wt.BOOL,wt.HANDLE,wt.HANDLE)
set_info=api('SetInformationJobObject',wt.BOOL,wt.HANDLE,ct.c_int,wt.LPVOID,wt.DWORD)
kill=api('TerminateJobObject',wt.BOOL,wt.HANDLE,wt.UINT)
close=api('CloseHandle',wt.BOOL,wt.HANDLE)
awake=api('SetThreadExecutionState',wt.DWORD,wt.DWORD)
size=ct.c_size_t
class Basic(ct.Structure):
    _fields_=[('process_time',ct.c_longlong),('job_time',ct.c_longlong),('flags',wt.DWORD),
              ('min_ws',size),('max_ws',size),('max_processes',wt.DWORD),('affinity',size),
              ('priority',wt.DWORD),('scheduling',wt.DWORD)]
class Extended(ct.Structure):
    _fields_=[('basic',Basic),('io_counters',ct.c_ulonglong*6),('process_memory',size),
              ('job_memory',size),('peak_process',size),('peak_job',size)]
def checked(v):
    if not v:raise ct.WinError(ct.get_last_error())
    return v
def new_job(argv,log,configure=None):
    handle=checked(create(None,None));p=None
    try:
        rule=Extended();rule.basic.flags=0x2000
        checked(set_info(handle,9,ct.byref(rule),ct.sizeof(rule)))
        if configure is not None:configure(handle)
        p=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW)
        checked(assign(handle,int(p._handle)))
        p.stdin.write(b'G');p.stdin.close()
        return handle,p
    except BaseException:
        if p is not None and p.poll() is None:p.kill();p.wait()
        close(handle);raise

def usage(folder):
    n=0
    for d,_,files in os.walk(folder):
        for f in files:
            try:n+=(Path(d)/f).stat().st_size
            except FileNotFoundError:pass
    return n
def disk_reason(used,free):
    # Leave 256 MiB for in-flight writes from the eight bounded workers.
    if used>=LIMIT-256*1024**2:return 'run_storage_limit'
    if free<=FLOOR+256*1024**2:return 'disk_free_floor'
    return ''
def clear_scratch():
    dest=WORK.resolve()
    if dest!=OUT.resolve()/'work' or dest.is_symlink():raise ValueError('unexpected scratch root')
    # A launcher may let a finishing native match outlive the Python parent.
    # Only reclaim simulations built for this run and reading this exact scratch tree.
    import psutil
    binary=(BUILD/'Release/event_match.exe').resolve()
    for proc in psutil.process_iter(['name','exe','cmdline']):
        try:
            if proc.info['name']!='event_match.exe' or not proc.info['exe'] or Path(proc.info['exe']).resolve()!=binary:continue
            args=proc.info['cmdline'] or []
            if '--corpus' not in args:continue
            if Path(args[args.index('--corpus')+1]).resolve().is_relative_to(dest):
                proc.kill();proc.wait(timeout=15)
        except psutil.NoSuchProcess:pass
    for attempt in range(30):
        try:
            if dest.exists():shutil.rmtree(dest)
            dest.mkdir();return
        except PermissionError:
            if attempt==29:raise
            time.sleep(.3)
def finish_tree(job,process):
    if job:
        checked(kill(job,0));close(job)
        process.wait(timeout=20)
def main():
    lock=(OUT/'guard.lock').open('a+b')
    lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    handle=None;worker=None;log=None;reason='deadline';attempts=0;last_start=0.;next_start=0.
    checked(awake(0x80000001))
    try:
        while time.time()<END:
            used=usage(OUT);free=shutil.disk_usage(OUT).free
            paused=disk_reason(used,free)
            if handle and (paused or worker.poll() is not None):
                rc=worker.poll();finish_tree(handle,worker);handle=None
                log.close();log=None;clear_scratch()
                next_start=time.time()+min(180,10*max(1,attempts))
                save(OUT/'last-interruption.json',dict(at=timestamp(),reason=paused or 'worker_exit',returncode=rc))
            if not handle and not paused and time.time()>=next_start and time.time()<END:
                clear_scratch()
                if time.time()-last_start>300:attempts=0
                attempts+=1;last_start=time.time()
                path=OUT/'worker.log'
                if path.exists():os.replace(path,OUT/'previous-worker.log')
                log=path.open('wb')
                handle,worker=new_job([sys.executable,'-u','-X','utf8',str(HERE/'worker.py'),'--guarded'],log)
            save(OUT/'status.json',dict(at=timestamp(),state='training' if handle else paused or 'retrying',
                 guard_pid=os.getpid(),worker_pid=worker.pid if handle else None,deadline='2026-12-01T10:00:00+08:00',
                 bytes_used=used,free_bytes=free,limit_bytes=LIMIT,free_floor_bytes=FLOOR))
            time.sleep(max(0,min(5,END-time.time())))
    except BaseException:
        reason='guard_error';raise
    finally:
        finish_tree(handle,worker)
        if log:log.close()
        clear_scratch();awake(0x80000000)
        st=read(OUT/'state.json') if (OUT/'state.json').exists() else {}
        latest=read(OUT/'latest.json') if (OUT/'latest.json').exists() else {}
        save(OUT/'status.json',dict(at=timestamp(),state=reason,worker_pid=None,bytes_used=usage(OUT),
             free_bytes=shutil.disk_usage(OUT).free,completed_waves=st.get('wave',0),latest_fit=latest.get('wave',0)))
        save(OUT/'final.json',dict(at=timestamp(),reason=reason,last_completed=st.get('wave',0),latest_fit=latest.get('wave',0),
             training_stats=latest.get('stats',{}),last_evaluation=(st.get('history') or [None])[-1],
             completed_training_openings=len(list((OUT/'train').glob('*.json.gz')))))
        lock.close()

def selftest():
    import psutil
    assert disk_reason(LIMIT,100*GIB) and disk_reason(0,FLOOR) and not disk_reason(0,100*GIB)
    with TemporaryDirectory(dir=OUT) as tmp:
        marker=Path(tmp)/'pid'
        cmd='import sys,subprocess,time,pathlib;sys.stdin.buffer.read(1);p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"]);pathlib.Path(sys.argv[1]).write_text(str(p.pid));time.sleep(60)'
        with open(os.devnull,'wb') as log:
            h,p=new_job([sys.executable,'-c',cmd,str(marker)],log)
            try:
                for _ in range(100):
                    if marker.exists() and marker.stat().st_size:break
                    time.sleep(.05)
                child=int(marker.read_text())
            finally:finish_tree(h,p)
            for _ in range(40):
                if not psutil.pid_exists(child):break
                time.sleep(.05)
            assert not psutil.pid_exists(child)
    save(OUT/'guard-test.json',dict(at=timestamp(),descendant_termination=True,disk_thresholds=True))
if __name__=='__main__':
    if '--test' in sys.argv:selftest()
    else:main()
