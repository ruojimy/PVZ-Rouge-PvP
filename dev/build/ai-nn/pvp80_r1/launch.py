from experiment import OUT,HERE,sys,save,read,timestamp,disk,usage
from guard import new_job,finish_tree,awake,checked
import time
import shutil
import msvcrt
def main(script='experiment.py',phase=''):
    state=OUT/(phase+'storage.json')
    old=read(state) if state.exists() else {}
    peak=old.get('peak',0);floor=old.get('minimum_free',shutil.disk_usage(OUT).free)
    with (OUT/'driver.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        checked(awake(0x80000001))
        try:
            with (OUT/(phase+'progress.log')).open('ab') as log:
                job,proc=new_job([sys.executable,'-X','utf8',str(HERE/script)],log)
                try:
                    while proc.poll() is None:
                        used,free=disk()
                        if used>peak or free<floor or not state.exists():
                            peak=max(peak,used);floor=min(floor,free)
                            save(state,dict(time=timestamp(),peak=peak,minimum_free=floor))
                        time.sleep(3)
                    if proc.returncode:raise RuntimeError(('worker',proc.returncode))
                finally:
                    finish_tree(job,proc)
                    save(state,dict(time=timestamp(),peak=peak,minimum_free=floor,final=usage(OUT)))
        finally:awake(0x80000000)
if __name__=='__main__':main()
