"""Publish PvP82 r5 over PvP82 r4 (AI round: ranked 1v1 plan offsets become AI-pack data, new zombie offset).

Same pipeline as r3; adds the pvp82r4 audit group and a new independent AI archive (PvZ-PvP82-AI-r5.zip)
that matches the packaged seat-policy-v1.json."""
import argparse
import hashlib
import os
import zipfile
import pvp82_release as parent

r, base = parent.r, parent.base
groups = ("pvp82r5", "pvp82r4", "pvp82r3", "pvp82", "pvp81", "timeout81", "pvp80", "flying80", "pvp78ai", "pvp78", "pvp79", "charm79")
AI_ARCHIVE = "PvZ-PvP82-AI-r5.zip"
source = parent.source.replace(repr([("pvp76r3_audit", g) for g in parent.groups]), repr([("pvp76r3_audit", g) for g in groups]))
source = source.replace("ROOT/'test_results/pvp82/verification.json'",
                        "ROOT/'test_results/pvp82/verification.json',ROOT/'test_results/pvp82/r2/verification.json',"
                        "ROOT/'test_results/pvp82/r3/verification.json',ROOT/'test_results/pvp82/r4/verification.json',"
                        "ROOT/'test_results/pvp82/r5/verification.json'")
assert repr([("pvp76r3_audit", g) for g in groups]) in source
assert source.count("PvZ-PvP80-AI-v1.zip") >= 2
source = source.replace("PvZ-PvP80-AI-v1.zip", AI_ARCHIVE)
exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION = "1.6.0.82-typed.20261213-r5"
r.REV, r.PREVIOUS_REV = "pvp82-r5", "pvp82-r4"
r.CODE, r.NATIVE_RUN = 1213099, os.environ.get("PVZ_NATIVE_RUN_ID", "pvp82r5-20261213-a")
r.STAGE = base.ROOT / "dist/PvZ-PvP-Native-20261213-pvp82-r5"
r.OUT = base.ROOT / "test_results/pvp82/r5/release"
r.APK_DIR = base.ROOT / "dist/apk-pvp82-r5-20261213"
r.helpers.VERSION, r.helpers.OUT, r.helpers.STAGE = r.VERSION, r.OUT, r.STAGE
parent.parent.parent.previous.r4_groups = groups
r.regression_status = parent.parent.parent.regression_status
base.previous.release = r

USAGE = """PvP82 r5 独立 AI 包

内容：ai/seat-policy-v1.json（与 PvP82 r5 安装包内置的策略包相同）：选卡与禁卡策略，以及胜率模式 1v1 的局内策略偏移（plan 节）。
电脑版：把 ai 文件夹复制到存档目录（默认 %APPDATA%\\PVZ-PvP-Native\\pvp_userdata\\ai\\）即可覆盖内置策略包。
安卓：复制到 Android/data/org.pvzrouge.pvzpvpnative/files/ai/seat-policy-v1.json。
说明：r5 及以后的版本读取 plan 节，换包即可同时更新选卡、禁卡和局内策略偏移；r4 及更早的版本只使用其中的选卡与禁卡部分。
"""


def check_ai():
    model = r.STAGE / "extract/data/pvp/ai/seat-policy-v1.json"
    archive = base.ROOT / "dist" / AI_ARCHIVE
    if not archive.exists():
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(model, "ai/seat-policy-v1.json")
            z.writestr("使用说明.txt", USAGE)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert hashlib.sha256(z.read("ai/seat-policy-v1.json")).hexdigest() == r.sha(model)
    r.dump(r.OUT / "ai-package-verification.json", dict(path=str(archive), sha256=r.sha(archive), model_sha256=r.sha(model)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("backup", "stage", "smoke", "apk", "packages", "promote"))
    action = ap.parse_args().phase
    r.OUT.mkdir(parents=True, exist_ok=True)
    if action == "backup":base.previous.backup()
    else:
        if action == "packages":
            base.source_review()
            check_ai()
        getattr(r, action)()
