"""Publish PvP80 using the existing release, backup and independent-userdata checks."""
import argparse
import os
from pathlib import Path
import pvp79_release as previous

base = previous.base
r = previous.r
groups = ("pvp80", "pvp78ai")
source = previous.source.replace("PvP79", "PvP80")
source = source.replace("'MANIFEST-PvP80.json','STAGING_STATUS.json'", "'MANIFEST-PvP79.json','MANIFEST-PvP80.json','STAGING_STATUS.json'")
source = source.replace("cases = [('pvp76r3_audit','pvp79')]", "cases = "+repr([("pvp76r3_audit", group) for group in groups]))
source = source.replace("env = dict(os.environ, PVZ_TEST_ROOT=str(STAGE)", "env = dict(os.environ, PVP76R3_AUDIT_CASE=label, PVZ_TEST_ROOT=str(STAGE)")
source = source.replace("    entries['README.md']=", """    for rel in read(OUT/'source-change-review.json')['files']:
        if not rel.startswith("build/typed72-match-v1/build/"):entries[rel]=ROOT/rel
    for path in (ROOT/'test_results/pvp80/interface/network/verification.json', ROOT/'test_results/pvp80/interface/verification.json', ROOT/'test_results/pvp80/android/interaction.json'):
        if path.is_file():entries[path.relative_to(ROOT).as_posix()]=path
    entries['README.md']=""")
source = source.replace("folder = OUT/('packaged-gift-'+label)", "folder = OUT/('packaged-gift-'+label+'-'+sha(STAGE/'PvZPvPNative.exe')[:12])")
source = source.replace("diagnostic_folder=OUT/'gift-pc-exe2'", "diagnostic_folder=OUT/('pc-smoke-'+sha(STAGE/'PvZPvPNative.exe')[:12])")
source = source.replace("        **regression,product_acceptance_passed=False,", """        ai_policy_archive=str(ROOT/'dist/PvZ-PvP80-AI-v1.zip'),ai_policy_archive_sha256=sha(ROOT/'dist/PvZ-PvP80-AI-v1.zip'),
        **regression,product_acceptance_passed=False,""")
exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION="1.6.0.80-typed.20261201-r1"
r.REV,r.PREVIOUS_REV="pvp80-r1","pvp79-r5"
r.CODE,r.NATIVE_RUN=1201092,os.environ.get("PVZ_NATIVE_RUN_ID","pvp80-20261201-d")
r.STAGE=base.ROOT/"dist/PvZ-PvP-Native-20261201-pvp80-r1"
r.APK_DIR=base.ROOT/"dist/apk-pvp80-r1-20261201"
r.OUT=base.ROOT/"test_results/pvp80/release"
r.helpers.VERSION,r.helpers.OUT,r.helpers.STAGE=r.VERSION,r.OUT,r.STAGE
base.previous.release=r
previous.r4=True
previous.r4_groups=groups
r.regression_status=previous.regression_status
def ai_archive():
    import zipfile
    import hashlib
    file=r.STAGE/"extract/data/pvp/ai/seat-policy-v1.json"
    notes=(r.STAGE/"更新说明-PvP80.md").read_text("utf8").split("### 独立更新 AI",1)[1].strip()
    archive=base.ROOT/"dist/PvZ-PvP80-AI-v1.zip"
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.write(file,"ai/seat-policy-v1.json")
        z.writestr("使用说明.txt",notes)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert hashlib.sha256(z.read("ai/seat-policy-v1.json")).hexdigest()==r.sha(file)
    r.dump(r.OUT/"ai-package-verification.json",dict(path=str(archive),sha256=r.sha(archive),model_sha256=r.sha(file)))
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("backup","stage","smoke","apk","packages","promote"))
    phase=parser.parse_args().phase
    r.OUT.mkdir(parents=True,exist_ok=True)
    if phase=="backup":base.previous.backup()
    else:
        if phase=="packages":
            base.source_review()
            ai_archive()
        getattr(r,phase)()
