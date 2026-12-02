"""Publish PvP81 against the last formal PvP80 release."""
import argparse
import os
from pathlib import Path
import pvp80_release as parent

r, base = parent.r, parent.base
groups = ("timeout81", "pvp81", "pvp80", "flying80", "pvp78ai")
source = parent.source.replace("PvP80", "PvP81").replace("PvZ-PvP81-AI-v1.zip", "PvZ-PvP80-AI-v1.zip")
source = source.replace("'MANIFEST-PvP81.json','STAGING_STATUS.json'", "'MANIFEST-PvP80.json','MANIFEST-PvP81.json','STAGING_STATUS.json'")
source = source.replace(repr([("pvp76r3_audit", g) for g in parent.groups]), repr([("pvp76r3_audit", g) for g in groups]))
source = source.replace("STAGE.name+'-Developer-Package.zip'", "'develop-'+STAGE.name+'.zip'")
source = source.replace("ROOT/'test_results/pvp80/r2/android/interaction.json'", "ROOT/'test_results/pvp80/r2/android/interaction.json',ROOT/'test_results/pvp81/verification.json',ROOT/'test_results/pvp81/android/interaction.json',ROOT/'test_results/pvp81/若迹铭/r2-reproduced.log'")
source = source.replace("+'-'+sha(STAGE/'PvZPvPNative.exe')[:12]", "+'-'+sha(STAGE/'PvZPvPNative.exe')[:12]+'-'+sha(BUILD/'pvp76r3_audit.exe')[:8]")
source = source.replace("('pc-smoke-'+sha(STAGE/'PvZPvPNative.exe')[:12])", "('pc-smoke-'+sha(STAGE/'PvZPvPNative.exe')[:12]+'-'+sha(BUILD/'pvp76r3_audit.exe')[:8])")
exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION="1.6.0.81-typed.20261202-r1"
r.REV,r.PREVIOUS_REV="pvp81-r1","pvp80-r2"
r.CODE,r.NATIVE_RUN=1202094,os.environ.get("PVZ_NATIVE_RUN_ID","pvp81-20261202-a")
r.STAGE=base.ROOT/"dist/PvZ-PvP-Native-20261202-pvp81-r1"
r.OUT=base.ROOT/"test_results/pvp81/release"
r.APK_DIR=base.ROOT/"dist/apk-pvp81-20261202"
r.helpers.VERSION,r.helpers.OUT,r.helpers.STAGE=r.VERSION,r.OUT,r.STAGE
parent.previous.r4_groups=groups
r.regression_status=parent.regression_status
base.previous.release=r

def check_ai():
    import hashlib
    import zipfile
    model=r.STAGE/"extract/data/pvp/ai/seat-policy-v1.json"
    archive=base.ROOT/"dist/PvZ-PvP80-AI-v1.zip"
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert hashlib.sha256(z.read("ai/seat-policy-v1.json")).hexdigest()==r.sha(model)
    r.dump(r.OUT/"ai-package-verification.json",dict(path=str(archive),sha256=r.sha(archive),model_sha256=r.sha(model)))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("backup","stage","smoke","apk","packages","promote"))
    action=parser.parse_args().phase
    r.OUT.mkdir(parents=True,exist_ok=True)
    if action=="backup":base.previous.backup()
    else:
        if action=="packages":
            base.source_review()
            check_ai()
        getattr(r,action)()
