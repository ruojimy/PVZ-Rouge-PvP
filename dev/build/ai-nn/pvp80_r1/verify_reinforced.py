"""Verify the two completed PvP80 experiments, frozen weights and resource receipts."""
import experiment as e
from experiment import read,save,sha,timestamp
from pace import DEST

def verify():
    combat=DEST/'combat'
    speed=read(DEST/'full-speed.json')
    for run in speed['runs']:
        name=('fast' if run['fast'] else 'legacy')+f"-full-{run['width']}.json"
        observed={(r['seed'],r['digest']) for r in read(DEST/name)['rows']}
        if not run['fast']:control=observed
        assert len(observed)==speed['matched_seeds'] and observed==control
    assert speed['workers']==max((r for r in speed['runs'] if r['fast']),key=lambda r:r['rate'])['width']
    draft=read(DEST/'freeze.json');result=read(DEST/'results.json')
    assert result['freeze']==sha(DEST/'freeze.json') and result['policy']==draft['policy']
    assert sha(DEST/'models/seat-policy-v1.json')==draft['policy'] and sha(DEST/'models/ranked-fast-heads.json')==draft['draft']
    assert draft['gpu']==sha(DEST/'gpu-fit.json') and draft['plan']==sha(DEST/'training-plan.json')
    for key,folder in [('data',e.OUT/'draft-branches/receipts'),('training_receipts',DEST/'receipts'),('validation_receipts',DEST/'receipts')]:
        assert all(sha(folder/(label+'.gz'))==h for label,h in draft[key].items())
    assert result['matched_splits']==[192,32,64] and result['references']==2
    cf=read(combat/'freeze.json');cr=read(combat/'results.json')
    assert cr['freeze']==sha(combat/'freeze.json') and cf['plan']==sha(combat/'plan.json')
    assert all(sha(combat/'models'/(k+'.json'))==v for k,v in cf['packages'].items())
    assert all(sha(combat/'receipts'/(k+'.gz'))==v for k,v in cf['receipts'].items())
    assert cr['independent_seeds']==32 and cr['native_reference_matches']==2
    manifest=read(e.ROOT/'dist/latest-native-release.json')
    official=read(e.OUT/'build.json')
    assert sha(manifest['target'])==manifest['exe_sha256']==official['exe']
    assert sha(e.SHIPPED)==cf['parent']==draft['parent']
    base=read(e.SHIPPED);new=read(DEST/'models/seat-policy-v1.json')
    plant=read(combat/'models/plant.json');zombie=read(combat/'models/zombie.json')
    joint=read(combat/'models/zombie-joint.json')
    combined=read(combat/'models/combined.json')
    assert new['draft']['plant']==base['draft']['plant'] and all(new[k]==base[k] for k in ('plant','flags','spawn'))
    assert all(plant[k]==base[k] for k in ('draft','flags','spawn')) and all(zombie[k]==base[k] for k in ('draft','plant'))
    assert joint['plant']==base['plant'] and joint['draft']==new['draft'] and all(joint[k]==zombie[k] for k in ('flags','spawn'))
    assert combined['plant']==plant['plant'] and all(combined[k]==joint[k] for k in ('draft','flags','spawn'))
    assert cr['crossplay']['seeds']==16 and cr['crossplay']['logical_matches']==64 and cr['crossplay']['native_reference_matches']==1
    resources={}
    for tag in ('calibration','full-speed-driver','training','combat'):
        groups=read(DEST/(tag+'-resources.json'))
        resources[tag]={name:dict(cpu_avg_pct=m['cpu_sum']/m['samples'],cpu_max_pct=m['cpu_peak'],
            min_ram_gib=m['min_ram_gib'],max_bytes=m['peak_bytes'],min_free_gib=m['min_disk_gib'])
            for name,m in groups.items()}
    states=[p for groups in resources.values() for p in groups.values()]
    used,free=e.disk();peak=max([used]+[v['max_bytes'] for v in states])
    floor=min([free/(1<<30)]+[v['min_free_gib'] for v in states])
    assert peak<2*(1<<30) and floor>40
    assert not any(p.is_file() for p in e.WORK.rglob('*'))
    limits=read(DEST/'runtime-limits.json')
    dispatch={p.name:read(p) for p in DEST.glob('*-dispatch.json')}
    assert len(dispatch)>=5 and all(r['peak']<=r['maximum']<=limits['max_workers']==8 for r in dispatch.values())
    interruption=read(DEST/'memory-interruption/receipt.json')
    observed_min_ram=min(interruption['available_bytes_when_stopped']/2**30,min(v['min_ram_gib'] for v in states))
    save(DEST/'verification.json',dict(time=timestamp(),status='complete',version=e.VERSION,official_exe=official['exe'],
        official_policy=sha(e.SHIPPED),draft_policy=draft['policy'],combat_packages=cf['packages'],
        full_calibration_matches=speed['complete_matches'],reference_repeats=result['references']+cr['native_reference_matches']+cr['crossplay']['native_reference_matches'],
        new_training_and_validation=sum(result['valid_games'][k] for k in ['train','validation'])+cr['training_matches'],
        new_blind_matches=result['valid_games']['blind']+cr['blind_matches']+cr['crossplay']['physical_matches'],gpu=read(DEST/'gpu-fit.json')['device'],
        total_experiment_peak_bytes=peak,total_experiment_final_bytes=used,min_disk_free_gib=floor,
        min_ram_gib=observed_min_ram,scratch_files=0,resources=resources,runtime_limits=limits,
        previous_interruption=interruption,resumed_peak_lanes=max(r['peak'] for r in dispatch.values()),
        resumed_peak_gpu_c=max(r['max_gpu_c'] for r in dispatch.values())))
    return read(DEST/'verification.json')

if __name__=='__main__':
    row=verify()
    print(row['status'],row['new_training_and_validation'],row['new_blind_matches'],row['reference_repeats'])
