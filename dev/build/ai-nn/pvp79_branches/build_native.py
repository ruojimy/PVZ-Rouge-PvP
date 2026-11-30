"""Build isolated study tools against the frozen shipping binary's own release libraries."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[2]
OUT = ROOT / 'test_results/ai-nn-pvp79-r4-branches-20261130-native'
BUILD = ROOT / 'build/ai79-branches-work'
LIB = ROOT / 'build/app-typed72-v2/Release'
VERSION = '1.6.0.79-typed.20261130-r4'

def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def dump(path, data):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    temp.replace(path)

def main():
    from pin_release import PIN, PIN_SOURCE, PIN_LIB, MANIFEST
    OUT.mkdir(exist_ok=True)
    release = json.loads(MANIFEST.read_text(encoding='utf8'))
    assert release['version'] == VERSION
    assert sha(Path(release['release'])/'PvZPvPNative.exe') == release['exe_sha256']
    package = Path(release['developer_package'])
    assert sha(package) == release['developer_sha256']
    sim = 'build/typed72-integrated-v44/source/src/sim/typed/'
    source_hashes = {}
    with zipfile.ZipFile(package) as archive:
        for name in archive.namelist():
            rel = name.partition('/')[2]
            if not rel.endswith(('.cpp','.inc','.h')): continue
            if not rel.startswith((sim,'src/sim/typed72_app/')) and rel not in ('src/ui/hand/ranked_fast_heads.h','src/ui/gen/pm_lobby_room.cpp','src/sim/pvp/battle_api.cpp'): continue
            official = hashlib.sha256(archive.read(name)).hexdigest()
            assert sha(PIN_SOURCE/rel) == official, rel
            source_hashes[rel] = official
    assert len(source_hashes) > 100
    manifest = {'version':VERSION,'release':release['exe_sha256'],'developer_package':release['developer_sha256'],
                'data_root':release['release'],'production_files':source_hashes,
                'libraries':{p.name:sha(p) for p in PIN_LIB.glob('*.lib') if p.stem in ('pvzui','pvzcore','pvztyped72app','pvztyped72kernel','pvzsnapshot_zlib')},
                'draft_bundle':sha(Path(release['release'])/'extract/data/pvp/ai/ranked-fast-heads.json')}
    assert manifest['libraries']==json.loads((PIN/'built.json').read_text(encoding='utf8'))['libraries']
    fp = hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    manifest['fingerprint'] = fp
    BUILD.mkdir(exist_ok=True)
    (BUILD/'ai_nn_build.h').write_text(f'#pragma once\n#define AI_NN_SIM_FINGERPRINT "{fp}"\n',encoding='utf8')
    cache=(ROOT/'build/app-typed72-v2/CMakeCache.txt').read_text(encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',cache,re.M)[1]
    alternate = 'contest' in sys.argv
    if 'event' in sys.argv or alternate:
        from instrument import generate
        name = 'contest_match.cpp' if alternate else 'event_match.cpp'
        (BUILD/name).write_text(generate((SOURCE.parent/'src/headless_match.cpp').read_text(encoding='utf8')),encoding='utf8')
    subprocess.run([cm,'-S',SOURCE,'-B',BUILD,'-G','Visual Studio 17 2022','-A','x64',
                    '-DPIN_SOURCE='+PIN_SOURCE.as_posix(),'-DPIN_LIB='+PIN_LIB.as_posix()],check=True)
    targets = ['contest_match'] if alternate else ['event_match','reference_match','ranked_draft_room','native_cold_export'] if 'event' in sys.argv else ['ranked_draft_room','native_cold_export','reference_match']
    subprocess.run([cm,'--build',BUILD,'--config','Release','--parallel','6','--target',*targets],check=True)
    for p in Path(release['release']).glob('SDL2*.dll'):
        dest=BUILD/'Release'/p.name
        if not dest.exists() or sha(dest)!=sha(p):shutil.copy2(p,dest)
    manifest['binaries']={p.stem:sha(p) for p in (BUILD/'Release').glob('*.exe')}
    manifest['study_sources']={p.name:sha(p) for p in SOURCE.iterdir() if p.suffix in ('.h','.py','.txt','.cpp')}
    dump(OUT/'build.json',manifest)

if __name__=='__main__': main()

