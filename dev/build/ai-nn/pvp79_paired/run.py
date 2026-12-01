"""Execute resumable finite stages with a Windows job-object storage watchdog."""
from setup_study import *
from guard import new_job,finish_tree,usage,disk_reason,awake,checked
from common import timestamp
import time

def child():
    import matches,paired_fit,report
    for stage in ['match','augment','fit','natural','pair-blind','report']:
        guard_disk()
        print(timestamp(),stage,flush=True)
        if stage=='fit':
            if not (OUT/'fit.json').exists():paired_fit.fit()
        elif stage=='report':report.main()
        else:matches.main(stage)
def main():
    extra='--extra' in sys.argv
    ready=[OUT/'results.json',OUT/'extra-plan.json',OUT/'disk.json'] if extra else [OUT/'plan.json']
    while not all(p.exists() for p in ready):
        guard_disk();time.sleep(5)
    peak=0;minimum=shutil.disk_usage(OUT).free
    checked(awake(0x80000001))
    try:
        with (OUT/'matches.log').open('ab') as log:
            handle,proc=new_job([sys.executable,'-X','utf8',str(Path(__file__).resolve()),'--child']+(['--extra'] if extra else []),log)
            try:
                while proc.poll() is None:
                    used=usage(OUT);free=shutil.disk_usage(OUT).free
                    peak=max(peak,used);minimum=min(minimum,free);reason=disk_reason(used,free)
                    if reason:raise RuntimeError(reason)
                    time.sleep(3)
                if proc.returncode:raise RuntimeError(('worker',proc.returncode))
            finally:
                finish_tree(handle,proc)
                save(OUT/('extra-disk.json' if extra else 'disk.json'),dict(time=timestamp(),sampled_peak_bytes=peak,minimum_free_bytes=minimum,
                    poll_seconds=3,final_bytes=usage(OUT),scratch=list(str(p) for p in WORK.iterdir())))
    finally:awake(0x80000000)
if __name__=='__main__':
    if '--child' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':
            if '--extra' in sys.argv:
                from extra_decks import evaluate
                evaluate()
            else:child()
    else:main()

