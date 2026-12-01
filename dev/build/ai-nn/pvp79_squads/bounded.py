from study import *
from guard import new_job,finish_tree,awake,checked
import time
def main(name):
    checked(awake(0x80000001))
    progress=OUT/(name+'-storage.json')
    try:last=read(progress) if progress.exists() else {}
    except (ValueError,OSError):last={}
    previous=OUT/(name+'-disk.json')
    if previous.exists():
        prev=read(previous)
        last['peak']=max(last.get('peak',0),prev['peak'])
        last['min_free']=min(last.get('min_free',prev['min_free']),prev['min_free'])
    peak=last.get('peak',0);minimum=last.get('min_free',shutil.disk_usage(OUT).free)
    try:
        with (OUT/(name+'.log')).open('ab') as log:
            h,p=new_job([sys.executable,'-X','utf8',str(SRC/'bounded.py'),'--child',name],log)
            try:
                while p.poll() is None:
                    size,free=disk();peak=max(peak,size);minimum=min(minimum,free)
                    if peak==size or minimum==free or not progress.exists():
                        save(progress,dict(time=timestamp(),peak=peak,min_free=minimum))
                    time.sleep(2)
                if p.returncode:raise RuntimeError((name,p.returncode))
            finally:
                finish_tree(h,p)
                save(OUT/(name+'-disk.json'),dict(time=timestamp(),peak=peak,min_free=minimum,final=usage(OUT)))
    finally:awake(0x80000000)
if __name__=='__main__':
    if '--child' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':
            import importlib
            importlib.import_module(sys.argv[-1]).main()
    else:main(sys.argv[-1])

