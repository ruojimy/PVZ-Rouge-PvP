"""Publish PvP83 r2 over PvP83 r1 (minor release: balance, secrets, hook metal equipment, IZ isolation/2s interval)."""
import argparse
import hashlib
import os
from pathlib import Path
import zipfile
import pvp83_release as parent

r, base = parent.r, parent.base
groups = (
    "pvp83r2", "pvp83", "pvp82r5", "pvp82r4", "pvp82r3", "pvp82", "pvp81",
    "timeout81", "pvp80", "flying80", "pvp78ai", "pvp78", "pvp79", "charm79",
)
AI_ARCHIVE = "PvZ-PvP83-AI-r2.zip"

source = parent.source.replace(parent.AI_ARCHIVE, AI_ARCHIVE)
source = source.replace(
    repr([("pvp76r3_audit", g) for g in parent.groups]),
    repr([("pvp76r3_audit", g) for g in groups]),
)
source = source.replace(
    "    for p in (ROOT/'extract/assets').rglob('*'):\n"
    "        if p.is_file(): entries[p.relative_to(ROOT).as_posix()]=p\n",
    "    for p in (ROOT/'extract/assets').rglob('*'):\n"
    "        if p.is_file(): entries[p.relative_to(ROOT).as_posix()]=p\n"
    "    for p in (ROOT/'assets/pvp83_hook').rglob('*'):\n"
    "        if p.is_file(): entries[p.relative_to(ROOT).as_posix()]=p\n",
)
assert repr([("pvp76r3_audit", g) for g in groups]) in source
assert AI_ARCHIVE in source
assert "assets/pvp83_hook" in source

exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION = "1.6.0.83-typed.20261221-r2"
r.REV, r.PREVIOUS_REV = "pvp83-r2", "pvp83-r1"
r.CODE, r.NATIVE_RUN = 1221101, os.environ.get("PVZ_NATIVE_RUN_ID", "pvp83r2-20261221-a")
r.STAGE = base.ROOT / "dist/PvZ-PvP-Native-20261221-pvp83-r2"
r.OUT = base.ROOT / "test_results/pvp83/r2/release"
r.APK_DIR = base.ROOT / "dist/apk-pvp83-r2-20261221"
r.helpers.VERSION, r.helpers.OUT, r.helpers.STAGE = r.VERSION, r.OUT, r.STAGE
parent.parent.parent.parent.parent.previous.r4_groups = groups
base.previous.release = r


def regression_status():
    status = parent.parent.parent.parent.parent.regression_status()
    status.update(
        full_regression_rerun=False,
        full_regression_reason="Minor release (PvP83 r2); temperature-controlled serial targeted audits verified on PvP83 r2 binaries; prior PvP83 r1 full-suite reference preserved.",
        targeted_audit_groups=list(groups),
        prior_full_regression_report=str(base.ROOT / "test_results/pvp83/full-suite-verified/summary.json"),
    )
    return status


r.regression_status = regression_status

USAGE = """PvP83 r2 独立 AI 包

内容：ai/seat-policy-v1.json（与 PvP83 r2 安装包内置的策略包相同）：适配 PvP83 r2 244 张卡池与最新数值的选卡与禁卡策略，以及胜率模式 1v1 的局内策略偏移（plan 节）。
电脑版：把 ai 文件夹复制到存档目录（默认 %APPDATA%\\PVZ-PvP-Native\\pvp_userdata\\ai\\）即可覆盖内置策略包。
安卓：复制到 Android/data/org.pvzrouge.pvzpvpnative/files/ai/seat-policy-v1.json。
"""


def check_ai():
    model = r.STAGE / "extract/data/pvp/ai/seat-policy-v1.json"
    archive = base.ROOT / "dist" / AI_ARCHIVE
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(model, "ai/seat-policy-v1.json")
        z.writestr("使用说明.txt", USAGE)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert hashlib.sha256(z.read("ai/seat-policy-v1.json")).hexdigest() == r.sha(model)
    r.dump(
        r.OUT / "ai-package-verification.json",
        dict(path=str(archive), sha256=r.sha(archive), model_sha256=r.sha(model)),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("backup", "stage", "smoke", "apk", "packages", "promote"))
    action = ap.parse_args().phase
    r.OUT.mkdir(parents=True, exist_ok=True)
    if action == "backup":
        base.previous.backup()
    else:
        if action == "packages":
            base.source_review()
            check_ai()
        getattr(r, action)()
