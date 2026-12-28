"""Bounded restart for transient supervisor exits. The supervisor owns the exclusive lock and kill-on-close job handles."""
import datetime as dt, json, sys, time, subprocess
from pathlib import Path
run=Path(sys.argv[1]).resolve()
if (run/'LOCAL-HOLD.json').exists():raise SystemExit('Thermal hold: no local training')
end=dt.datetime.fromisoformat(json.loads((run/'plan.json').read_text('utf-8'))['deadline']).timestamp()
for attempt in range(8):
    if time.time()>=end:break
    rc=subprocess.call([sys.executable,'-B','-u','-X','utf8',str(Path(__file__).with_name('campaign_supervisor.py')),'run','--run',str(run)])
    if not rc or time.time()>=end:break
    print(dt.datetime.now().isoformat(), 'supervisor exit',rc, 'restart',attempt+1,flush=True)
    time.sleep(min(120,10*(1+attempt)))
