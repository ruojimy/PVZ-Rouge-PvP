"""Independent local scheduler. Only send the selected freezes to the private Drive."""
from campaign_coordinator import *
import msvcrt, traceback
run=Path(sys.argv[1]).resolve()
if (run/'LOCAL-HOLD.json').exists():raise SystemExit('Thermal hold: no local fallback')
lock=(run/'coordinator.lock').open('a+b')
lock.seek(0)
msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
plan=read(run/'plan.json')
end=datetime.fromisoformat(plan['deadline']).timestamp()
assert end==datetime.fromisoformat('2026-12-25T15:00:00+08:00').timestamp()
save(run/'local-fallback-enabled.json',{'reason':'No verified L4 delivery or current transfer reservation. Reuse complete P3.'})
def sync(rnd):
    # Run Drive access outside both training lanes. A hung mount cannot block the watchdog.
    proc=subprocess.run([sys.executable,'-B',str(HERE/'bridge.py'),str(rnd)],capture_output=True,text=True,timeout=45)
    if proc.returncode:raise RuntimeError(proc.stderr[-500:])
def tick():
    status=read(run/'status.json')
    remaining=end-time.time()
    rounds=sorted(run.glob('round[0-9][0-9]'))
    errors=[]
    for rnd in rounds:
        try:
            n=int(rnd.name[5:])
            if remaining>1000:publish_ready(run,rnd,n)
            ready=rnd/'cloud-ready.json'
            if not ready.exists():continue
            if not (rnd/'cloud-verified.json').exists() and not (rnd/'local-fallback-queued.json').exists():
                lease=rnd/'cloud-transfer-lease.json'
                if not lease.exists():
                    t=datetime.fromisoformat(read(ready)['time']).timestamp()
                    until=datetime.fromisoformat('2026-12-24T23:24:00+08:00').timestamp() if n<=2 else 0
                    if n>2:
                        for h in (5,11):
                            wake=datetime.fromisoformat(f'2026-12-25T{h:02d}:00:00+08:00').timestamp()
                            if wake-3300<=t<=wake+600:until=wake+1500
                    save(lease,{'expires':datetime.fromtimestamp(until or t).astimezone().isoformat(),'stage':bool(until)})
                if read(lease).get('stage'):
                    try:sync(rnd)
                    except Exception as e:errors.append([rnd.name,'sync',repr(e)])
                local_fallback(run,rnd,n,end-time.time())
            if (rnd/'local-fallback-queued.json').exists() and (rnd/'published.json').exists() and not (rnd/'retired.json').exists():
                try:sync(rnd)
                except Exception as e:errors.append([rnd.name,'retire',repr(e)])
            followup(run,rnd,n,end-time.time(),status)
        except Exception as e:
            errors.append([rnd.name,repr(e)])
            traceback.print_exc()
    fresh=shard_records(COLLECT_FOLDER)
    total=sum(k for p,k in fresh)
    latest=read(rounds[-1]/'round-plan.json')
    n=len(rounds)
    if n<18 and remaining>2700 and total-latest['new_corpus_available']>=1250:
        batch=[];budget=22000
        for p,k in reversed(fresh):
            if k<=budget:batch.append((p,k));budget-=k
        prepare_round(run,n+1,batch[::-1],total)
    save(run/'coordinator-status.json',{'time':timestamp(),'deadline':plan['deadline'],'state':'running','total_r4_committed':total,'rounds':n,'errors':errors})
while time.time()<end:
    try:tick()
    except Exception:traceback.print_exc()
    time.sleep(max(0,min(30,end-time.time())))
for _ in range(90):
    if read(run/'status.json').get('state')=='stopped':break
    time.sleep(1)
finalize(run)
save(run/'coordinator-status.json',{'time':timestamp(),'state':'stopped','deadline':plan['deadline'],'summary':str(run/'campaign-summary.json')})
