"""Verify the two completed PvP80 experiments, frozen weights and resource receipts."""
from pathlib import Path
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
    assert sha(manifest['target'])==manifest['exe_sha256']
    assert sha(e.RELEASE/'PvZPvPNative.exe')==e.RELEASE_MANIFEST['exe_sha256']==official['exe']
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
    caps=[read(DEST/name) for name in ('live-cpu-cap.json','combat-cpu-cap.json')]
    assert all(r['hard_cap_percent']==limits['job_cpu_percent']==12.5 for r in caps)
    cap_coverage=read(DEST/'cpu-cap-coverage.json')
    assert cap_coverage['last_live_check']==caps[0]['time'] and cap_coverage['phase_complete']==result['time']
    assert all(cap_coverage[k]=='5 1250' for k in ('settings_verified_before_last_handle_closed','root_after_last_handle_closed','new_descendant_after_close'))
    live_cpu=read(DEST/'live-computation-sample.json');combat_cpu=read(DEST/'combat-live-computation.json')
    assert live_cpu['sample_seconds']>=40 and combat_cpu['duration_s']>=40
    old_combat=read(DEST/'cpu-restart/combat-live-computation.json');checkpoint=read(DEST/'cpu-restart/committed.json')
    assert checkpoint['pairs']==len(checkpoint['receipt_hashes'])==39
    assert all(sha(combat/'receipts'/k)==v for k,v in checkpoint['receipt_hashes'].items())
    assert old_combat['task_pct_by_role']['training']>limits['job_cpu_percent']
    assert combat_cpu['task_pct_by_role']['training']<=limits['job_cpu_percent']+.5
    assert combat_cpu['distinct_native_affinity']==[limits['logical_cpus']] and combat_cpu['peak_simultaneous_native']==8
    final_mask=sum(1<<cpu for cpu in limits['logical_cpus'])
    assert caps[1]['affinity_mask']==final_mask and caps[1]['rate_readback']==[5,1250]
    assert len(limits['logical_cpus'])==3 and len(limits['eligible_logical_cpus'])==8
    job_accounting=read(DEST/'combat-job-accounting.json')
    assert all(r['last']['job_affinity_mask']==final_mask and r['last']['rate_readback']==[5,1250] for r in job_accounting.values())
    native=read(combat/'native-budget.json');inheritance=read(DEST/'cpu-restart/native-inheritance.json')
    assert native['rate']==[5,1250] and native['affinity_mask']==final_mask and native['cpu_ids']==limits['logical_cpus']
    assert inheritance['implicit']['parent_in_job'] and not inheritance['implicit']['native_in_parent_job']
    assert inheritance['explicit']['native_in_explicit_job'] and inheritance['explicit']['native_affinity']==limits['logical_cpus']
    launched=native['verified_before_resume']
    assert launched['event_match.exe']==cr['blind_matches']+cr['crossplay']['physical_matches']
    assert launched['reference_match.exe']==cr['native_reference_matches']+cr['crossplay']['native_reference_matches']
    assert all(launched[k]>0 for k in ('native_cold_export.exe','fast_room.exe','ranked_draft_room.exe'))
    assert limits['gpu_pause_c']==80 and limits['gpu_resume_c']==79
    offline=read(DEST/'gpu-batch-training.json');online=read(DEST/'gpu-draft-qualification.json')
    assert offline['enabled'] and offline['examples']==512 and offline['frozen_policy']==draft['policy']
    assert all(r['results']['cpu']['digest']==r['results']['gpu']['digest'] for r in online['runs'])
    from gpu_refine_plan import ROOT as refinement, PLAN, RESULTS, DRAFT, POLICY
    extra=read(RESULTS);spec=read(PLAN)['specification']
    assert extra['plan']==sha(PLAN) and extra['parent']==spec['parent_policy']==draft['policy']
    assert extra['trainer']==sha(e.HERE/'gpu_refine.py') and extra['kernel']==sha(e.HERE/'gpu_refine.cl')
    assert extra['draft']==sha(DRAFT) and extra['policy']==sha(POLICY)
    assert (extra['training_pairs'],extra['anchors'],extra['held_out'])==(240,240,32)
    assert extra['bootstrap_models']==sum(k['members'] for k in extra['kernels'])==256
    assert extra['temperature_threshold_c']==limits['gpu_pause_c'] and extra['auxiliary_cpu_cap_percent']==1
    assert extra['folded_score_max_abs']<4e-5 and all(k['independent_cpu_gradient_max_abs']<6e-6 for k in extra['kernels'])
    ref_package=read(POLICY)
    assert ref_package['draft']==read(DRAFT) and ref_package['draft']['plant']==new['draft']['plant']
    assert all(ref_package[k]==new[k] for k in ('plant','flags','spawn'))
    parent_head=new['draft']['zombie'];ref_head=ref_package['draft']['zombie']
    assert all(ref_head[k]==v for k,v in parent_head.items() if k not in ('score','output'))
    selected=extra['best']['validation'];gate=spec['gate']
    assert extra['material_correct_change']==selected['all']['correct']-extra['validation_base']['all']['correct']
    requires_native=(min(selected[k]['signed_gain'] for k in ('r22','shipped'))>=gate['worst_foe_min']
        and selected['all']['signed_gain']>=gate['signed_gain_min'] and extra['material_correct_change']>=gate['additional_correct_material_min'])
    assert requires_native==extra['requires_native']
    refinement_matches=read(refinement/'blind.json')['physical_matches'] if requires_native else 0
    dispatch={p.name:read(p) for p in DEST.glob('*-dispatch.json')}
    assert len(dispatch)>=5 and all(r['peak']<=r['maximum']<=limits['max_workers']==8 for r in dispatch.values())
    interruption=read(DEST/'memory-interruption/receipt.json')
    thermal=read(DEST/'thermal-observations.json')
    affinity=read(DEST/'worker-affinity-sample.json')
    assert affinity['native_workers']==8 and all(r['cpu_ids']==limits['eligible_logical_cpus'] for r in affinity['workers'])
    assert thermal['verified_ecoqos_processes']>0
    observed_min_ram=min(interruption['available_bytes_when_stopped']/2**30,min(v['min_ram_gib'] for v in states))
    current_policy=Path(manifest['release'])/'extract/data/pvp/ai/seat-policy-v1.json'
    compacted={}
    inventory=DEST/'cpu-restart/storage.json'
    if inventory.is_file():
        entry=read(inventory)
        archive=DEST/'cpu-restart/partial-scratch'
        assert entry['files']==len(entry['hashes']) and all(sha(archive/k)==h for k,h in entry['hashes'].items())
        assert entry['allocated_before']-entry['allocated_after']==entry['saved_bytes']
        compacted={k:entry[k] for k in ('files','logical_bytes','allocated_before','allocated_after','saved_bytes')}
    save(DEST/'verification.json',dict(time=timestamp(),status='complete',version=e.VERSION,training_exe=official['exe'],
        current_release=manifest['version'],current_exe=manifest['exe_sha256'],current_policy=sha(current_policy),
        official_policy=sha(e.SHIPPED),draft_policy=draft['policy'],combat_packages=cf['packages'],
        full_calibration_matches=speed['complete_matches'],reference_repeats=result['references']+cr['native_reference_matches']+cr['crossplay']['native_reference_matches'],
        new_training_and_validation=sum(result['valid_games'][k] for k in ['train','validation'])+cr['training_matches'],
        new_blind_matches=result['valid_games']['blind']+cr['blind_matches']+cr['crossplay']['physical_matches']+refinement_matches,gpu=read(DEST/'gpu-fit.json')['device'],
        total_experiment_peak_bytes=peak,total_experiment_final_bytes=used,min_disk_free_gib=floor,
        compressed_recovery_evidence=compacted,
        min_ram_gib=observed_min_ram,scratch_files=0,resources=resources,runtime_limits=limits,
        previous_interruption=interruption,resumed_peak_lanes=max(r['peak'] for r in dispatch.values()),
        thermal_observations=thermal,cpu_cap_readbacks=caps,cpu_monitor_coverage=cap_coverage,
        sampled_main_cpu_pct=live_cpu['known_native_worker_cpu_pct'],sampled_combat_and_supervisors_cpu_pct=combat_cpu['task_combined_pct'],
        corrected_combat_cpu=dict(initial_sample=old_combat['task_pct_by_role']['training'],corrected_sample=combat_cpu['task_pct_by_role']['training'],
            active_lanes=combat_cpu['peak_simultaneous_native'],native_processes_verified=combat_cpu['native_processes_verified'],
            enforced_cpu_ids=limits['logical_cpus'],reused_training_pairs=checkpoint['pairs'],job_accounting=job_accounting,
            native_before_resume=native,launch_reproduction=inheritance),
        offline_gpu_cpu_reduction=offline['cpu_reduction_fraction'],live_gpu_enabled=online['enabled'],
        nonlinear_gpu=dict(result=sha(RESULTS),replicas=extra['bootstrap_models'],material_correct_change=extra['material_correct_change'],
            sampled_gpu_peak_c=extra['max_gpu_c'],additional_native_matches=refinement_matches),
        resumed_peak_gpu_c=max([thermal['max_gpu_c']]+[r['max_gpu_c'] for r in dispatch.values()])))
    return read(DEST/'verification.json')

if __name__=='__main__':
    row=verify()
    print(row['status'],row['new_training_and_validation'],row['new_blind_matches'],row['reference_repeats'])
