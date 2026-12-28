"""Run one campaign child after the Windows Job Object has been attached."""
import json
import os
from pathlib import Path
import subprocess
import sys
import types

ready = os.environ.pop('PVP83_CAMPAIGN_WORKER_READY', None)
if ready:
    path = Path(ready)
    staging = path.with_suffix('.part')
    staging.write_text(str(os.getpid()), encoding='ascii')
    os.replace(staging, path)
if sys.stdin.buffer.read(1) != b'G':
    raise SystemExit('Supervisor handshake missing')

ROOT = Path(__file__).resolve().parents[3]
R3 = Path(os.environ.get('PVZ_AI_STUDY', str(ROOT / 'test_results/ai-pvp83-r3'))).resolve()
mode, planfile = sys.argv[1:3]
plan = json.loads(Path(planfile).read_text(encoding='utf-8'))
if mode == 'collect':
    # Freeze each block's league and scratch location; preserve earlier agent status.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.modules['sync_status'] = types.SimpleNamespace(refresh=lambda **kwargs: None)
    if R3.name == 'ai-pvp83-r4':
        import verify_and_collect_r4 as collector
    else:
        import verify_and_collect_r3 as collector
    collector.LEAGUE_DIR = Path(plan['league'])
    collector.LIMITS_PATH = Path(plan['limits'])
    collector.SCRATCH_ROOT = Path(plan['scratch'])
    collector.SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    (collector.SCRATCH_ROOT/'isolated-user').mkdir(exist_ok=True)
    collector.do_collect(plan['run_name'], plan['count'], plan['seed_base'], int(sys.argv[3]),
                         plan['chunk_size'], 'r4-collect' if R3.name=='ai-pvp83-r4' else 'r3-collect', meta_frac=plan['meta_frac'],
                         exploration_profile=plan.get('collection_profile', plan.get('exploration_profile','legacy')))
elif mode == 'task':
    argv = plan['argv']
    allowed = {'replicate.py','prepare_bundle.py', 'prepare_local_decisions.py', 'trainer_v2.py',
               'gate0_native_verify.py', 'eval_league_r3.py', 'eval_league_r4.py', 'fork_probe.py'}
    script = Path(argv[0]).resolve()
    if script.name not in allowed or not script.is_relative_to(ROOT.resolve()):
        raise SystemExit(f'Unrecognized campaign task: {script}')
    if script.name in ('gate0_native_verify.py', 'eval_league_r3.py', 'eval_league_r4.py', 'fork_probe.py'):
        import psutil
        campaign = json.loads((Path(planfile).parent.parent/'plan.json').read_text(encoding='utf-8'))
        process = psutil.Process()
        process.cpu_affinity(campaign['collection_cpus'])
        process.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    destination = None
    if script.name == 'prepare_bundle.py':
        # An interrupted freeze must never overwrite a previously committed input.
        import time
        argv = list(argv)
        idx = argv.index('--out') + 1
        destination = Path(argv[idx]).resolve()
        campaign_root = Path(planfile).resolve().parent.parent
        if not destination.is_relative_to(campaign_root):
            raise ValueError('Prepared input must stay within its campaign')
        if (destination/'bundle-receipt.json').exists():
            raise SystemExit(0)
        staging = destination.with_name(destination.name+'.pending').resolve()
        if not staging.is_relative_to(campaign_root):
            raise ValueError('Unexpected staging location')
        if staging.exists():
            staging.rename(staging.with_name(staging.name+f'-interrupted-{time.time_ns()}'))
        argv[idx] = str(staging)
    python = os.environ.get('PVP83_CAMPAIGN_PYTHON_EXE', sys.executable)
    rc = subprocess.run([python, '-u', '-X', 'utf8', *argv], cwd=ROOT,
                        creationflags=subprocess.CREATE_NO_WINDOW).returncode
    if rc == 0 and destination is not None:
        assert (staging/'bundle-receipt.json').is_file() and not destination.exists()
        staging.rename(destination)
    if rc==0 and script.name=='trainer_v2.py':
        output=Path(argv[argv.index('--output')+1])
        if output.name=='heads-control' and '0900-roles' in str(output):
            receipt=json.loads((output/'run-receipt.json').read_text('utf-8'))
            if receipt.get('jobs_complete')!=['P3_r4_focus_st5']:raise RuntimeError('Incomplete control output')
            from enqueue_replicates import enqueue
            enqueue(output.parent)
        elif output.name=='heads':
            receipt=json.loads((output/'run-receipt.json').read_text('utf-8'))
            if set(receipt['jobs_complete'])!=set(receipt['jobs_requested']):raise RuntimeError('Incomplete local recovery')
    raise SystemExit(rc)
else:
    raise SystemExit(f'Unknown worker mode: {mode}')
