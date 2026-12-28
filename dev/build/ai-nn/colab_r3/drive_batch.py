"""Transfer a frozen batch and accept L4 heads through the private Drive folder."""

import argparse
import json
from pathlib import Path, PurePosixPath
import shutil
import time
import zipfile

from corpus import read_json, sha256, write_json


def copy_verified(source, target, expected):
    if target.exists() and sha256(target) == expected:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_suffix(target.suffix + ".partial")
    shutil.copyfile(source, staging)
    if sha256(staging) != expected:
        raise ValueError(f"Incomplete transfer: {source.name}")
    staging.replace(target)


def publish_batch(round_dir, drive_root, campaign_deadline):
    ready = read_json(round_dir / "cloud-ready.json")
    campaign = round_dir.parent.name
    spec = {
        "bundle_sha256": ready["bundle_sha256"],
        "manifest_sha256": ready["manifest_sha256"],
        "games": ready["games"],
        "jobs": ready["cloud_jobs"],
        "deadline": campaign_deadline,
    }
    outbox = drive_root / "outbox" / campaign / round_dir.name
    copy_verified(Path(ready["input"]), outbox / "bundle.zip", ready["bundle_sha256"])
    marker = outbox / "ready.json"
    if marker.exists():
        if read_json(marker) != spec:
            raise ValueError(f"Conflicting Drive job {outbox}")
    else:
        write_json(marker, spec)


def accept_batch(round_dir, archive, expected_sha):
    ready = read_json(round_dir / "cloud-ready.json")
    control = round_dir / "heads-control"
    control_receipt = read_json(control / "run-receipt.json")
    manifest_sha = ready["manifest_sha256"]
    if (control_receipt["manifest_sha256"] != manifest_sha
            or control_receipt["jobs_complete"] != ["P3_r4_focus_st5"]):
        raise ValueError("Local P3 control did not complete on this freeze")
    received = round_dir / "l4-heads.zip"
    copy_verified(archive, received, expected_sha)
    heads = round_dir / "heads"
    base = read_json(round_dir / "input/payload/base.json")
    done_files = ("candidate-draft.json", "report.json", "DONE")
    cloud_jobs = ready["cloud_jobs"]
    with zipfile.ZipFile(received) as package:
        names = package.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate archive members")
        receipt = json.loads(package.read("run-receipt.json"))
        process = json.loads(package.read("process-receipt.json"))
        if (receipt.get("gpu") != "NVIDIA L4" or receipt.get("mode") != "batch"
                or receipt.get("device") != "cuda" or receipt.get("manifest_sha256") != manifest_sha
                or receipt.get("games") != ready["games"] or receipt.get("jobs_requested") != cloud_jobs
                or set(receipt.get("jobs_complete", [])) != set(cloud_jobs)
                or process.get("returncode") != 0 or process.get("input_sha256") != ready["bundle_sha256"]):
            raise ValueError("Cloud receipt does not match the requested L4 batch")
        for job in cloud_jobs:
            path = PurePosixPath("jobs") / job
            dest = heads / path
            dest.mkdir(parents=True, exist_ok=True)
            for name in done_files:
                member = package.getinfo(str(path / name))
                if member.file_size > 30_000_000:
                    raise ValueError(f"Unexpected head artifact size {member.filename}")
                (dest / name).write_bytes(package.read(member))
        if "train.log" in names:
            (round_dir / "l4-train.log").write_bytes(package.read("train.log"))
    control_job = "P3_r4_focus_st5"
    (heads / "jobs" / control_job).mkdir(parents=True, exist_ok=True)
    for name in done_files:
        shutil.copyfile(control / "jobs" / control_job / name, heads / "jobs" / control_job / name)
    for job in [control_job, *cloud_jobs]:
        folder = heads / "jobs" / job
        candidate, report, done = (folder / name for name in done_files)
        info, log, model = read_json(done), read_json(report), read_json(candidate)
        if (info["input_sha256"] != manifest_sha or log["input_sha256"] != manifest_sha
                or info["candidate_sha256"] != sha256(candidate) or info["report_sha256"] != sha256(report)
                or log["config"]["id"] != job or model["zombie"] != base["zombie"] or model["keys"] != base["keys"]):
            raise ValueError(f"Invalid candidate {job}")
    combined = dict(receipt, jobs_requested=ready["head_jobs"], jobs_complete=ready["head_jobs"],
                    devices={control_job: control_receipt["gpu"], **dict.fromkeys(cloud_jobs, receipt["gpu"])})
    write_json(heads / "run-receipt.json", combined)
    write_json(round_dir / "cloud-verified.json",
               {"archive_sha256": expected_sha, "input_sha256": ready["bundle_sha256"], "receipt": receipt})
    return combined


def sync_once(run, drive_root):
    if drive_root.name != "pvp83-r3" or drive_root.parent.name != "PVZ_Rouge_AI_Sync" or not drive_root.is_dir():
        raise ValueError("Use the existing authorized PVZ_Rouge_AI_Sync/pvp83-r3 Drive directory")
    plan = read_json(run / "plan.json")
    for round_dir in sorted(run.glob("round[0-9][0-9]")):
        if (round_dir / "local-fallback-queued.json").exists():
            ready = drive_root / "outbox" / run.name / round_dir.name / "ready.json"
            if ready.is_file() and not (ready.parent / "local-claim.json").exists():
                ready.rename(ready.parent / "local-claim.json")
            continue
        if not (round_dir / "cloud-ready.json").is_file() or (round_dir / "cloud-verified.json").exists():
            continue
        publish_batch(round_dir, drive_root, plan["deadline"])
        inbox = drive_root / "inbox" / run.name / round_dir.name
        marker, archive = inbox / "result.json", inbox / "result.zip"
        if marker.is_file() and archive.is_file() and (round_dir / "heads-control/run-receipt.json").is_file():
            accept_batch(round_dir, archive, read_json(marker)["sha256"])


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    sync = commands.add_parser("sync")
    sync.add_argument("--run", type=Path, required=True)
    sync.add_argument("--drive-root", type=Path, required=True)
    sync.add_argument("--watch", action="store_true")
    accept = commands.add_parser("accept")
    accept.add_argument("--round", type=Path, required=True)
    accept.add_argument("--archive", type=Path, required=True)
    accept.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "accept":
        print(json.dumps(accept_batch(args.round, args.archive, args.sha256), ensure_ascii=False), flush=True)
        return
    from datetime import datetime
    deadline = datetime.fromisoformat(read_json(args.run / "plan.json")["deadline"]).timestamp()
    while time.time() < deadline:
        try:
            sync_once(args.run, args.drive_root)
        except (OSError, ValueError, KeyError) as exc:
            if not args.watch:
                raise
            print(f"Drive sync will retry: {exc}", flush=True)
        if not args.watch:
            return
        time.sleep(min(30, max(0, deadline - time.time())))


if __name__ == "__main__":
    main()
