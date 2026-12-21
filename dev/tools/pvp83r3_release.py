"""Publish PvP83 r3 over PvP83 r2 (trained AI draft head, hot-swap AI host decoupling, ordinary hook art, catapult HP-lock & dual-rally fixes, miner/catapult balance)."""
import argparse
import hashlib
import os
from pathlib import Path
import zipfile
import pvp83r2_release as parent

r, base = parent.r, parent.base
groups = (
    "pvp83r3", "pvp83r2", "pvp83", "pvp82r5", "pvp82r4", "pvp82r3", "pvp82", "pvp81",
    "timeout81", "pvp80", "flying80", "pvp78ai", "pvp78", "pvp79", "charm79",
)
AI_ARCHIVE = "PvZ-PvP83-AI-r3.zip"

source = parent.source.replace(parent.AI_ARCHIVE, AI_ARCHIVE)
source = source.replace(
    repr([("pvp76r3_audit", g) for g in parent.groups]),
    repr([("pvp76r3_audit", g) for g in groups]),
)
assert repr([("pvp76r3_audit", g) for g in groups]) in source
assert AI_ARCHIVE in source

exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION = "1.6.0.83-typed.20261221-r3"
r.REV, r.PREVIOUS_REV = "pvp83-r3", "pvp83-r2"
r.CODE, r.NATIVE_RUN = 1221102, os.environ.get("PVZ_NATIVE_RUN_ID", "pvp83r3-20261221-a")
r.STAGE = base.ROOT / "dist/PvZ-PvP-Native-20261221-pvp83-r3"
r.OUT = base.ROOT / "test_results/pvp83/r3/release"
r.APK_DIR = base.ROOT / "dist/apk-pvp83-r3-20261221"
r.helpers.VERSION, r.helpers.OUT, r.helpers.STAGE = r.VERSION, r.OUT, r.STAGE
parent.parent.parent.parent.parent.parent.previous.r4_groups = groups
base.previous.release = r


def regression_status():
    status = parent.parent.parent.parent.parent.parent.regression_status()
    status.update(
        full_regression_rerun=False,
        full_regression_reason="Minor release (PvP83 r3); targeted audits verified on PvP83 r3 binaries including new pvp83r3 AI hot-swap host checks; prior PvP83 r1 full-suite reference preserved.",
        targeted_audit_groups=list(groups),
        prior_full_regression_report=str(base.ROOT / "test_results/pvp83/full-suite-verified/summary.json"),
    )
    return status


r.regression_status = regression_status

USAGE = """PvP83 r3 独立 AI 包

内容：
- ai/seat-policy-v1.json（与 PvP83 r3 安装包内置的策略包相同）：合入 2026-12-21 新训练的 PvP83 胜率模式选卡/禁卡模型（植物保留 warm-coev-best，僵尸采用 r2b，盲测净胜 +58），以及胜率模式 1v1 的局内策略偏移（plan 节）。
- ai/seat-policy-v1.json.sha256：完整性校验文件；加载时若 SHA-256 不匹配或格式不兼容，会自动安全回退至游戏内置默认 AI 包。

热替换安装方式（支持 seat-policy-v2.json 与 seat-policy-v1.json，优先加载 v2）：
- 电脑版：把 ai 文件夹复制到存档目录（默认 %APPDATA%\\PVZ-PvP-Native\\pvp_userdata\\ai\\）即可热替换，无需重装游戏。
- 安卓：把 ai 文件夹复制到 Android/data/org.pvzrouge.pvzpvpnative/files/ai/ 即可热替换，无需重打包 APK。
"""


def check_ai():
    model = r.STAGE / "extract/data/pvp/ai/seat-policy-v1.json"
    model_sha = r.sha(model)
    sha_text = f"{model_sha}  seat-policy-v1.json\n"
    archive = base.ROOT / "dist" / AI_ARCHIVE
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(model, "ai/seat-policy-v1.json")
        z.writestr("ai/seat-policy-v1.json.sha256", sha_text)
        z.writestr("使用说明.txt", USAGE)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert hashlib.sha256(z.read("ai/seat-policy-v1.json")).hexdigest() == model_sha
        assert z.read("ai/seat-policy-v1.json.sha256").decode("utf8").strip().startswith(model_sha)
    r.dump(
        r.OUT / "ai-package-verification.json",
        dict(path=str(archive), sha256=r.sha(archive), model_sha256=model_sha),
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
