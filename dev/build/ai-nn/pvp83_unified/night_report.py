"""Night cross-floor run report: python night_report.py RUN_DIR [--last N]"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault('PVP80_STUDY_OUT', 'C:/Users/xiech/Downloads/PVZ_rougePvP_native/test_results/ai-pvp82-r2')
os.environ.setdefault('PVP80_VERSION', '1.6.0.82-typed.20261205-r2')
sys.path.insert(0, str(Path(__file__).resolve().parent))
_run = Path(sys.argv[1])
if (_run / 'launch.cmd').exists():   # take the run's own UNIFIED_* settings (layout, gate, base, init center ...)
    for _l in (_run / 'launch.cmd').read_text().splitlines():
        if _l.startswith('set UNIFIED_') and 'FREEZE' not in _l and 'BLIND_PAIRS' not in _l:
            _k, _v = _l[4:].split('=', 1);os.environ[_k] = _v
os.environ.setdefault('UNIFIED_LAYOUT', 'cross')
import numpy as np  # noqa: E402
import unified_study as u  # noqa: E402

run = Path(sys.argv[1]);last = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[2] == '--last' else 3
rounds = sorted(p for p in run.glob('round-*') if p.is_dir())
tot = {}
for r in rounds:
    if (r / 'result.json').exists():
        res = json.loads((r / 'result.json').read_text())
        for k, v in res['blind'].items():
            t = tot.setdefault(k, [0, 0, 0, 0])
            t[0] += v['pairs'];t[1] += v['candidate_only'];t[2] += v['shipped_only'];t[3] += v['timeouts'][1] - v['timeouts'][0]
print('rounds', len(rounds), 'with result', sum((r / 'result.json').exists() for r in rounds))
print('cumulative blind (pairs, candidate_only, shipped_only, timeout delta):', tot)
for r in rounds[-last:]:
    print('==', r.name)
    if (r / 'refit.json').exists():
        ref = json.loads((r / 'refit.json').read_text())
        for s, v in ref.get('stats', {}).items():
            print(' ', s, 'nonzero', v['nonzero'], 'step', round(v['step_norm'], 3), 'center', round(v['center_norm'], 3),
                  'foes', {k: (round(x[0], 2) if x[0] is not None else None) for k, x in v['foes'].items()})
        if ref.get('frozen'):print('  frozen')
    if (r / 'center.json').exists():
        c = json.loads((r / 'center.json').read_text())
        base = u.base_bundle()
        for s in u.SIDES:
            net = u.apply(base['battle'][s], np.asarray(c['theta'][s]));cz = net['move'].get('cross')
            if getattr(u, 'EVENT', False):
                ev, eb = net['event'], base['battle'][s]['event']
                d = lambda k: round(float(np.linalg.norm(np.asarray(ev[k], float) - np.asarray(eb[k], float))), 3)
                print(' ', s, 'event |dw2|', d('w2'), '|db2|', d('b2'), '|db1|', d('b1'), 'margin', round(ev['margin'], 3),
                      'b2', [round(x, 2) for x in ev['b2']][:3])
            if cz:
                print(' ', s, 'threshold', round(cz['threshold'], 3), 'travel', round(cz['travel'], 4), 'w', [round(x, 2) for x in cz['w']], 'gate', cz.get('floor_gate'))
    if (r / 'collect.gz').exists():
        rows = u.e.get(r / 'collect.gz')
        for s in u.SIDES:
            m = [x['game']['mover'].get(s, {}) for x in rows if x['side'] == s]
            if not m:continue
            f = lambda k: round(sum(x.get(k, 0) for x in m) / len(m), 1)
            print(' ', s, 'games', len(m), 'vetoes', f('vetoes'), 'floor_routes', f('cross_floor_routes'), 'arrivals', f('cross_arrivals'),
                  'aborts', f('cross_aborts'), 'gate_checks', f('gate_checks'), 'gate_opens', f('gate_opens'), 'damage', f('damage'), 'seconds', f('seconds'))
    if (r / 'result.json').exists():
        res = json.loads((r / 'result.json').read_text())
        print('  blind', {k: (v['pairs'], v['candidate_only'], v['shipped_only'], v['timeouts'], [round(x) for x in v['mover_seconds']]) for k, v in res['blind'].items()})
