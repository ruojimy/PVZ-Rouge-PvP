"""Publish PvP83 r4."""
import argparse
import hashlib
import os
from pathlib import Path
import zipfile
import pvp83r3_release as parent

r, base = parent.r, parent.base
groups = (
    "pvp83r4", "pvp83r3", "pvp83r2", "pvp83", "pvp82r5", "pvp82r4", "pvp82r3", "pvp82", "pvp81",
    "timeout81", "pvp80", "flying80", "pvp78ai", "pvp78", "pvp79", "charm79",
)
AI_ARCHIVE = "PvZ-PvP83-AI-r4.zip"

source = parent.source.replace(parent.AI_ARCHIVE, AI_ARCHIVE)
source = source.replace(
    repr([("pvp76r3_audit", g) for g in parent.groups]),
    repr([("pvp76r3_audit", g) for g in groups]),
)
assert repr([("pvp76r3_audit", g) for g in groups]) in source
assert AI_ARCHIVE in source

# Exclude the local CUDA virtual environment, including copies inherited from older archives.
source = source.replace("    for scope in dev.OWNED_DIRS", "    dev.SKIP_DIRS.add('.venv-cuda')\n    for scope in dev.OWNED_DIRS")
source = source.replace("    status=dict(revision=REV", """    entries={k:v for k,v in entries.items() if '.venv-cuda' not in Path(k).parts}
    for rel in ['test_results/pvp83/r4/blend/release0.json','test_results/pvp83/r4/blend/release1.json','test_results/pvp83/r4/blend/guest0.json','test_results/pvp83/r4/blend/guest1.json','test_results/pvp83/r4/blend/guest_test.cpp','test_results/pvp83/r4/blend/guest-comparison.json','test_results/pvp83/r4/model-check.json','test_results/pvp83/r4/replay-transfer/test_pvp_replay_transfer.json','test_results/pvp83/r4/replay-transfer/test_pvp_spectators49.json','test_results/pvp83/r4/replay-target.py']:
        entries[rel]=ROOT/rel
    status=dict(revision=REV""")
# The packaged checks share read-only files and have separate temporary profiles.
start=source.index("    results = []", source.index("def smoke():"))
stop=source.index("    assert users()",start)
worker=source[start:stop].replace("    results = []\n    for name, label in cases:", "    def audit(case):\n        name,label=case")
worker=worker.replace("results.append(dict(", "return dict(").replace("report=str(folder/'results.json')))", "report=str(folder/'results.json'))")
worker += "    from concurrent.futures import ThreadPoolExecutor\n    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(audit,cases))\n"
source=source[:start]+worker+source[stop:]
source=source.replace("if rel in ('SHA256SUMS.txt'", "if '.venv-cuda' in Path(rel).parts: continue\n            if rel in ('SHA256SUMS.txt'")
source=source.replace("previous_source_set_retained=True","previous_source_set_retained=True,local_cuda_virtualenv_excluded=True")
source=source.replace("list(OUT.glob('packaged-*/results.json'))", "[Path(case['report']) for case in read(OUT/'packaged-feature-verification.json')['cases']]")
source=source.replace("    def audit(case):", """    import tempfile
    scratch=ROOT if 'LOCALAPPDATA' not in os.environ else Path(os.environ['LOCALAPPDATA'])/'PVZNativeTestScratch'
    scratch.mkdir(exist_ok=True)
    scratch=Path(tempfile.mkdtemp(prefix='pvp83r4-',dir=scratch))
    dump(OUT/'scratch-paths.json',dict(path=str(scratch)))
    def audit(case):""").replace("PVP_USERDATA=str(folder/'userdata')","PVP_USERDATA=str(scratch/label/'userdata')")
exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION = "1.6.0.83-typed.20261223-r4"
r.REV, r.PREVIOUS_REV = "pvp83-r4", "pvp83-r3"
r.CODE, r.NATIVE_RUN = 1223100, os.environ.get("PVZ_NATIVE_RUN_ID", "pvp83r4-20261223-d")
r.STAGE = base.ROOT / "dist/PvZ-PvP-Native-20261223-pvp83-r4"
r.OUT = base.ROOT / "test_results/pvp83/r4/release"
r.APK_DIR = base.ROOT / "dist/apk-pvp83-r4-20261223"
r.helpers.VERSION, r.helpers.OUT, r.helpers.STAGE = r.VERSION, r.OUT, r.STAGE
parent.parent.parent.parent.parent.parent.parent.previous.r4_groups = groups
base.previous.release = r


def regression_status():
    status = parent.regression_status()
    for key,count in (('test_pvp_replay_transfer',3),('test_pvp_spectators49',14)):
        rows=r.read(r.OUT.parent/'replay-transfer'/(key+'.json'))
        assert len(rows)==count and all(row['outcome']=='PASS' for row in rows)
    for mode in (0,1):
        report=r.read(r.OUT.parent/'blend'/('release%d.json'%mode))
        assert report['passed'] and len(report['checks'])==14
    assert r.read(r.OUT.parent/'blend/guest-comparison.json')['passed']
    assert r.read(r.OUT.parent/'model-check.json')['model_sha256']==r.sha(r.STAGE/'extract/data/pvp/ai/seat-policy-v1.json')
    status.update(replay_and_spectator_tests=17,blend_checks=14,guest_network_schedules=16)
    status.update(
        full_regression_rerun=False,
        full_regression_reason="Minor release (PvP83 r4); targeted audits verified on PvP83 r4 binaries including pvp83r4 checks; prior PvP83 r1 full-suite reference preserved.",
        targeted_audit_groups=list(groups),
        prior_full_regression_report=str(base.ROOT / "test_results/pvp83/full-suite-verified/summary.json"),
    )
    return status


r.regression_status = regression_status

USAGE = """PvP83 r4 独立 AI 包

内容：
- ai/seat-policy-v1.json（与 PvP83 r4 安装包内置的策略包相同）：保留植物选卡模型，僵尸选卡使用 2026-12-23 验收的第二轮 B3。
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
