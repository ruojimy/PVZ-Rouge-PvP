"""Starting bundle for the PvP82 r3 run: plant = shipped combat (r22 mover), zombie = shipped combat + the
cross-floor mover confirmed on 12-07 (night round-0048 center, blind 88:44 over shipped).
python make_r3_base.py DEST  (run with PVP80_STUDY_OUT=<ai-pvp82-r2>, UNIFIED_LAYOUT=cross)"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
assert os.environ.get('UNIFIED_LAYOUT') == 'cross' and not os.environ.get('UNIFIED_PLANT_GATE')
import numpy as np  # noqa: E402
import unified_study as u  # noqa: E402

night = u.STUDY / 'night-cross-20261207/round-0048/center.json'
theta = np.asarray(json.loads(night.read_text())['theta']['zombie'], float)
base = u.base_bundle()
zombie = u.apply(base['battle']['zombie'], theta)
plant = u.shipped_net(base, 'plant')
out = {'format': 'pvz-seat-policy-v2', 'revision': 'pvp82r3-base-zombie-cross-n48', 'origin_sha256': base['origin_sha256'],
       'zombie_cross_from': str(night), 'battle': {'plant': plant, 'zombie': zombie}}
Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
Path(sys.argv[1]).write_text(json.dumps(out), encoding='utf8')
print(json.dumps(zombie['move']['cross']), 'plant cross' in json.dumps(plant))
