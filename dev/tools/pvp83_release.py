"""Publish PvP83 over PvP82 r5 (14 balance updates + 腐化/透视 secrets + full regression verified)."""
import argparse
import hashlib
import os
from pathlib import Path
import zipfile
import pvp82r5_release as parent

r, base = parent.r, parent.base
groups = (
    "pvp83", "pvp82r5", "pvp82r4", "pvp82r3", "pvp82", "pvp81",
    "timeout81", "pvp80", "flying80", "pvp78ai", "pvp78", "pvp79", "charm79",
)
AI_ARCHIVE = "PvZ-PvP83-AI-r1.zip"

source = parent.source.replace("PvP82", "PvP83")
source = source.replace("PvZ-PvP83-AI-r5.zip", AI_ARCHIVE)
source = source.replace(
    "'MANIFEST-PvP80.json','MANIFEST-PvP81.json','MANIFEST-PvP83.json','STAGING_STATUS.json'",
    "'MANIFEST-PvP80.json','MANIFEST-PvP81.json','MANIFEST-PvP82.json','MANIFEST-PvP83.json','STAGING_STATUS.json'",
)
source = source.replace(
    repr([("pvp76r3_audit", g) for g in parent.groups]),
    repr([("pvp76r3_audit", g) for g in groups]),
)
source = source.replace(
    "ROOT/'test_results/pvp82/r5/verification.json'",
    "ROOT/'test_results/pvp82/r5/verification.json',"
    "ROOT/'test_results/pvp83/full-suite-verified/summary.json',"
    "ROOT/'test_results/pvp83/full-suite-verified/resume-evidence.json',"
    "ROOT/'test_results/pvp83/resume-snow-plan.json'",
)
source = source.replace(
    "    for scope in dev.OWNED_DIRS+['third_party/zlib-1.3.2-compress']:",
    "    for p in (ROOT/'extract/assets').rglob('*'):\n"
    "        if p.is_file(): entries[p.relative_to(ROOT).as_posix()]=p\n"
    "    for scope in dev.OWNED_DIRS+['third_party/zlib-1.3.2-compress']:",
)
assert repr([("pvp76r3_audit", g) for g in groups]) in source
assert AI_ARCHIVE in source
assert "'MANIFEST-PvP82.json','MANIFEST-PvP83.json'" in source
assert "test_results/pvp83/full-suite-verified/summary.json" in source

exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION = "1.6.0.83-typed.20261218-r1"
r.REV, r.PREVIOUS_REV = "pvp83-r1", "pvp82-r5"
r.CODE, r.NATIVE_RUN = 1218100, os.environ.get("PVZ_NATIVE_RUN_ID", "pvp83-20261218-a")
r.STAGE = base.ROOT / "dist/PvZ-PvP-Native-20261218-pvp83-r1"
r.OUT = base.ROOT / "test_results/pvp83/release"
r.APK_DIR = base.ROOT / "dist/apk-pvp83-20261218"
r.helpers.VERSION, r.helpers.OUT, r.helpers.STAGE = r.VERSION, r.OUT, r.STAGE
parent.parent.parent.parent.previous.r4_groups = groups
base.previous.release = r

FULL_SUITE = base.ROOT / "test_results/pvp83/full-suite-verified/summary.json"


def regression_status():
    status = parent.parent.parent.parent.regression_status()
    s = r.read(FULL_SUITE)
    if not s.get("success") or s.get("missing") or s["waivers"]["unexpected_nonpass"]:
        raise ValueError("Full regression suite did not pass cleanly: " + str(FULL_SUITE))
    if s["source_changed_during_run"] or s["fixture_changed_during_run"] or s["exe_changed_during_run"] or s["changed_binaries"]:
        raise ValueError("Full regression inputs or binaries moved during run")
    if s["binary_sha256"]["game"] != r.sha(r.STAGE / "PvZPvPNative.exe"):
        raise ValueError("Staged PvZPvPNative.exe differs from full-suite binary")
    for gate in ("pure_typed_gate", "combat_r4_gate", "flying_gate", "charm_gate", "fire_gate"):
        if not s[gate]["passed"]:
            raise ValueError("Production gate failed: " + gate)
    for rel, expected in r.read(FULL_SUITE.parent / "source-hashes.json").items():
        if r.sha(base.ROOT / rel) != expected:
            raise ValueError("Source changed after full-suite run: " + rel)
    status.update(
        full_regression_rerun=True,
        full_regression_passed=True,
        full_regression_counts=s["counts"],
        full_regression_report=str(FULL_SUITE),
        full_regression_waived=s["waived"],
        full_regression_modules=len(s["modules"]),
    )
    return status


r.regression_status = regression_status

USAGE = """PvP83 独立 AI 包

内容：ai/seat-policy-v1.json（与 PvP83 安装包内置的策略包相同）：适配 PvP83 244 张卡池（含腐化、透视秘籍）的选卡与禁卡策略，以及胜率模式 1v1 的局内策略偏移（plan 节）。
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
