"""Publish PvP82 r3 over PvP82 r2 (same pipeline; adds the pvp82r3 and charm79 groups)."""
import argparse
import os
import pvp82_release as parent

r, base = parent.r, parent.base
groups = ("pvp82r3", "pvp82", "pvp81", "timeout81", "pvp80", "flying80", "pvp78ai", "pvp78", "pvp79", "charm79")
source = parent.source.replace(repr([("pvp76r3_audit", g) for g in parent.groups]), repr([("pvp76r3_audit", g) for g in groups]))
source = source.replace("ROOT/'test_results/pvp82/verification.json'",
                        "ROOT/'test_results/pvp82/verification.json',ROOT/'test_results/pvp82/r2/verification.json',"
                        "ROOT/'test_results/pvp82/r3/verification.json'")
assert repr([("pvp76r3_audit", g) for g in groups]) in source
exec(compile(source, r.__file__, "exec"), r.__dict__)
r.VERSION="1.6.0.82-typed.20261207-r3"
r.REV,r.PREVIOUS_REV="pvp82-r3","pvp82-r2"
r.CODE,r.NATIVE_RUN=1207097,os.environ.get("PVZ_NATIVE_RUN_ID","pvp82r3-20261207-a")
r.STAGE=base.ROOT/"dist/PvZ-PvP-Native-20261207-pvp82-r3"
r.OUT=base.ROOT/"test_results/pvp82/r3/release"
r.APK_DIR=base.ROOT/"dist/apk-pvp82-r3-20261207"
r.helpers.VERSION,r.helpers.OUT,r.helpers.STAGE=r.VERSION,r.OUT,r.STAGE
parent.parent.parent.previous.r4_groups=groups
r.regression_status=parent.parent.parent.regression_status
base.previous.release=r

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("phase",choices=("backup","stage","smoke","apk","packages","promote"))
    action=ap.parse_args().phase
    r.OUT.mkdir(parents=True,exist_ok=True)
    if action=="backup":base.previous.backup()
    else:
        if action=="packages":
            base.source_review()
            parent.parent.check_ai()
        getattr(r,action)()
