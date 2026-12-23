"""Generate the private Drive batch notebook without Colab-side installation."""

import argparse
import json
from pathlib import Path


def cell(source, markdown=False):
    if markdown:
        return {"cell_type": "markdown", "metadata": {}, "source": source.splitlines(True)}
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": source.splitlines(True)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--batch-id", default="sync-check")
    parser.add_argument("--bundle-sha", default="")
    parser.add_argument("--bundle-filename", default="", help="Optional uploaded filename in the private r3 root")
    parser.add_argument("--deadline", default="", help="Absolute ISO8601 stop time for the campaign")
    parser.add_argument("--mode", choices=["sync", "benchmark", "batch", "teachers"], default="sync")
    parser.add_argument("--seconds", type=int, default=540)
    parser.add_argument("--q-cap", type=int, default=24)
    parser.add_argument("--batch", type=int, default=512)
    parser.add_argument("--teacher-batch", type=int)
    parser.add_argument("--jobs", nargs="*", default=[])
    args = parser.parse_args()
    if args.bundle_filename and Path(args.bundle_filename).name != args.bundle_filename:
        parser.error("--bundle-filename must be a filename, not a path")
    settings = f"""BATCH_ID = {args.batch_id!r}
EXPECTED_BUNDLE_SHA = {args.bundle_sha!r}
BUNDLE_FILENAME = {args.bundle_filename!r}
CAMPAIGN_DEADLINE = {args.deadline!r}
MODE = {args.mode!r}
SECONDS = {args.seconds}
Q_CAP = {args.q_cap}
MINIBATCH = {args.batch}
TEACHER_BATCH = {args.teacher_batch!r}
JOBS = {args.jobs!r}
"""
    drive_cell = """from google.colab import drive, runtime
from pathlib import Path
import hashlib, json, shutil, subprocess, sys, zipfile, os, time, threading
from datetime import datetime

# Bound paid runtime even while mounting or if the browser disconnects.
remaining = datetime.fromisoformat(CAMPAIGN_DEADLINE).timestamp() - time.time() if CAMPAIGN_DEADLINE else SECONDS + 360
assert remaining > 0, 'Campaign deadline has been reached'
watchdog = threading.Timer(min(SECONDS + 360, remaining), runtime.unassign)
watchdog.daemon = True
watchdog.start()

# A CPU runtime is sufficient for the sync check; L4 is only required for training.
try:
    drive.mount('/content/drive', timeout_ms=600000)
except BaseException:
    runtime.unassign()
    raise
root = Path('/content/drive/MyDrive/PVZ_Rouge_AI_Sync/pvp83-r3')
for folder in ('outbox', 'inbox', 'notebooks', 'manifests'):
    (root / folder).mkdir(parents=True, exist_ok=True)
print('Private sync root:', root)
"""
    work_cell = """# A completed configuration persists through Drive; always release the runtime.
import torch

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

try:
    if MODE == 'sync':
        incoming = root/'outbox/sync-probe.txt'
        initial_upload = root.parent/'sync-probe.txt'
        if not incoming.exists() and initial_upload.exists():
            shutil.copyfile(initial_upload, incoming)
        assert incoming.exists(), 'Place the local sync-probe.txt in the private outbox'
        receipt = root/'inbox/sync-probe-receipt.json'
        receipt.write_text(json.dumps({'input_sha256':digest(incoming),'bytes':incoming.stat().st_size,
                                       'time_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2))
        print('Drive round-trip receipt:', receipt.read_text())
    else:
        assert torch.cuda.is_available() and 'L4' in torch.cuda.get_device_name(0)
        print('CUDA device:', torch.cuda.get_device_name(0))
        bundle = root/BUNDLE_FILENAME if BUNDLE_FILENAME else root/'outbox'/BATCH_ID/'bundle.zip'
        assert bundle.exists() and digest(bundle) == EXPECTED_BUNDLE_SHA, 'Bad or missing frozen input bundle'
        work = Path('/content')/BATCH_ID
        inp, out = work/'payload', work/'inbox'
        inp.mkdir(parents=True, exist_ok=True)
        out.mkdir(exist_ok=True)
        with zipfile.ZipFile(bundle) as z:
            assert all(Path(name).name == name for name in z.namelist()), 'Unexpected archive path'
            assert z.testzip() is None
            z.extractall(inp)
        persistent = root/'inbox'/BATCH_ID
        persistent.mkdir(parents=True, exist_ok=True)
        left = datetime.fromisoformat(CAMPAIGN_DEADLINE).timestamp() - time.time() if CAMPAIGN_DEADLINE else SECONDS + 120
        run_seconds = min(SECONDS, int(left) - 90)
        assert run_seconds >= 60, 'Insufficient campaign time remaining'
        cmd = [sys.executable,'-u',str(inp/'trainer_v2.py'),'--input',str(inp),'--output',str(out),
               '--persist-dir',str(persistent),'--device','cuda','--mode',MODE,
               '--seconds',str(run_seconds),'--batch',str(MINIBATCH),'--q-cap',str(Q_CAP)]
        if TEACHER_BATCH is not None:
            cmd += ['--teacher-batch', str(TEACHER_BATCH)]
        if JOBS:
            cmd += ['--jobs',*JOBS]
        log = out/'train.log'
        with log.open('w', encoding='utf-8', buffering=1) as stream:
            process = subprocess.Popen(cmd, cwd=inp, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
            timeout = threading.Timer(run_seconds + 60, process.kill)
            timeout.daemon = True
            timeout.start()
            try:
                for line in process.stdout:
                    stream.write(line)
                    print(line, end='', flush=True)
                returncode = process.wait()
            finally:
                timeout.cancel()
        shutil.copyfile(log, persistent/'train.log')
        (out/'process-receipt.json').write_text(json.dumps({'returncode':returncode,'input_sha256':EXPECTED_BUNDLE_SHA}))
        receipt = persistent/'run-receipt.json'
        if returncode == 0:
            assert receipt.exists() and receipt.stat().st_size > 0
        result = persistent/'result.zip'
        with zipfile.ZipFile(out/'result.zip','w',zipfile.ZIP_DEFLATED) as z:
            for item in sorted(out.rglob('*')):
                rel = item.relative_to(out)
                if item.is_file() and (rel.parts[0] == 'jobs' or (MODE == 'teachers' and rel.parts[0] == 'teachers')
                                      or (len(rel.parts) == 1 and (item.suffix == '.json' or item.name == 'train.log'))):
                    z.write(item, rel.as_posix())
        shutil.copyfile(out/'result.zip', result)
        assert digest(result)==digest(out/'result.zip')
        (persistent/'result.sha256').write_text(digest(result)+'  result.zip\\n')
        print('Persistent result:', result, 'process return code:', returncode,
              receipt.read_text() if receipt.exists() else 'See train.log', flush=True)
finally:
    try:
        drive.flush_and_unmount()
    finally:
        watchdog.cancel()
        runtime.unassign()
"""
    notebook = {
        "cells": [
            cell("# PvP83 r3 云地训练\n\n仅从私有 Drive 的已校验输入运行。同步测试使用 CPU；训练选择 NVIDIA L4。成功或异常均执行 runtime.unassign()。\n", True),
            cell(settings),
            cell(drive_cell),
            cell(work_cell),
        ],
        "metadata": {"colab": {"name": args.out.name}, "kernelspec": {"name": "python3", "display_name": "Python 3"}},
        "nbformat": 4,
        "nbformat_minor": 0,
    }
    if args.mode != "sync":
        notebook["metadata"].update({"accelerator": "GPU", "colab": {"name": args.out.name, "gpuType": "L4"}})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(notebook, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
