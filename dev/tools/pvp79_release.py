"""Package the PC, Android and developer builds from the reviewed release pipeline."""
import argparse
import os
import sys
from pathlib import Path

import pvp77_release as base

r = base.release
source = base.previous.SOURCE.replace("PvP76", "PvP79")
source = source.replace("'MANIFEST-PvP79.json','STAGING_STATUS.json'", "'MANIFEST-PvP76.json','MANIFEST-PvP77.json','MANIFEST-PvP78.json','MANIFEST-PvP79.json','STAGING_STATUS.json'")
start = source.index("    cases = ", source.index("def smoke():"))
source = source[:start] + "    cases = [('pvp76r3_audit','pvp79')]\n" + source[source.index("    results = []",start):]
source = source.replace("timeout=300, creationflags", "timeout=1800, creationflags")
source = source.replace("    entries['README.md']=", '''    for pattern in ('src/ui/hand/rally79.h','build/typed72-integrated-v44/source/src/sim/typed/unburned_impact.h','build/typed72-integrated-v44/source/src/sim/typed/butter_crowns.inc','tools/pvp79_ui_hooks.*','test_results/pvp79/r2/release/*verification.json','test_results/pvp79/r2/android/interaction.json','test_results/pvp79/r2/full-suite-verified/summary.json','test_results/pvp79/r2/wave08-ai/results.json','test_results/pvp79/r2/release/packaged-gift-pvp79/results.json','test_results/pvp79/r3/release/packaged-gift-pvp79/results.json','test_results/pvp79/r3/android/interaction.json','assets/pvp79/*','extract/assets/_png/pvp79-*.png','build/Release/图片/黑蹦蹦僵尸.png','build/Release/图片/旋转菠萝.png','build/Release/音效/激光嗡鸣.wav','src/uitools/pvp79_checks.inc','test_results/pvp79/sound-audit.json','test_results/pvp79/full-suite-confirmed/summary.json','test_results/pvp79/release-confirmed/balance-verification.json','test_results/pvp79/android-confirmed/interaction.json','test_results/pvp79/extended-final/results.json','test_results/pvp79/release-confirmed/packaged-gift-pvp79/results.json'):
        for path in ROOT.glob(pattern): entries[path.relative_to(ROOT).as_posix()]=path
    entries['README.md']=''')
exec(compile(source, r.__file__, 'exec'), r.__dict__)
r.VERSION = '1.6.0.79-typed.20261130-r1'
r.REV,r.PREVIOUS_REV = 'pvp79-r1','pvp78-r4'
r.CODE,r.NATIVE_RUN = 1130087,os.environ.get('PVZ_NATIVE_RUN_ID','pvp79-20261130-e')
r.STAGE = base.ROOT/'dist/PvZ-PvP-Native-20261130-pvp79-r1'
r.APK_DIR = base.ROOT/'dist/apk-pvp79-r1-20261130'
r.OUT = base.ROOT/'test_results/pvp79/release-confirmed'
r2='--r2' in sys.argv
if r2:
    r.VERSION='1.6.0.79-typed.20261130-r2'
    r.REV,r.PREVIOUS_REV='pvp79-r2','pvp79-r1'
    r.CODE,r.NATIVE_RUN=1130088,os.environ.get('PVZ_NATIVE_RUN_ID','pvp79r2-20261130-f')
    r.STAGE=base.ROOT/'dist/PvZ-PvP-Native-20261130-pvp79-r2'
    r.APK_DIR=base.ROOT/'dist/apk-pvp79-r2-20261130'
    r.OUT=base.ROOT/'test_results/pvp79/r2/release'
r3='--r3' in sys.argv
if r3:
    r.VERSION='1.6.0.79-typed.20261130-r3'
    r.REV,r.PREVIOUS_REV='pvp79-r3','pvp79-r2'
    r.CODE,r.NATIVE_RUN=1130089,os.environ.get('PVZ_NATIVE_RUN_ID','pvp79r3-20261130-a')
    r.STAGE=base.ROOT/'dist/PvZ-PvP-Native-20261130-pvp79-r3'
    r.APK_DIR=base.ROOT/'dist/apk-pvp79-r3-20261130'
    r.OUT=base.ROOT/'test_results/pvp79/r3/release'
r.helpers.VERSION,r.helpers.OUT,r.helpers.STAGE=r.VERSION,r.OUT,r.STAGE
base.previous.release=r

def regression_status():
    staged = r.read(r.OUT/'packaged-feature-verification.json')
    case, = staged['cases']
    report = r.read(Path(case['report']))
    group, = report['checks']
    assert group['name']=='pvp79' and group['passed'] and not report['failures']
    assert len(group['evidence'])>=3 and all(row['passed'] for row in group['evidence'])
    assert case['executable_sha256']==r.sha(r.BUILD/'pvp76r3_audit.exe')
    assert r.sha(r.BUILD/'PvZPvPNative.exe')==r.sha(r.STAGE/'PvZPvPNative.exe')
    result=dict(targeted_verification_passed=True,targeted_report=case['report'])
    suite = r.OUT.parent/('full-suite-verified/summary.json' if r2 else 'full-suite-confirmed/summary.json')
    if not r3 and suite.exists():
        s=r.read(suite)
        assert s['binary_sha256']['game']==r.sha(r.STAGE/'PvZPvPNative.exe')
        result.update(full_regression_rerun=True,full_regression_passed=s['success'],full_regression_report=str(suite),full_regression_counts=s['counts'])
    else:
        result.update(full_regression_rerun=False,full_regression_passed=None,full_regression_counts=None,full_regression_report=None)
    return result

r.regression_status=regression_status
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('phase',choices=['backup','stage','smoke','apk','packages','promote'])
    parser.add_argument('--r2',action='store_true')
    parser.add_argument('--r3',action='store_true')
    phase=parser.parse_args().phase
    r.OUT.mkdir(exist_ok=True,parents=True)
    if phase=='backup':
        base.previous.backup()
    else:
        if phase=='smoke':os.environ['PVP76R3_AUDIT_CASE']='pvp79'
        if phase=='packages':base.source_review()
        getattr(r,phase)()
