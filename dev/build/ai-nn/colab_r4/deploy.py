"""Pin allowed inputs and publish a reviewed session entry point."""
from pathlib import Path
import json,sys,hashlib
from drive_batch import copy_verified
run=Path(sys.argv[1]).resolve()
approved={}
for p in sorted(run.glob("round*/published.json")):
    if not any((p.parent/name).exists() for name in ('local-fallback-queued.json','cloud-verified.json')):
        approved[p.parent.name]=json.loads(p.read_text('utf-8'))
if not approved:raise ValueError('No published unclaimed rounds')
src=Path(__file__).with_name('drive_l4_worker.py').read_text('utf-8')
src+='\nAPPROVED = '+repr(approved)+'\nrun('+repr(run.name)+', seconds=1800)\n'
compile(src,'worker','exec')
sha=hashlib.sha256(src.encode()).hexdigest()
name='worker-'+sha[:12]+'.py'
p=run/name
p.write_bytes(src.encode())
root=Path(r'G:\我的云端硬盘\PVZ_Rouge_AI_Sync\pvp83-r3')
if not root.is_dir():raise FileNotFoundError('Drive unavailable')
copy_verified(p,root/'outbox'/run.name/name,sha)
print(name,sha,list(approved))
