from campaign_coordinator import *
from campaign_supervisor import Job, psutil, GIB
import msvcrt, traceback
run=Path(sys.argv[1]).resolve()
if (run/'LOCAL-HOLD.json').exists():raise SystemExit('Thermal hold: no local simulation')
lock=(run/'analysis.lock').open('a+b')
lock.seek(0)
msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
plan=read(run/'plan.json')
end=datetime.fromisoformat(plan['deadline']).timestamp()
path=run/'analysis-status.json'
results=read(path)['tasks'] if path.exists() else {}
def prep():
    probe=run.parent/'codex-20261224-lineup-functions/combat-probe/build/Release/event_match.exe'
    assert file_sha(probe).lower()=='cfba04064d7bf16afdc711a5b8f22d3adb78c4a71b9ba48e8caea24b5c95391b'
    base=reserve_eval_seeds(run,run,95,64,'reserve25')
    anchor=R3/'league/shipped-r4.json'
    queue(run,'21-reserve-add25',[HERE/'eval_league_r4.py','--candidate',anchor,'--anchor',anchor,'--out',run/'reserve25',
            '--pairs','64','--sides','plant','--workers','3','--seed-base',str(base),'--reserve-probe-exe',probe,
            '--reserve-add','25','--seal-label',run.name+'-reserve25'],4.8)
    seed=reserve_eval_seeds(run,run,96,3000,'fork')
    for i in range(12):
        queue(run,f'28-fork-{i:02d}',[HERE/'fork_probe.py',run,str(seed),str(i)],4.9)
def flush():
    save(path,{'time':timestamp(),'deadline':plan['deadline'],'task':name if job else None,'tasks':results,'pid':os.getpid()})
name=None
job=None
last=0
resume=0
prep()
try:
    while time.time()<end:
        try:
            st=read(run/'status.json')
            now=time.time()
            free=psutil.virtual_memory().available/GIB
            safe=(st['state']=='running' and now-datetime.fromisoformat(st['time']).timestamp()<25
                  and st['cpu_c']<95 and st['gpu_c']<87 and free>=3.7 and st['free_disk_gib']>40)
            if job and job.proc.poll() is not None:
                rc=job.proc.returncode
                job.stop();job=None
                results[name].update(rc=rc,time=timestamp(),result='complete' if rc==0 else 'failed')
                print(timestamp(),name,rc,flush=True)
                flush()
            if job and not safe:
                job.stop();job=None;resume=now+50
                results[name].update(time=timestamp(),result='paused')
                flush()
            if not job and safe and now>=resume and st['cpu_c']<89 and st['gpu_c']<83:
                files=sorted((run/'analysis-queue').glob('*.json'),key=lambda p:(0 if p.name.startswith(('20-','40-','41-')) else 1 if p.name.startswith(('21-','28-fork-00','30-')) else 2,p.name))
                for file in files:
                    spec=read(file)
                    info=results.get(spec['id'],{})
                    if info.get('result')=='complete' or (info.get('result')=='failed' and info.get('failures',0)>=2):continue
                    if free<spec['min_ram'] or not Path(spec['argv'][0]).exists():continue
                    name=spec['id']
                    job=Job('task',file,run/'logs'/f'{name}.log',plan['collection_cpus'],8.33)
                    results[name]=dict(result='running',pid=job.proc.pid,time=timestamp(),failures=info.get('failures',0)+(info.get('result')=='failed'))
                    print(timestamp(),name,job.proc.pid,flush=True)
                    flush();break
            if now-last>15:flush();last=now
        except Exception:
            traceback.print_exc()
            if job:job.stop();job=None
            resume=time.time()+30
        time.sleep(max(0,min(2,end-time.time())))
finally:
    if job:
        job.stop();job=None
        results[name].update(result='stopped_at_deadline',time=timestamp())
    flush()
