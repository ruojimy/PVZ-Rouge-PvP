"""Fit low-rank changes to the native zombie draft MLP from matched terminal outcomes."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time


def supervise():
    import psutil
    from cpu_budget import attach, cap_job, checked, close, create
    job = checked(create(None, None))
    try:
        cap_job(job, 1.)
        command = [sys.executable, '-u', '-X', 'utf8', str(Path(__file__).resolve()), '--worker']
        with subprocess.Popen(command, stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as child:
            try:
                process = psutil.Process(child.pid)
                attach(job, process)
                process.cpu_affinity([20])
                process.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
                child.stdin.write(b'G')
                child.stdin.close()
                return child.wait()
            finally:
                if child.poll() is None:
                    child.terminate()
    finally:
        close(job)


if __name__ == '__main__':
    if '--worker' not in sys.argv:
        sys.exit(supervise())
    if sys.stdin.buffer.read(1) != b'G':
        sys.exit(1)

os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'
import numpy as np
from scipy.special import expit, ndtr
import batch_features as bf
import economy_fit as f
import experiment as e
from gpu_batch_training import admitted
from gpu_refine_plan import ROOT, PLAN, DRAFT, POLICY, RESULTS, register

KERNEL = Path(__file__).with_suffix('.cl')
ADAM_EPSILON = 1e-5


class Sensor:
    class Utilization(ctypes.Structure):
        _fields_ = [('gpu', ctypes.c_uint), ('memory', ctypes.c_uint)]

    def __init__(self, limit):
        lib = self.lib = ctypes.WinDLL('nvml.dll')
        self.device = ctypes.c_void_p()
        assert lib.nvmlInit_v2() == 0
        assert lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.device)) == 0
        self.limit = limit
        self.samples = []
        self.pauses = 0

    def gate(self):
        held = False
        failures = 0
        while True:
            temp, power = ctypes.c_uint(), ctypes.c_uint()
            utilization = self.Utilization()
            if self.lib.nvmlDeviceGetTemperature(self.device, 0, ctypes.byref(temp)) != 0:
                failures += 1
                if failures >= 30:raise RuntimeError('NVML temperature unavailable after retries')
                time.sleep(min(2., .25 * failures))
                continue
            failures = 0
            util_reading = self.lib.nvmlDeviceGetUtilizationRates(self.device, ctypes.byref(utilization))
            if util_reading != 0:utilization.gpu = 0
            reading = self.lib.nvmlDeviceGetPowerUsage(self.device, ctypes.byref(power))
            self.samples.append([e.timestamp(), temp.value, utilization.gpu, None if reading else power.value / 1000])
            if temp.value < self.limit:
                return
            self.pauses += int(not held)
            held = True
            time.sleep(2)


def read_inputs(heads, extractor):
    fresh = admitted('train', 192)
    replay = [e.get(p) for p in sorted((f.REPLAY / 'receipts').glob('train-*.gz'))]
    validate = admitted('validate', 32)
    observed = bf.training_decisions(fresh + replay)
    anchors = bf.training_decisions(fresh + replay, True)
    validation = bf.training_decisions(validate)
    selection = observed + anchors + validation
    assert len(observed) == len(anchors) == 240 and len(validation) == 32
    assert {r[0]['seed'] for r in observed}.isdisjoint(r[0]['seed'] for r in validation)
    inputs = bf.pack(selection, heads)
    ctx, z, hidden, scores = extractor.forward(inputs, heads)
    metadata = bf.as_examples(selection, ctx, z, hidden)
    cards = heads[0]['zombie']['cards'][inputs[2]]
    features = np.concatenate((np.broadcast_to(ctx[:, None, :], cards.shape), cards), axis=2)
    return metadata, features, scores[:, 0] - scores[:, 1], validation


def projection(features, observed, rank):
    flat = features[:observed].reshape(-1, 192)
    center = flat.mean(axis=0)
    bases = np.zeros((rank, 192), np.float32)
    half = rank // 2
    for index in range(2):
        cols = slice(index * 96, (index + 1) * 96)
        part = flat[:, cols] - center[cols]
        axes = np.linalg.svd(part, full_matrices=False)[2][:half]
        axes /= np.maximum(.02, (part @ axes.T).std(axis=0))[:, None]
        bases[index * half:(index + 1) * half, cols] = axes
    phi = np.ascontiguousarray((features - center) @ bases.T, dtype=np.float32)
    return center, bases, phi


def independent_steps(z, phi, weights, target, output, rate, decay):
    theta = np.zeros((96, phi.shape[-1] + 2), dtype=np.float64)
    m, v = theta.copy(), theta.copy()
    for step in (1, 2):
        pre = z + theta[:, 1] + phi @ theta[:, 2:].T
        cdf = ndtr(pre)
        diff = pre[:, 0] * cdf[:, 0] - pre[:, 1] * cdf[:, 1]
        w = output + theta[:, 0]
        residual = (expit(diff @ w) - target) * weights
        derivatives = residual[:, None, None] * w * (cdf + pre * np.exp(-.5 * pre**2) / np.sqrt(2 * np.pi))
        gradient = np.column_stack((residual @ diff, (derivatives[:, 0] - derivatives[:, 1]).sum(axis=0),
            derivatives[:, 0].T @ phi[:, 0] - derivatives[:, 1].T @ phi[:, 1])) + decay * theta
        if step == 1:
            initial_gradient = gradient.copy()
        m = .9 * m + .1 * gradient
        v = .999 * v + .001 * gradient**2
        theta -= rate * (m / (1 - .9**step)) / (np.sqrt(v / (1 - .999**step)) + ADAM_EPSILON)
    return theta, initial_gradient


def train(extractor, sensor, spec, z, phi, output, target, weights, decay, program):
    cl = extractor.base.cl
    ctx, queue = extractor.base.context, extractor.base.queue
    forward, update = cl.Kernel(program, 'derivatives'), cl.Kernel(program, 'adam')
    members, count = weights.shape
    rank = phi.shape[-1]
    shape = (members, 96, rank + 2)
    zero = np.zeros(shape, np.float32)
    def buffer(array, read_only=False):
        flags = cl.mem_flags.READ_ONLY if read_only else cl.mem_flags.READ_WRITE
        return cl.Buffer(ctx, flags | cl.mem_flags.COPY_HOST_PTR, hostbuf=np.ascontiguousarray(array, dtype=np.float32))
    base, axes, out, labels, sampling = [buffer(x, True) for x in (z, phi, output, target, weights)]
    theta, m, v = [buffer(zero) for _ in range(3)]
    terms = cl.Buffer(ctx, cl.mem_flags.READ_WRITE, members * count * 96 * 16)
    cpu_check, initial_gradient = independent_steps(z, phi, weights[0], target, output, spec['adam_rate'], decay)
    start = time.perf_counter()
    events = []
    for step in range(1, spec['steps'] + 1):
        if step % 4 == 1:
            sensor.gate()
        events.append(forward(queue, (members * count * 128,), (128,),
            base, axes, out, labels, sampling, theta, terms, np.int32(count)))
        events.append(update(queue, (members * 12 * 128,), (128,),
            terms, axes, theta, m, v, np.int32(count), np.float32(decay), np.float32(spec['adam_rate']),
            np.float32(1 - .9**step), np.float32(1 - .999**step)))
        if step == 1:
            moment = np.empty((96, rank + 2), np.float32)
            cl.enqueue_copy(queue, moment, m, is_blocking=True)
            gpu_gradient = moment / .1
            gradient_error = float(np.max(np.abs(gpu_gradient - initial_gradient)))
            np.testing.assert_allclose(gpu_gradient, initial_gradient, atol=6e-6, rtol=4e-5)
        elif step == 2:
            checked = np.empty((96, rank + 2), np.float32)
            cl.enqueue_copy(queue, checked, theta, is_blocking=True)
            error = float(np.max(np.abs(checked - cpu_check)))
            np.testing.assert_allclose(checked, cpu_check, atol=8e-5, rtol=8e-4)
        if step % 4 == 0:
            queue.flush()
            while events[-1].command_execution_status > 0:
                time.sleep(.004)
            events[-1].wait()
    cl.enqueue_copy(queue, zero, theta)
    assert np.isfinite(zero).all()
    sensor.gate()
    return zero.mean(axis=0), dict(rank=rank, decay=decay, members=members, steps=spec['steps'],
        independent_cpu_gradient_max_abs=gradient_error, independent_cpu_first_two_steps_max_abs=error,
        wall_seconds=time.perf_counter() - start,
        kernel_seconds=sum(ev.profile.end - ev.profile.start for ev in events) * 1e-9)


def predict(z, delta_z, w, delta_w, scale):
    a = z + delta_z * scale
    hidden = a * ndtr(a)
    return (hidden[:, 0] - hidden[:, 1]) @ (w + delta_w * scale)


def run():
    spec = register()
    if RESULTS.exists():
        assert e.read(RESULTS)['plan'] == e.sha(PLAN)
        return
    start = time.perf_counter()
    used_before, free_before = e.disk()
    e.games.prepare.VERSION = e.VERSION
    base = e.games.prepare.load_heads(f.DRAFT)
    sensor = Sensor(spec['temperature_c'])
    sensor.gate()
    extractor = bf.BatchFeatures()
    meta, features, baseline, validation = read_inputs(base, extractor)
    observed, count = 240, 480
    model = base[0]['zombie']
    out = model['output'][0][0]
    z = meta['z']
    tau = max(.02, float(np.median(np.abs(baseline[:observed]))))
    target = np.where(meta['source'][:count] == 'anchor', expit(baseline[:count] / tau),
        .5 + .48 * np.clip(meta['y'][:count] / 1.5, -1, 1)).astype(np.float32)
    training = {key: value[:count] for key, value in meta.items()}
    held = {key: value[count:] for key, value in meta.items()}
    baseline_metrics = f.metrics(held, baseline[count:], baseline[count:])
    grid, stats, best = [], [], None
    cl = extractor.base.cl
    for rank in spec['ranks']:
        center, axes, phi = projection(features, observed, rank)
        program = cl.Program(extractor.base.context, KERNEL.read_text()).build(
            options=[f'-DRANK={rank}', f'-DADAM_EPSILON={ADAM_EPSILON}f'])
        for decay in spec['decay']:
            weights = f.bootstrap(training, spec['seed'] + len(stats))[:spec['members']]
            coef, timing = train(extractor, sensor, spec, z[:count], phi[:count], out / tau, target, weights, decay, program)
            stats.append(timing)
            delta_w = tau * coef[:, 0]
            delta_z = coef[:, 1] + phi @ coef[:, 2:].T
            q99 = float(np.quantile(np.abs(delta_z[:observed]), .99))
            trust = min(1., spec['q99_hidden_limit'] / max(1e-10, q99))
            while np.sqrt(np.mean((predict(z[:observed], delta_z[:observed], out, delta_w, trust) - baseline[:observed])**2)) > spec['rms_margin_limit_tau'] * tau:
                trust *= .8
            for fraction in spec['fractions']:
                step = trust * fraction
                predicted = predict(z, delta_z, out, delta_w, step)
                metrics = f.metrics(held, predicted[count:], baseline[count:])
                anchors = predicted[observed:count] - baseline[observed:count]
                drift = float(np.sqrt(np.mean(anchors**2)))
                item = dict(rank=rank, decay=decay, fraction=fraction, step=step, q99_hidden=q99 * step,
                    train_margin_rms=float(np.sqrt(np.mean((predicted[:observed] - baseline[:observed])**2))),
                    anchor_rms=drift, validation=metrics)
                grid.append(item)
                priority = (min(metrics[k]['signed_gain'] for k in ('r22','shipped')), metrics['all']['signed_gain'], -drift)
                if best is None or priority > best[0]:
                    delta_matrix = coef[:, 2:] @ axes
                    delta_bias = coef[:, 1] - delta_matrix @ center
                    best = (priority, item, step * delta_w, step * delta_bias, step * delta_matrix, predicted[count:].copy())
            print(e.timestamp(), 'GPU fitted', rank, decay, timing, flush=True)
    priority, selected, dw, db, matrix, expected = best
    bundle = e.read(f.DRAFT)
    head = bundle['zombie']
    head['score']['weights'] = (np.asarray(head['score']['weights']) + matrix).tolist()
    head['score']['bias'] = (np.asarray(head['score']['bias']) + db).tolist()
    head['output']['weights'][0] = (np.asarray(head['output']['weights'][0]) + dw).tolist()
    e.disk()
    e.save(DRAFT, bundle)
    folded = e.games.prepare.load_heads(DRAFT)
    actual = []
    for row, step, keys, _ in validation:
        _, _, h = f.public_features(row['openings']['sample'], step, keys, folded)
        actual.append((h[0] - h[1]) @ folded[0]['zombie']['output'][0][0])
    np.testing.assert_allclose(actual, expected, rtol=6e-4, atol=4e-5)
    full = e.read(f.POLICY)
    full.update(revision='pvp80-r1-nonlinear-economy-03', draft=bundle, training_parent_policy_sha256=spec['parent_policy'])
    full['origin_sha256']['draft'] = e.sha(DRAFT)
    e.save(POLICY, full)
    gate = spec['gate']
    gain = selected['validation']['all']['correct'] - baseline_metrics['all']['correct']
    passed = priority[0] >= gate['worst_foe_min'] and priority[1] >= gate['signed_gain_min'] and gain >= gate['additional_correct_material_min']
    sensor.gate()
    used, free = e.disk()
    e.save(RESULTS, dict(time=e.timestamp(), plan=e.sha(PLAN), kernel=e.sha(KERNEL), trainer=e.sha(Path(__file__)),
        parent=spec['parent_policy'], policy=e.sha(POLICY), draft=e.sha(DRAFT), device=extractor.base.dev.name,
        training_pairs=observed, anchors=count-observed, held_out=len(validation), bootstrap_models=sum(s['members'] for s in stats),
        temperature_threshold_c=sensor.limit, min_gpu_c=min(x[1] for x in sensor.samples), max_gpu_c=max(x[1] for x in sensor.samples),
        max_gpu_activity_pct=max(x[2] for x in sensor.samples), max_gpu_w=max((x[3] or 0) for x in sensor.samples),
        temperature_pauses=sensor.pauses, temperature_samples=len(sensor.samples), auxiliary_cpu_cap_percent=spec['gpu_job_cpu_percent'],
        kernels=stats, gpu_kernel_seconds=sum(s['kernel_seconds'] for s in stats), elapsed_seconds=time.perf_counter()-start,
        validation_base=baseline_metrics, grid=grid, best=selected, material_correct_change=gain,
        requires_native=bool(passed), folded_score_max_abs=float(np.max(np.abs(np.asarray(actual)-expected))),
        tau=tau, adam_epsilon=ADAM_EPSILON, result_bytes_before=used_before, result_bytes_after=used, min_free_gib=min(free,free_before)/2**30))
    print(e.timestamp(), 'gate', bool(passed), 'held-out correct change', gain, flush=True)


if __name__ == '__main__':
    run()
