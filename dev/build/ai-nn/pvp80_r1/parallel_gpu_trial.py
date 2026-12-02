"""A matched 16-lane trial under the final three-core budget; scores and resources are recorded separately."""
from pathlib import Path
import os
import sys
import time
import psutil
import experiment as e
import cool_pool as pool
from build_fast_room import EXE
from cpu_budget import configure_job
from guard import new_job, finish_tree

BASE_DIR = e.OUT / 'reinforce-economy'
ROOT = BASE_DIR / 'speed-gpu-16'
GLOBAL_LIMITS = BASE_DIR / 'runtime-limits.json'
NATIVE = {'fast_room.exe', 'event_match.exe', 'native_cold_export.exe'}


def worker(mode, dest):
    pool.DIR, pool.LIMITS = dest, dest / 'limits.json'
    cfg = e.read(pool.LIMITS)
    pool.restrict_worker(cfg)
    e.WORK = dest / 'scratch'
    e.prepare()
    assert e.NATIVE_BUDGET and e.sha(EXE) == e.read(BASE_DIR/'room/build.json')['exe']
    reference = e.read(BASE_DIR / 'speed-final-8/result.json')
    assert reference['weights'] == e.sha(e.SHIPPED)
    checks = {r['seed']:r['digest'] for r in reference['verified']}
    rows = [e.get(e.OUT/'draft-branches/receipts'/f'train-{i:02}.gz') for i in range(24)]
    assert len(checks) == len(rows) == 24 and {r['seed'] for r in rows} == set(checks)
    scorer = None
    setup = time.perf_counter()
    if mode.startswith('gpu'):
        from live_batch_draft import LiveBatchDraft
        scorer = LiveBatchDraft(*e.BASE, temperature_limit=cfg['gpu_pause_c'])
    setup_seconds = time.perf_counter() - setup
    def play(row):
        builtin = ['plant'] if row['foe'] == 'r22' else []
        sc, err = e.draft_api.draft(row['seed'], *e.BASE, builtin, 'top8', fast_room=EXE, gpu_ranker=scorer)
        assert not err and sc == row['openings']['sample'], (row['seed'],err)
        with e.games.corpus(sc) as p:
            result = e.game(p, sc, e.SHIPPED, row['results']['sample']['pure'], 1200)
        assert result == row['results']['sample'] and result['digest'] == checks[row['seed']]
        return dict(seed=row['seed'], digest=result['digest'], neural=sum(a['side'] not in builtin for a in sc['sampling']))
    e.save(dest/'active.json', dict(name='same-24',time=e.timestamp()))
    start = time.perf_counter()
    try:
        complete = pool.collect(play, [(r,) for r in rows], cfg['max_workers'])
    finally:
        if scorer is not None:scorer.close()
    elapsed = time.perf_counter()-start
    assert len(complete)==24 and not any(p.is_file() for p in e.WORK.rglob('*'))
    measured = e.read(dest/'same-24-dispatch.json')
    report = scorer.report() if scorer else None
    if report:assert report['scored_actions']==sum(r['neural'] for r in complete)
    e.save(dest/'result.json',dict(time=e.timestamp(),mode=mode,lanes=cfg['max_workers'],version=e.VERSION,model=e.sha(e.SHIPPED),
        verified=complete,reference=e.sha(BASE_DIR/'speed-final-8/result.json'),draft_actions=720,
        neural_actions=sum(r['neural'] for r in complete),elapsed_seconds=elapsed,
        gpu_setup_seconds=setup_seconds,rate=60*len(complete)/elapsed,dispatch=measured,gpu=report))


def supervise(mode):
    from gpu_refine import Sensor
    config = e.read(GLOBAL_LIMITS)
    assert config['logical_cpus']==[2,8,18] and config['job_cpu_percent']==12.5 and config['gpu_pause_c']==80
    dest = ROOT / mode
    dest.mkdir(parents=True,exist_ok=True)
    if (dest/'result.json').is_file() and (dest/'telemetry.json').is_file():return
    e.save(dest/'limits.json',dict(config,max_workers=8 if mode=='gpu8' else 16))
    sensor = Sensor(config['gpu_pause_c'])
    sensor.gate()
    while psutil.virtual_memory().available < config['start_ram_gib']*2**30:time.sleep(2)
    peak = 0
    process_times = {}
    used,free=e.disk()
    disk_peak,free_min=used,free
    last_disk=0
    min_ram=psutil.virtual_memory().available
    with (dest/'run.log').open('ab') as log:
        job,child = new_job([psutil.Process().exe(),'-u','-X','utf8',str(Path(__file__).resolve()),mode,'--worker'],
            log,configure=lambda h:configure_job(h,config))
        root=psutil.Process(child.pid)
        try:
            while child.poll() is None:
                mem=psutil.virtual_memory().available
                min_ram=min(min_ram,mem)
                if mem<1.25*2**30:raise MemoryError('physical RAM reserve reached')
                if time.monotonic()-last_disk>4:
                    used,free=e.disk();disk_peak=max(disk_peak,used);free_min=min(free_min,free);last_disk=time.monotonic()
                sensor.gate()
                live=0
                for p in root.children(recursive=True):
                    try:
                        name=p.name().lower()
                        if name in NATIVE:
                            assert set(p.cpu_affinity())<=set(config['logical_cpus'])
                            t=p.cpu_times()
                            process_times[(name,p.pid,p.create_time())]=t.user+t.system
                            live+=1
                    except psutil.NoSuchProcess:pass
                peak=max(peak,live)
                time.sleep(.5)
            if child.returncode:raise RuntimeError((child.returncode,(dest/'run.log').read_bytes()[-2500:].decode('utf8','replace')))
        finally:finish_tree(job,child)
    samples=sensor.samples
    e.save(dest/'telemetry.json',dict(samples=len(samples),peak_native=peak,min_ram_gib=min_ram/2**30,
        max_gpu_c=max(s[1] for s in samples),max_board_utilization=max(s[2] for s in samples),
        mean_board_utilization=sum(s[2] for s in samples)/len(samples),gpu_pauses=sensor.pauses,
        sampled_native_cpu_seconds={name:sum(t for (kind,_,_),t in process_times.items() if kind==name) for name in sorted(NATIVE)},
        peak_study_bytes=disk_peak,min_free_gib=free_min/2**30))
    print(mode,e.read(dest/'result.json')['rate'],peak,flush=True)


if __name__=='__main__':
    mode=sys.argv[1]
    if mode not in ('cpu','gpu','gpu8'):raise ValueError(mode)
    if '--worker' in sys.argv:
        if sys.stdin.buffer.read(1)==b'G':worker(mode,ROOT/mode)
    else:supervise(mode)
