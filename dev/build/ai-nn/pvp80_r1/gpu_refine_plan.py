"""Register the nonlinear draft update before loading any blind result."""
import economy_fit as f
import experiment as e

ROOT = f.DEST / 'gpu-refinement'
PLAN = ROOT / 'plan.json'
DRAFT = ROOT / 'ranked-fast-heads.json'
POLICY = ROOT / 'seat-policy-v1.json'
RESULTS = ROOT / 'results.json'


def register():
    spec = dict(
        parent_draft=e.sha(f.DRAFT), parent_policy=e.sha(f.POLICY),
        frozen_split=e.sha(f.FREEZE), build=e.VERSION,
        fitting='192 new and 48 replay training interventions, with 240 public distillation anchors',
        selection='32 held-out interventions, 16 per opponent, reused for selection, no blind inputs',
        ranks=[4, 8], decay=[.05, .15], fractions=[.5, 1.], members=64, steps=96,
        seed=801424, adam_rate=.006, q99_hidden_limit=.35, rms_margin_limit_tau=.65,
        axes='Equal context and card PCA dimensions, fitted only on actual training alternatives',
        target='soft terminal utility preference; frozen parent probabilities on anchors',
        selection_order=['worst opponent signed utility gain', 'overall signed utility gain', 'lowest anchor RMS drift'],
        gate=dict(worst_foe_min=0., signed_gain_min=.03, additional_correct_material_min=2),
        blind_indices=list(range(16)), physical_limit=16,
        physical_protocol='Only if validation passes. Reuse matched frozen parent and shipped outcomes on the first 16 admitted blind indices. Run one native challenger game per same seed and opponent. Count any incomplete opening explicitly, no replacement.',
        temperature_c=80, gpu_job_cpu_percent=1., max_disk_gib=2., reserve_disk_gib=40.,
    )
    if PLAN.exists():
        assert e.read(PLAN)['specification'] == spec
    else:
        ROOT.mkdir(parents=True, exist_ok=True)
        e.save(PLAN, dict(time=e.timestamp(), specification=spec))
    return spec


if __name__ == '__main__':
    register()
