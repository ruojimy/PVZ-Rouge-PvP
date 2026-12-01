from joint_env import *
import importlib
from guard import new_job,finish_tree,awake,checked
import time,msvcrt
def child():
    from joint_run import freeze,train,export
    initialize();freeze()
    if not (OUT/'freeze.json').exists():export(train())
    from joint_eval import evaluate,report
    evaluate();report()
def main():
    lock=(OUT/'driver.lock').open('a+b');lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    dest=OUT/'storage.json'
    prev=read(dest) if dest.exists() else {}
    peak=prev.get('peak',0);floor=prev.get('minimum_free',shutil.disk_usage(OUT).free)
    checked(awake(0x80000001))
    try:
        with (OUT/'progress.log').open('ab') as log:
            handle,proc=new_job([sys.executable,'-X','utf8',str(SRC/'joint_driver.py'),'--child'],log)
            try:
                while proc.poll() is None:
                    used,free=disk()
                    if used>peak or free<floor or not dest.exists():
                        peak=max(peak,used);floor=min(floor,free)
                        save(dest,dict(time=timestamp(),peak=peak,minimum_free=floor))
                    time.sleep(3)
                if proc.returncode:raise RuntimeError(('experiment process',proc.returncode))
            finally:
                finish_tree(handle,proc);save(dest,dict(time=timestamp(),peak=peak,minimum_free=floor,final=usage(OUT)))
    finally:awake(0x80000000);lock.close()
if __name__=='__main__':
    if '--child' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':child()
    else:main()

