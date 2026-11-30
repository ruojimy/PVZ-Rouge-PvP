"""Build a private copy of the r4 native libraries from its signed-off developer package."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from build_native import ROOT, sha, dump

PIN=ROOT/'build/ai79-r4-pin'
PIN_SOURCE=PIN/'s'
PIN_LIB=PIN/'b/Release'
MANIFEST=ROOT/'dist/PvP79-r4-发行清单.json'

def main():
    release=json.loads(MANIFEST.read_text(encoding='utf8'))
    package=Path(release['developer_package'])
    assert sha(package)==release['developer_sha256']
    assert sha(Path(release['release'])/'PvZPvPNative.exe')==release['exe_sha256']
    PIN_SOURCE.mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            rel=info.filename.partition('/')[2]
            if not rel or info.is_dir() or rel.startswith('build/ai-nn/'):continue
            target=(PIN_SOURCE/rel).resolve()
            assert target.is_relative_to(PIN_SOURCE.resolve())
            contents=archive.read(info)
            if target.exists() and hashlib.sha256(contents).hexdigest()==sha(target):continue
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(contents)
    reference=Path('PVZ-Rouge-v1.4.8/next-pvp71/modkit')
    source=ROOT.parent/reference; dest=PIN/reference
    if not (dest/'pvp/__init__.py').exists():
        shutil.copytree(source/'pvp',dest/'pvp',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(source/'pvzrouge_runtime_patch_source_20260904.py',dest/'pvzrouge_runtime_patch_source_20260904.py')
    faces=json.loads((PIN_SOURCE/'tools/pvp75_assets.json').read_text(encoding='utf8'))
    for key,digest in faces.items():
        if not key.startswith('face:'):continue
        original=Path(release['release'])/'图片'/key[5:]
        assert sha(original)==digest
        for sub in ('build/Release/图片','build/app-typed72-v2/Release/图片'):
            folder=PIN_SOURCE/sub;folder.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,folder/original.name)
    cache=(ROOT/'build/app-typed72-v2/CMakeCache.txt').read_text(encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',cache,re.M)[1]
    subprocess.run([cm,'-S',PIN_SOURCE,'-B',PIN/'b','-G','Visual Studio 17 2022','-A','x64','-DCMAKE_BUILD_TYPE=Release'],check=True)
    subprocess.run([cm,'--build',PIN/'b','--config','Release','--parallel','6','--target','pvzui','--','/p:CL_MPCount=4'],check=True)
    names=('pvzui','pvzcore','pvztyped72app','pvztyped72kernel','pvzsnapshot_zlib')
    dump(PIN/'built.json',{'package_sha256':sha(package),'source':str(PIN_SOURCE),'libraries':{n+'.lib':sha(PIN_LIB/(n+'.lib')) for n in names}})

if __name__=='__main__':main()
