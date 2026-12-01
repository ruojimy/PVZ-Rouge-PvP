from common import *
import re
import shutil
import subprocess
from build_native import sha
from instrument import generate

def build():
    record=read(TRANSFER/'build.json')
    assert read(ROOT/'dist/latest-native-release.json')['version']==VERSION
    assert sha(RELEASE/'PvZPvPNative.exe')==record['exe_sha256']
    assert all(sha(PIN/'lib'/n)==h for n,h in record['libraries'].items())
    BUILD.mkdir(exist_ok=True)
    cards=read(RELEASE/'extract/data/pvp/ai/ranked-fast-heads.json')['keys']
    (BUILD/'night_cards.h').write_text('#pragma once\ninline const std::vector<std::string> night_card_ids={'+','.join(json.dumps(c,ensure_ascii=False) for c in cards)+'};\n',encoding='utf8')
    shutil.copyfile(HERE/'night_monitor.h',BUILD/'night_monitor.h')
    shutil.copyfile(PIN/'b/ai_nn_build.h',BUILD/'ai_nn_build.h')
    text=generate((HERE.parent/'src/headless_match.cpp').read_text(encoding='utf8'))
    text=text.replace('#include "event_control.h"','#include "night_monitor.h"').replace('branch_study::Monitor','branch_study::NightMonitor').replace('1.6.0.79-typed.20261130-r4',VERSION)
    (BUILD/'event_match.cpp').write_text(text,encoding='utf8')
    cache=(PIN/'b/CMakeCache.txt').read_text(encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',cache,re.M)[1]
    subprocess.run([cm,'-S',PREV,'-B',BUILD,'-G','Visual Studio 17 2022','-A','x64','-DPIN_SOURCE='+(PIN/'s').as_posix(),'-DPIN_LIB='+(PIN/'lib').as_posix()],check=True)
    subprocess.run([cm,'--build',BUILD,'--config','Release','--parallel','3','--target','event_match'],check=True)
    for f in RELEASE.glob('SDL2*.dll'):shutil.copyfile(f,BUILD/'Release'/f.name)
    save(OUT/'build.json',{'version':VERSION,'native_sha256':sha(BUILD/'Release/event_match.exe'),'release_sha256':record['exe_sha256'],'vocabulary':cards,'draft_sha256':record['draft_sha256']})
if __name__=='__main__':build()
