"""Resume the measured PvP80 experiments under the eight-lane cooling profile."""
from pathlib import Path
import subprocess
import sys
import time

import psutil
from cool_pool import DIR,LIMITS,gpu_temperature,restrict_worker
from experiment import save,read,timestamp

def main():
    cfg=read(LIMITS);restrict_worker(cfg)
    hold=DIR/'thermal-hold.json'
    stages=[('economy_rl.py',DIR/'results.json'),('combat_followup.py',DIR/'combat/results.json'),
            ('verify_reinforced.py',DIR/'verification.json')]
    for script,output in stages:
        attempt=0
        while not output.is_file():
            if hold.exists():return
            # Let pressure from other applications subside before importing a training worker.
            ready=0
            while ready<2:
                if hold.exists():return
                cfg=read(LIMITS)
                mem=psutil.virtual_memory().available/2**30;temp=gpu_temperature()
                ready=ready+1 if mem>=cfg['start_ram_gib'] and (temp is None or temp<=cfg['gpu_resume_c']) else 0
                save(DIR/'continuation.json',dict(time=timestamp(),stage=script,status='waiting_to_start',
                    available_ram_gib=mem,gpu_c=temp,cap=cfg['max_workers']))
                if ready<2:time.sleep(6)
            if hold.exists():return
            attempt+=1
            log=DIR/('continuation-'+Path(script).stem+f'-{attempt}.log')
            save(DIR/'continuation.json',dict(time=timestamp(),stage=script,status='running',cap=cfg['max_workers']))
            with log.open('ab') as out:
                proc=subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).with_name(script))],
                    stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            if hold.exists():return
            if proc.returncode==0 and output.is_file():continue
            tail=log.read_bytes()[-1800:].decode('utf8','replace')
            if 'MemoryError' in tail:
                print(timestamp(),script,'yielded to external memory pressure; recovering saved games',flush=True)
                time.sleep(12)
                continue
            raise RuntimeError((script,proc.returncode,tail))
    save(DIR/'continuation.json',dict(time=timestamp(),status='complete',cap=cfg['max_workers']))
    print(timestamp(),'verified all training and blind matches',flush=True)

if __name__=='__main__':main()
