"""Build and verify the Windows, Android and developer artifacts for PvP84 r1.

Run the Windows and Linux/Android builds separately. Release publication is
a separate, explicitly authorized step after local promotion.
"""
import argparse
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from native_regression_report import combat_errors, digest, fire_errors, full_inventory, compare

OUT = ROOT / 'test_results/pvp84/r1/release'
STAGE = ROOT / 'dist/PvZ-PvP-Native-20261228-pvp84-r1'
BUILD = ROOT / 'build/app-typed72-v2/Release'
VERSION = '1.6.0.84-typed.20261228-r1'
REV = 'pvp84-r1'
CODE = 1228100
NATIVE_RUN = os.environ.get('PVZ_NATIVE_RUN_ID', 'pvp84r1-20261228-b')
PREVIOUS_REV = 'pvp83-r4'
APK_DIR = ROOT / 'dist/apk-pvp84-r1-20261228'
AI_NAME = 'PvZ-PvP84-AI-r1.zip'
GROUPS = ('pvp84','pvp83r4','pvp83r3','pvp83r2','pvp83','pvp82r5','pvp82r4','pvp82r3',
          'pvp82','pvp81','timeout81','pvp80','flying80','pvp78ai','pvp78','pvp79','pvp79_r5','charm79')
R3 = '--r3' in sys.argv
R2 = '--r2' in sys.argv or R3
if R2:
    OUT = ROOT / 'test_results/pvp84/r2/release'
    STAGE = ROOT / 'dist/PvZ-PvP-Native-20261229-pvp84-r2'
    VERSION,REV,CODE = '1.6.0.84-typed.20261229-r2','pvp84-r2',1229100
    NATIVE_RUN = os.environ.get('PVZ_NATIVE_RUN_ID', 'pvp84r2-20261229-a')
    PREVIOUS_REV = 'pvp84-r1'
    APK_DIR = ROOT / 'dist/apk-pvp84-r2-20261229'
    AI_NAME = 'PvZ-PvP84-AI-r2.zip'
    GROUPS = ('pvp84r2','pvp84','pvp83r4','pvp83r3','pvp83r2','pvp83','pvp82r3','pvp82','pvp80','pvp79','charm79')
if R3:
    OUT = ROOT / 'test_results/pvp84/r3/release'
    STAGE = ROOT / 'dist/PvZ-PvP-Native-20261229-pvp84-r3'
    VERSION,REV,CODE = '1.6.0.84-typed.20261229-r3','pvp84-r3',1229101
    NATIVE_RUN = os.environ.get('PVZ_NATIVE_RUN_ID', 'pvp84r3-20261229-a')
    PREVIOUS_REV = 'pvp84-r2'
    APK_DIR = ROOT / 'dist/apk-pvp84-r3-20261229'
    AI_NAME = 'PvZ-PvP84-AI-r3.zip'
    GROUPS = ('pvp84r3', *GROUPS, 'flying80', 'pvp81')
LABEL = 'PvP84 r3' if R3 else 'PvP84 r2' if R2 else 'PvP84 r1'
WSL = Path(r'\\wsl.localhost\Ubuntu\home\ruojimy\pvz-native-android')

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

helpers = module('r4_release_helpers', ROOT / 'tools/pvp743_release_r4.py')
sha, read, dump, tree, users, archive = (getattr(helpers, n) for n in ('sha','read','dump','tree','users','archive'))
helpers.VERSION, helpers.OUT, helpers.STAGE = VERSION, OUT, STAGE


def prepare():
    previous = read(ROOT/'dist/latest-native-release.json')
    assert previous['revision'] == PREVIOUS_REV
    dest = ROOT/'PVZ_rougePvP_native'
    current = sha(dest/'PvZPvPNative.exe')
    if R2:
        assert current == previous['exe_sha256']
    else:
        assert current in (previous['exe_sha256'], read(OUT.parents[1]/'local-20261228-170229/empty-slot-fix/launcher-verified.json')['exe_sha256'])
    launchers=[ROOT/'启动PvP.cmd',dest/'launch_pvp.cmd']
    before=dict(previous=previous,users=users(),launchers={str(p):sha(p) for p in launchers},
                current_exe_sha256=current,local_manifest=sha(dest/'SHA256SUMS'))
    assert sha(Path(previous['release'])/'PvZPvPNative.exe') == previous['exe_sha256']
    folder=ROOT/'backup-latest'
    folder.mkdir(exist_ok=True)
    rows=[]
    for name,k,h in [('previous-release.zip','pc_zip','pc_zip_sha256'),
                     ('previous-source.zip','developer_package','developer_sha256'),
                     ('previous-android.apk','apk','apk_sha256')]:
        source, target = Path(previous[k]),folder/name
        assert sha(source)==previous[h]
        tmp=folder/(name+'.next')
        assert not tmp.exists()
        shutil.copy2(source,tmp)
        assert sha(tmp)==previous[h]
        rows.append(dict(file=str(target),revision=PREVIOUS_REV,sha256=previous[h],original_file=str(source)))
    state=folder/'release-state-before.zip'
    tmp=folder/(state.name+'.next')
    assert not tmp.exists()
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        for p in launchers+[ROOT/'dist/latest-native-release.json']:
            z.write(p,p.relative_to(ROOT).as_posix())
        z.write(Path(previous['release'])/'extract/data/__init__.json',dest.name+'/extract/data/__init__.json')
    with zipfile.ZipFile(tmp) as z:
        assert z.testzip() is None
    rows.append(dict(file=str(state),revision=PREVIOUS_REV,sha256=sha(tmp)))
    for row in rows:
        target=Path(row['file'])
        os.replace(folder/(target.name+'.next'),target)
        assert sha(target)==row['sha256']
    state.with_suffix('.zip.sha256').write_text(rows[-1]['sha256']+'  '+state.name+'\n','utf8')
    dump(folder/'manifest.json',rows)
    dump(OUT/'promotion-before.json',before)
    dump(OUT/'backup-verification.json',dict(revision=PREVIOUS_REV,passed=True,artifacts=len(rows)))
    print('Verified previous release, single backup and local launcher snapshot',flush=True)

def regression_status():
    if R2:
        audits = read(OUT/'packaged-feature-verification.json')
        assert audits['passed'] and {v['case'] for v in audits['cases']}==set(GROUPS)
        assert sha(BUILD/'PvZPvPNative.exe')==sha(STAGE/'PvZPvPNative.exe')==read(OUT/'stage.json')['exe_sha256']
        assert read(STAGE/'extract/data/__init__.json')['BUILD']==VERSION
        assert read(OUT/'pc-smoke-verification.json')['passed']
        assert all(sha(ROOT/k)==v for k,v in read(OUT/'source-hashes.json').items())
        binary=sha(BUILD/'pvp76r3_audit.exe')
        for v in audits['cases']:
            assert v['passed'] and v['executable_sha256']==binary
            report=read(Path(v['report']))
            assert not report['failures'] and len(report['checks'])==1
            check=report['checks'][0]
            assert check['name']==v['case'] and check['passed'] and len(check['evidence'])==v['checks']>0
            assert all(e.get('passed',True) for e in check['evidence'] if isinstance(e,dict))
        return dict(full_regression_rerun=False, full_regression_passed=None, targeted_verification_passed=True,
                    targeted_audit_groups=list(GROUPS),targeted_scenarios=sum(v['checks'] for v in audits['cases']),
                    targeted_verification_report=str(OUT/'packaged-feature-verification.json'))

    summary=OUT.parent/'full-suite-release/summary.json'
    result=read(summary)
    ids=full_inventory(result,summary.parent)
    if result.get('scope')!='full' or result.get('build_version')!=VERSION:
        raise ValueError('Release requires a current full-suite report for '+VERSION)
    binaries={'game':'PvZPvPNative.exe','cpp_tests':'cpp_tests.exe','app_run':'app_run.exe','audit':'pvp744_r4_audit.exe',
              'fire':'fire741_production_audit.exe','charm':'pvp76r3_audit.exe','flying':'pvp76r3_audit.exe'}
    if (result.get('changed_binaries')!=[] or result['source_changed_during_run'] or result['fixture_changed_during_run']
            or result['exe_changed_during_run'] or result['binary_sha256']!={k:digest(BUILD/v) for k,v in binaries.items()}
            or digest(STAGE/'PvZPvPNative.exe')!=result['binary_sha256']['game']):
        raise ValueError('Release binaries or test inputs differ from full-suite evidence')
    for name,expected in read(summary.parent/'source-hashes.json').items():
        if digest(ROOT/name)!=expected: raise ValueError('Source changed after full-suite run: '+name)
    if (not result['pure_typed_gate']['passed'] or result['pure_typed_gate']['exit']!=0
            or not result['combat_r4_gate']['passed'] or result['combat_r4_gate']['exit']!=0
            or combat_errors(read(summary.parent/'combat-r4/results.json')) or not result['fire_gate']['passed']
            or fire_errors(read(summary.parent/'combat-r4/fire-matrix.json'))):
        raise ValueError('Required production gates missing or failed')
    for name in ('charm_gate','flying_gate'):
        assert result[name]['passed'] and result[name]['exit']==0
    assert result['success'] and not result['waivers']['unexpected_nonpass']
    assert not result['collection_mismatch'] and not result['missing'] and not result['counts']['SKIP']
    assert result['selected']==len(result['modules'])==204 and result['collected']==2366
    assert result['waivers']['policy_sha256']==read(OUT.parents[1]/'local-20261228-170229/full-suite/summary.json')['waivers']['policy_sha256']
    comparison=result['triage']
    baseline=Path(comparison['baseline'])
    last=read(OUT/'promotion-before.json')['previous'].get('full_regression_report')
    if (baseline.resolve()==summary.resolve() or (last and Path(last).resolve()!=baseline.resolve())
            or digest(baseline)!=comparison['baseline_sha256']):
        raise ValueError('Previous full-suite baseline missing or changed')
    previous=read(baseline)
    delta=compare(result,previous,ids,full_inventory(previous,baseline.parent))
    if comparison['comparison']!=delta: raise ValueError('Full-suite comparison differs from raw evidence')
    audits=read(OUT/'packaged-feature-verification.json')
    assert {v['case'] for v in audits['cases']}==set(GROUPS)
    assert all(v['passed'] and v['executable_sha256']==result['binary_sha256']['charm'] for v in audits['cases'])
    return dict(full_regression_rerun=True, full_regression_waived=result['waived'],
                targeted_verification_passed=True, targeted_audit_groups=list(GROUPS), full_regression_passed=result['success'],
                full_regression_counts=result['counts'], full_regression_report=str(summary),
                full_regression_baseline=str(baseline),full_regression_diff={k:len(v) for k,v in delta.items()},
                unwaived=len(result['waivers']['unexpected_nonpass']))

def stage():
    assert read(ROOT/'dist/latest-native-release.json')['revision']==PREVIOUS_REV
    if STAGE.exists(): assert read(STAGE/'release-revision.json')['delivery_revision']==REV
    assert read(ROOT/'extract/data/__init__.json')['BUILD'] == VERSION
    STAGE.mkdir(exist_ok=True); (STAGE/'extract').mkdir(exist_ok=True)
    for name in ['PvZPvPNative.exe','PvPUpdate.exe','relay.json']+[p.name for p in BUILD.glob('SDL2*.dll')]:
        shutil.copy2(BUILD/name, STAGE/name)
    for name in ['图片','音乐','音效']: shutil.copytree(BUILD/name, STAGE/name,dirs_exist_ok=True)
    for name in ['extract/data','extract/assets','fonts']: shutil.copytree(ROOT/name, STAGE/name,dirs_exist_ok=True)
    for name in ['更新说明-PvP84.md','更新公告-PvP84.txt']: shutil.copy2(ROOT/name, STAGE/name)
    (STAGE/'启动PvP.cmd').write_bytes(b'@echo off\r\nsetlocal\r\ncd /d "%~dp0"\r\n"%~dp0PvZPvPNative.exe" %*\r\nexit /b %errorlevel%\r\n')
    (STAGE/'启动说明.txt').write_text('PvP84 正式版\n\n完整解压后双击 启动PvP.cmd 或 PvZPvPNative.exe，无需 Python。\n默认存档与设置：%APPDATA%\\PVZ-PvP-Native\\pvp_userdata。\n保持 extract、图片、音乐、音效、fonts、relay.json 和 DLL 与 EXE 同目录。\n对战模式 → 本地演练 → 测试模式 可体验三个 Boss 和作弊器；合作第 8/16/24 关新增 Boss。\n联机请双方使用本次 '+REV+'。详细功能与验证范围见 更新说明-PvP84.md。\n异常退出请保留 crash-native.txt 和 reports 反馈。\n', 'utf-8-sig')
    dump(STAGE/'release-revision.json', dict(compatibility_build=VERSION, delivery_revision=REV,
         simulation=("typed84.3" if R3 else "typed84.2" if R2 else "typed84.1"), exe_sha256=sha(STAGE/"PvZPvPNative.exe"), formal_release=True, release_authorized_by_user=True, android_real_device_verified=False,
         default_performance_options={**{k:1 for k in helpers.FLAGS}, 'PVP744_STEP_BUDGET_MS':8}))
    dump(OUT/'stage.json', dict(exe_sha256=sha(STAGE/'PvZPvPNative.exe'), files=len(tree(STAGE))))
    print('PC release staged', flush=True)

def smoke():
    diagnostic_folder=OUT/('pc-smoke-'+sha(STAGE/'PvZPvPNative.exe')[:12]+'-'+sha(BUILD/'pvp76r3_audit.exe')[:8]);diagnostic_folder.mkdir(exist_ok=True)
    helpers.OUT=diagnostic_folder
    try: helpers.smoke()
    finally: helpers.OUT=OUT
    shutil.copy2(diagnostic_folder/'pc-smoke-verification.json',OUT/'pc-smoke-verification.json')
    # Exercise the current production-linked UI audit against the staged resources.
    cases = [('pvp76r3_audit', group) for group in sorted(GROUPS, key=lambda g: g not in ('pvp82r3','pvp80'))]
    import tempfile
    scratch=ROOT if 'LOCALAPPDATA' not in os.environ else Path(os.environ['LOCALAPPDATA'])/'PVZNativeTestScratch'
    scratch.mkdir(exist_ok=True)
    scratch=Path(tempfile.mkdtemp(prefix=REV+'-',dir=scratch))
    dump(OUT/'scratch-paths.json',dict(path=str(scratch)))
    def audit(case):
        name,label=case
        folder = OUT/('packaged-gift-'+label+'-'+sha(STAGE/'PvZPvPNative.exe')[:12]+'-'+sha(BUILD/'pvp76r3_audit.exe')[:8]); assert not folder.exists(); folder.mkdir()
        target = folder/'results.json' if label == 'material' else folder
        env = dict(os.environ, PVP76R3_AUDIT_CASE=label, PVZ_TEST_ROOT=str(STAGE), PVP_USERDATA=str(scratch/label/'userdata'),
                   SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
        with (folder/'audit.log').open('wb') as log:
            r = subprocess.run([str(BUILD/(name+'.exe')),str(target)], cwd=STAGE, env=env,
                               stdout=log, stderr=subprocess.STDOUT, timeout=1800, creationflags=0x08000000)
        if r.returncode != 0: return dict(case=label,passed=False,exit=r.returncode,report=str(folder))
        report = read(folder/'results.json')
        assert report.get('failures',report.get('errors',0)) == 0
        assert len(report['checks'])==1 and report['checks'][0]['passed'] and report['checks'][0]['name']==label
        evidence=report['checks'][0]['evidence']
        return dict(case=label, checks=len(evidence) if isinstance(evidence,list) else 1, passed=True,
                            executable_sha256=sha(BUILD/(name+'.exe')), report=str(folder/'results.json'))
    from concurrent.futures import ThreadPoolExecutor
    if R2:
        import time
        results=[]
        for case in cases:
            print('Checking',case[1],flush=True)
            result=audit(case)
            results.append(result)
            if not result['passed']:print('Failed',case[1],flush=True)
            time.sleep(3)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(audit,cases))
    assert not (STAGE/'pvp_userdata').exists()
    failures=[c for c in results if not c['passed']]
    if failures: raise AssertionError(failures)
    dump(OUT/'packaged-feature-verification.json', dict(passed=True,cases=results))
    print('Staged resources, Boss/UI, controls, weather and material checks passed', flush=True)

def apk():
    native = WSL/'candidates'/NATIVE_RUN
    assemblies = list(native.glob('apk-'+str(CODE)+'-*')); assert len(assemblies) == 1
    assembly = assemblies[0]
    source = WSL/'out'/f'PvZ-PvP-Native-{VERSION}-{CODE}-{NATIVE_RUN}.apk'
    folder = APK_DIR; folder.mkdir(exist_ok=True)
    dest = folder/source.name
    if not dest.exists(): shutil.copy2(source,dest)
    assert sha(dest) == sha(source)
    badging = (assembly/'badging.txt').read_text('utf8')
    assert f"package: name='org.pvzrouge.pvzpvpnative' versionCode='{CODE}' versionName='{VERSION}'" in badging
    assert "native-code: 'arm64-v8a'" in badging
    assert "application-label:'肉鸽植物大战僵尸'" in badging
    cert = (assembly/'certificate.txt').read_text('utf8')
    previous_cert = (assembly/'previous-certificate.txt').read_text('utf8')
    cert_sha = [x for x in cert.splitlines() if 'certificate SHA-256 digest:' in x]
    assert cert_sha and cert_sha == [x for x in previous_cert.splitlines() if 'certificate SHA-256 digest:' in x]
    assert CODE > read(OUT/'promotion-before.json')['previous']['android_version_code']
    hashes = {}; assets = {}; native_hashes = {}
    # Android's asset names are UTF-8 even when aapt leaves ZIP flag 11 unset.
    with zipfile.ZipFile(dest, metadata_encoding='utf-8') as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(set(z.namelist()))
        assert json.loads(z.read('assets/extract/data/__init__.json'))['BUILD'] == VERSION
        for p in (native/'jniLibs/arm64-v8a').glob('*.so'):
            assert hashlib.sha256(z.read('lib/arm64-v8a/'+p.name)).hexdigest() == sha(p)
            native_hashes[p.name] = sha(p)
        for p in (assembly/'assets').rglob('*'):
            if not p.is_file(): continue
            rel = p.relative_to(assembly/'assets').as_posix()
            assert hashlib.sha256(z.read('assets/'+rel)).hexdigest() == sha(p), rel
            assets[rel] = sha(p)
        # In particular, all current Terraria sound/graphics files and current data must ship.
        for scope in ['extract/data','extract/assets','fonts']:
            for rel,h in tree(ROOT/scope).items(): assert assets[scope+'/'+rel] == h, scope+'/'+rel
    for name in ['badging.txt','previous-badging.txt','certificate.txt','previous-certificate.txt','signature.log','sdl-java-patches.json']:
        shutil.copy2(assembly/name, OUT/('android-'+name))
    shutil.copy2(native/'source-arm64-v8a.after.sha256', OUT/'android-source.sha256')
    digest=sha(dest); dest.with_suffix('.apk.sha256').write_text(digest+'  '+dest.name+'\n','utf8')
    dump(OUT/'android-package-verification.json', dict(passed=True,apk=str(dest),sha256=digest,
         bytes=dest.stat().st_size,package='org.pvzrouge.pvzpvpnative',version_name=VERSION,
         version_code=CODE,abi=['arm64-v8a'],certificate_continuity_verified=True,
         certificate_sha256=cert_sha,zip_crc_verified=True,native_libraries=native_hashes,
         all_assets=assets,source_fingerprint_verified=True,real_device_verified=False,installed=False))
    print('Signed APK identity, upgrade continuity, libraries and all assets verified', flush=True)


def ai():
    model=STAGE/'extract/data/pvp/ai/seat-policy-v1.json'
    old=Path(read(OUT/'promotion-before.json')['previous']['release'])/'extract/data/pvp/ai/seat-policy-v1.json'
    assert model.read_text('utf8')==old.read_text('utf8').replace(read(OUT/'promotion-before.json')['previous']['version'],VERSION)
    path=ROOT/'dist'/AI_NAME
    assert not path.exists()
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(model,'ai/seat-policy-v1.json')
        z.writestr('ai/seat-policy-v1.json.sha256',sha(model)+'  seat-policy-v1.json\n')
        z.writestr('使用说明.txt',LABEL+' 独立 AI 包\n与本版本内置策略相同，沿用上一版的权重。将 ai 文件夹复制到游戏存档目录。已有自定义策略时请先保留原文件。\n')
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and z.read('ai/seat-policy-v1.json')==model.read_bytes()
        assert z.read('ai/seat-policy-v1.json.sha256').decode().startswith(sha(model))
    dump(OUT/'ai-package-verification.json',dict(passed=True,path=str(path),sha256=sha(path),model_sha256=sha(model)))

def pc():
    regression_status()
    for filename in ['pc-smoke-verification.json','packaged-feature-verification.json','ai-package-verification.json']:
        assert read(OUT/filename)['passed']
    files={p.relative_to(STAGE).as_posix():p for p in STAGE.rglob('*') if p.is_file() and p.name!='SHA256SUMS'}
    assert not any(Path(n).parts[0] in ('reports','pvp_userdata') for n in files)
    (STAGE/'SHA256SUMS').write_text(''.join(sha(p)+'  ./'+n+'\n' for n,p in sorted(files.items())),'utf8')
    files['SHA256SUMS']=STAGE/'SHA256SUMS'
    pc=archive(STAGE.with_suffix('.zip'),files,'PvZ-PvP-Native/'); pc.update(passed=True,payload=tree(STAGE))
    dump(OUT/'pc-package-verification.json',pc)
    print('Windows ZIP verified', pc['files'], pc['sha256'], flush=True)

def packages():
    regression=regression_status()
    for filename in ['pc-smoke-verification.json','packaged-feature-verification.json','android-package-verification.json','ai-package-verification.json']:
        assert read(OUT/filename)['passed']
    receipt=OUT/'pc-package-verification.json'
    if not receipt.exists():
        pc()
    windows=read(receipt)
    assert windows['passed'] and windows['crc_and_payload_verified']
    assert Path(windows['path'])==STAGE.with_suffix('.zip') and sha(Path(windows['path']))==windows['sha256']
    assert tree(STAGE)==windows['payload']
    previous=Path(read(OUT/'promotion-before.json')['previous']['developer_package']); entries={}; inherited=[]
    with zipfile.ZipFile(previous) as z:
        for info in z.infolist():
            if info.is_dir(): continue
            rel=info.filename.split('/',1)[1]
            if '.venv-cuda' in Path(rel).parts: continue
            if rel in ('SHA256SUMS.txt','MANIFEST-PvP74.3.json','MANIFEST-PvP74.4.json','MANIFEST-PvP76.json','MANIFEST-PvP77.json','MANIFEST-PvP78.json','MANIFEST-PvP79.json','MANIFEST-PvP80.json','MANIFEST-PvP81.json','MANIFEST-PvP82.json','MANIFEST-PvP83.json','MANIFEST-PvP84.json','STAGING_STATUS.json'): continue
            p=(ROOT/rel).resolve(); assert p.is_relative_to(ROOT.resolve())
            if p.is_file(): entries[rel]=p
            else: entries[rel]=z.read(info); inherited.append(rel)
    dev=module('developer_filter', ROOT/'build/pvp743-tools/package_dev743.py')
    for p in (ROOT/'extract/assets').rglob('*'):
        if p.is_file(): entries[p.relative_to(ROOT).as_posix()]=p
    for p in (ROOT/'assets/pvp83_hook').rglob('*'):
        if p.is_file(): entries[p.relative_to(ROOT).as_posix()]=p
    dev.SKIP_DIRS.add('.venv-cuda')
    for scope in dev.OWNED_DIRS+['third_party/zlib-1.3.2-compress']:
        entries.update(dict(dev.walk(ROOT/scope,scope)))
    for name in ['CMakeLists.txt','AGENTS.md','更新说明-PvP84.md','更新公告-PvP84.txt']:
        entries[name]=ROOT/name
    for rel in ['build/pvp743-tools/package_dev743.py','test_results/pvp743/t24-queue-20261116/package_release.py']:
        entries[rel]=ROOT/rel
    suite=OUT.parent/'full-suite-release'
    suite_files=[OUT/'source-hashes.json'] if R2 else [suite/n for n in ('summary.json','waivers-applied.json','failure-triage.json','input-versions.json','source-hashes.json',
              'collection.json','pure-typed-gate/pure-typed-gate.json','combat-r4/results.json','combat-r4/fire-matrix.json',
              'charm/gate.json','flying/gate.json')]
    for f in suite_files+[OUT/n for n in ('pc-smoke-verification.json','packaged-feature-verification.json',
              'android-package-verification.json','ai-package-verification.json')]+[Path(c['report']) for c in read(OUT/'packaged-feature-verification.json')['cases']]:
        assert f.is_file(), f
        entries[f.relative_to(ROOT).as_posix()]=f
    for rel,expected in read((OUT if R2 else suite)/'source-hashes.json').items():
        path=ROOT/rel
        assert sha(path)==expected
        entries[path.relative_to(ROOT).as_posix()]=path
    entries['README.md']=('# '+LABEL+' 开发者包\n\n完整生产源码、生成器、冻结生产内核和组合层及资源均在包内。变更见更新说明-PvP84.md。\n'
                          '构建步骤见 AGENTS.md 和 build/pvp743-tools/README-PvP74.3-dev.md。历史说明和证据按版本保留。\n'
                          'Android 使用本机 SDK、SDL 和独立签名配置。私钥不随包提供。\n').encode('utf8')
    assert all(not set(Path(n).parts).intersection({'.venv-cuda','pvp_userdata','.git','__pycache__'}) for n in entries)
    assert not [n for n in entries if Path(n).suffix.lower() in ('.jks','.keystore','.pem','.p12','.pfx','.env')]
    status=dict(revision=REV,compatibility_build=VERSION,formal_release=True,
                release_authorized_by_user=True,pc_package_verified=True,android_package_verified=True,
                android_real_device_verified=False,**regression,product_acceptance_passed=False)
    entries['STAGING_STATUS.json']=json.dumps(status,ensure_ascii=False,indent=2).encode('utf8')
    for n,p in entries.items():
        if Path(n).suffix in dev.TEXT_SUFFIXES:
            assert not dev.SECRET.search(p.read_bytes() if isinstance(p,Path) else p), 'Secret pattern in '+n
    hashes={n:sha(p) if isinstance(p,Path) else hashlib.sha256(p).hexdigest() for n,p in entries.items()}
    entries['MANIFEST-PvP84.json']=json.dumps(dict(revision=REV,base_archive_sha256=sha(previous),
       historical_metadata_retained=inherited,files=hashes,validation=status),ensure_ascii=False,indent=2).encode('utf8')
    hashes['MANIFEST-PvP84.json']=hashlib.sha256(entries['MANIFEST-PvP84.json']).hexdigest()
    entries['SHA256SUMS.txt']=''.join(h+'  '+n+'\n' for n,h in sorted(hashes.items())).encode('utf8')
    source=archive(STAGE.with_name('develop-'+STAGE.name+'.zip'),entries,'PvZ-PvP-Native-PvP84-src/')
    source.update(passed=True,previous_source_set_retained=True,local_cuda_virtualenv_excluded=True)
    dump(OUT/'source-package-verification.json',source)
    print('PC and developer ZIP CRC and every payload hash verified',flush=True)

def promote():
    regression=regression_status()
    import psutil
    pc=read(OUT/'pc-package-verification.json'); source=read(OUT/'source-package-verification.json'); apk=read(OUT/'android-package-verification.json')
    assert tree(STAGE)==pc['payload'] and all(x['passed'] for x in [pc,source,apk])
    for obj,key in [(pc,'path'),(source,'path'),(apk,'apk')]: assert sha(Path(obj[key]))==obj['sha256']
    before=read(OUT/'promotion-before.json'); previous=before['previous']
    assert read(ROOT/'dist/latest-native-release.json')==previous
    dest=ROOT/'PVZ_rougePvP_native'; assert sha(dest/'PvZPvPNative.exe')==before['current_exe_sha256']
    running=[p.info['pid'] for p in psutil.process_iter(['pid','exe']) if p.info['exe'] and Path(p.info['exe']).resolve()==(dest/'PvZPvPNative.exe').resolve()]
    assert not running, 'Existing game is running: '+str(running)
    assert sha(dest/'SHA256SUMS')==before['local_manifest']
    for line in (dest/'SHA256SUMS').read_text('utf8').splitlines():
        checksum, rel=line.split('  ./',1)
        assert sha(dest/rel)==checksum, rel
    before['users']=users()
    dump(OUT/'userdata-immediately-before.json',before['users'])
    assert '%~dp0pvp_userdata' in (dest/'launch_pvp.cmd').read_text('utf-8-sig')
    changed=[]
    for name,digest in pc['payload'].items():
        target=dest/name
        if not target.exists() or sha(target)!=digest:
            target.parent.mkdir(parents=True,exist_ok=True); temp=target.with_name(target.name+'.next'); assert not temp.exists()
            shutil.copy2(STAGE/name,temp); assert sha(temp)==digest; os.replace(temp,target); changed.append(name)
        assert sha(target)==digest
    assert all(sha(Path(p))==h for p,h in before['launchers'].items()) and users()==before['users']
    d=helpers.run_diagnostic(dest/'PvZPvPNative.exe',OUT/'root-launcher-check',
       dict(scenario='ordinary',units=20,warmup_seconds=0,seconds=3,audit_userdata=True),launcher=True)
    assert d['scheduling']['configuration']['metadata_view'] and d['backend_audit']['metadata_view']['private_adoptions']>0
    process=read(OUT/'root-launcher-check/process.json')[0]
    assert Path(process['exe'])==dest/'PvZPvPNative.exe'
    assert process['sha256']==sha(BUILD/'PvZPvPNative.exe')==pc['payload']['PvZPvPNative.exe']
    after=users(); dump(OUT/'userdata-after-promote.json',after); assert before['users']==after
    assert all(sha(Path(p))==h for p,h in before['launchers'].items())
    result=dict(passed=True,version=VERSION,revision=REV,updated_at=datetime.now().isoformat(),
        launcher=str(ROOT/'启动PvP.cmd'),target=str(dest/'PvZPvPNative.exe'),exe_sha256=sha(dest/'PvZPvPNative.exe'),
        release=str(STAGE),pc_zip=pc['path'],pc_zip_sha256=pc['sha256'],developer_package=source['path'],
        developer_sha256=source['sha256'],source_package='complete',apk=apk['apk'],apk_sha256=apk['sha256'],
        android_version_code=CODE,android_signature_continuity_verified=True,android_real_device_verified=False,
        all_user_files_preserved=True,userdata_files_verified=sum(len(x or {}) for x in before['users'].values()),
        shipped_files_verified=len(pc['payload']),changed_managed_files=changed,launcher_files_preserved=True,
        root_launcher_executed=True,pc_packaged_exe_run=True,defaults_verified=True,release_authorized_by_user=True,
        backup_revisions=[previous['revision']],backup_folder=str(ROOT/'backup-latest'),
        ai_policy_archive=str(ROOT/'dist'/AI_NAME),ai_policy_archive_sha256=sha(ROOT/'dist'/AI_NAME),
        **regression,product_acceptance_passed=False,
        github='not_published_this_revision',release_notes=str(ROOT/'更新说明-PvP84.md'),
        verification=str(OUT/'local-delivery-verification.json'))
    dump(OUT/'local-delivery-verification.json',result); dump(ROOT/'dist/latest-native-release.json',result)
    dump(ROOT/('dist/PvP84-'+REV.split('-')[-1]+'-发行清单.json'),result)
    print(json.dumps({k:result[k] for k in ['passed','revision','exe_sha256','userdata_files_verified','shipped_files_verified','root_launcher_executed']}),flush=True)

if __name__=='__main__':
    if not __debug__: raise SystemExit('Assertions are required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--r3',action='store_true',help='PvP84 r3 with targeted checks')
    parser.add_argument('--r2',action='store_true',help='PvP84 r2 with targeted checks')
    parser.add_argument('phase',choices=['prepare','stage','smoke','apk','ai','pc','packages','promote'])
    OUT.mkdir(exist_ok=True,parents=True)
    globals()[parser.parse_args().phase]()
