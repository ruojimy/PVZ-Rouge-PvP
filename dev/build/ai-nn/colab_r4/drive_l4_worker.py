"""Execute the ready, frozen private-Drive batches in one Colab L4 session."""

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish_file(source, destination):
    staging = destination.with_suffix(destination.suffix + ".partial")
    shutil.copyfile(source, staging)
    if digest(staging) != digest(source):
        raise ValueError(f"Incomplete Drive copy: {source.name}")
    staging.replace(destination)


def train(spec, source, work, result, end, gpu):
    result.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    bundle = work / "bundle.zip"
    shutil.copyfile(source / "bundle.zip", bundle)
    if digest(bundle) != spec["transfer_sha256"]:
        raise ValueError(f"Input is not yet synced: {source.name}")
    payload = work / "payload"
    payload.mkdir(exist_ok=True)
    with zipfile.ZipFile(bundle) as package:
        if any(Path(name).name != name or name in (".", "..") for name in package.namelist()):
            raise ValueError("Bundle contains unexpected archive paths")
        package.extractall(payload)
    if digest(payload / "manifest.json") != spec["manifest_sha256"]:
        raise ValueError("Manifest checksum mismatch")
    manifest=json.loads((payload/'manifest.json').read_text())
    if spec.get('base'):
        base=work.parent/'round01'/'bundle.zip'
        if not base.exists():
            base.parent.mkdir(exist_ok=True)
            shutil.copyfile(source.parent/'round01'/'bundle.zip',base)
        if digest(base)!=spec['base']:raise ValueError('Base content not verified')
        with zipfile.ZipFile(base) as z:
            for name in manifest['files']:
                if Path(name).name!=name:raise ValueError('Invalid base archive path')
                if not (payload/name).exists():z.extract(name,payload)
    for name,expected in manifest['files'].items():
        if Path(name).name!=name or digest(payload/name)!=expected:raise ValueError('Invalid payload: '+name)
    output = work / "output"
    output.mkdir(exist_ok=True)
    seconds = int(min(end, datetime.fromisoformat(spec["deadline"]).timestamp()) - time.time() - 80)
    if seconds < 75:
        raise TimeoutError("Remaining runtime budget cannot fit another batch")
    command = [sys.executable, "-u", str(payload / "trainer_v2.py"), "--input", str(payload),
               "--output", str(output), "--persist-dir", str(result / "checkpoints"),
               "--mode", "batch", "--device", "cuda", "--batch", "1024", "--teacher-batch", "2048",
               "--q-cap", "0", "--seconds", str(seconds), "--jobs", *spec["jobs"]]
    log_path = output / "train.log"
    print("L4 BATCH", source.name, gpu, spec["games"], spec["bundle_sha256"], flush=True)
    with log_path.open("w", encoding="utf-8", buffering=1) as log:
        with subprocess.Popen(command, cwd=payload, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8") as process:
            timer = threading.Timer(seconds + 30, process.kill)
            timer.daemon = True
            timer.start()
            try:
                for line in process.stdout:
                    log.write(line)
                    print(line, end="", flush=True)
                code = process.wait()
            finally:
                timer.cancel()
    if code != 0:
        publish_file(log_path, result / "failed-train.log")
        raise RuntimeError(f"Trainer exited {code}")
    receipt = json.loads((output / "run-receipt.json").read_text())
    if set(receipt["jobs_complete"]) != set(spec["jobs"]):
        publish_file(log_path, result / "partial-train.log")
        raise TimeoutError("Completed checkpoints saved for the next L4 session")
    (output / "process-receipt.json").write_text(json.dumps({
        "input_sha256": spec["bundle_sha256"], "returncode": code, "gpu": gpu}), encoding="utf-8")
    archive = work / "result.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        for name in ("run-receipt.json", "process-receipt.json", "train.log"):
            package.write(output / name, name)
        for job in spec["jobs"]:
            for name in ("candidate-draft.json", "report.json", "DONE"):
                member = Path("jobs") / job / name
                package.write(output / member, member.as_posix())
    publish_file(archive, result / "result.zip")
    marker = result / "result.partial"
    marker.write_text(json.dumps({"sha256": digest(archive), "input_sha256": spec["bundle_sha256"]}), encoding="utf-8")
    marker.replace(result / "result.json")
    print("L4 RESULT", source.name, digest(archive), flush=True)


def run(campaign, seconds=1320):
    import torch
    from google.colab import drive, runtime

    if not re.fullmatch(r"codex-[a-z0-9-]+", campaign):
        raise ValueError("Invalid campaign")
    end = min(time.time() + min(seconds,1800),datetime.fromisoformat("2026-12-25T15:00:00+08:00").timestamp()-30)
    seconds=max(1,int(end-time.time()))
    watchdog = threading.Timer(seconds, runtime.unassign)
    watchdog.daemon = True
    watchdog.start()
    try:
        gpu = torch.cuda.get_device_name(0)
        if gpu != "NVIDIA L4":
            raise RuntimeError(f"Expected L4, got {gpu}")
        root = Path("/content/drive/MyDrive/PVZ_Rouge_AI_Sync/pvp83-r3")
        outbox = root / "outbox" / campaign
        inbox = root / "inbox" / campaign
        failed={}
        while time.time() < end - 155:
            pending = [
                folder for folder in sorted(outbox.glob("round[0-9][0-9]"))
                if folder.name in APPROVED and failed.get(folder.name,0)<2
                and not (folder/'local-claim.json').exists() and (folder / "ready.json").is_file() and (folder / "bundle.zip").is_file()
                and not (inbox / folder.name / "result.json").is_file()
            ]
            if not pending:
                print("No ready batches remain", flush=True)
                break
            source = min(pending,key=lambda p:failed.get(p.name,0))
            spec = json.loads((source / "ready.json").read_text())
            if spec!=APPROVED[source.name]:raise ValueError('Unexpected training input')
            jobs = spec["jobs"]
            if not jobs or any(not re.fullmatch(r"P[45]_r4_[a-z_]+", job) for job in jobs):
                raise ValueError("Unexpected experiment jobs")
            result=inbox/source.name
            result.mkdir(parents=True,exist_ok=True)
            stop=threading.Event()
            def heartbeat(result,spec,stop):
                while not stop.is_set():
                    try:
                        tmp=result/'claim.tmp'
                        tmp.write_text(json.dumps(dict(gpu=gpu,input_sha256=spec['bundle_sha256'],time=time.time(),end=end)))
                        tmp.replace(result/'claimed.json')
                    except OSError as exc:print('lease delayed',exc,flush=True)
                    stop.wait(60)
            ping=threading.Thread(target=heartbeat,args=(result,spec,stop),daemon=True)
            ping.start()
            try:
                train(spec,source,Path('/content')/campaign/source.name,result,end,gpu)
            except Exception as exc:
                print('ROUND FAILED',source.name,repr(exc),flush=True)
                failed[source.name]=failed.get(source.name,0)+1
                if isinstance(exc,TimeoutError):break
                if len(pending)==1 and failed[source.name]<2:time.sleep(12)
            finally:
                stop.set()
                ping.join(2)
    finally:
        try:
            drive.flush_and_unmount()
        finally:
            runtime.unassign()
            watchdog.cancel()
