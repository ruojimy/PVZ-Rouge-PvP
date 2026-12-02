"""Measure active CPU time and read back the study's actual native CPU masks."""
from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import time
import psutil

DIR = Path(__file__).resolve().parents[3] / 'test_results/ai-pvp80-r1/reinforce-economy'


def read(name):
    return json.loads((DIR / name).read_bytes())


def save(name, row):
    dest = DIR / name
    temp = dest.with_suffix('.sample-part')
    temp.write_text(json.dumps(row, separators=(',', ':')), encoding='utf8')
    os.replace(temp, dest)


def measure():
    cap = read('combat-cpu-cap.json')
    limits = read('runtime-limits.json')
    worker = psutil.Process(cap['worker'])
    supervisor, coordinator = worker.parent(), worker.parent().parent()
    thermal = [p for p in psutil.process_iter(['name', 'cmdline'])
        if (p.info['name'] or '').lower().startswith('python') and
        any(Path(a).name == 'thermal_watch.py' for a in p.info['cmdline'] or [])]
    assert cap['affinity_mask'] == sum(1 << i for i in limits['logical_cpus'])
    before, start = time.time(), time.monotonic()
    previous, total, masks = {}, defaultdict(float), {}
    native_names = {'event_match.exe', 'reference_match.exe', 'native_cold_export.exe', 'fast_room.exe', 'ranked_draft_room.exe'}
    cpu_ids = limits['logical_cpus']
    peak, samples = 0, 0
    psutil.cpu_percent(None)
    while time.monotonic() - start < 50:
        children = worker.children(recursive=True)
        tree = [('training', p) for p in [worker] + children]
        tree.extend(('safety_and_scheduler', p) for p in [supervisor, coordinator] + thermal)
        for monitor in thermal:
            tree.extend(('safety_and_scheduler', p) for p in monitor.children(recursive=True))
        native = 0
        for role, process in tree:
            try:
                with process.oneshot():
                    key = process.pid, process.create_time()
                    cpu = process.cpu_times()
                    value = cpu.user + cpu.system
                    if role == 'training' and process.name().lower() in native_names:
                        affinity = process.cpu_affinity()
                        assert set(affinity) <= set(cpu_ids), (key, affinity, cpu_ids)
                        native += 1
                        masks[key] = affinity
                initial = previous.get(key, 0 if key[1] >= before else value)
                total[role] += max(0, value - initial)
                previous[key] = value
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        peak = max(peak, native)
        samples += 1
        time.sleep(.8)
    duration = time.monotonic() - start
    pct = {k: 100*v/duration/psutil.cpu_count() for k,v in total.items()}
    result = dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),
        duration_s=duration, samples=samples, host_pct=psutil.cpu_percent(None),
        task_pct_by_role=pct, task_combined_pct=sum(pct.values()), job_initial_readback=cap,
        native_processes_verified=len(masks), peak_simultaneous_native=peak,
        distinct_native_affinity=[list(mask) for mask in sorted({tuple(v) for v in masks.values()})],
        method='0.8s snapshots; process CPU time, with partial coverage of short-lived children. Aggregate job CPU and mask are read back separately inside the simulation worker.')
    save('combat-live-computation.json', result)
    print(json.dumps(result), flush=True)

    phases = {}
    while worker.is_running():
        name = read('active.json')['name']
        path = DIR / (name + '-dispatch.json')
        if path.exists():
            dispatch = read(path.name)
            if dispatch.get('pid') == worker.pid and dispatch.get('job_affinity_mask') == cap['affinity_mask']:
                phase = phases.setdefault(name, dict(observations=0))
                phase.update(observations=phase['observations']+1, last=dispatch)
                save('combat-job-accounting.json', phases)
        time.sleep(3)


if __name__ == '__main__':
    measure()
