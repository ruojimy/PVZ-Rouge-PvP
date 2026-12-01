from build_runner import HERE,ROOT,LIB,read,sha,replace
from pathlib import Path
import re
import json
import shutil
import subprocess

DEST=ROOT/'test_results/ai-pvp80-r1/reinforce-economy/room'
EXE=DEST/'b/Release/fast_room.exe'

def build():
    manifest=read(ROOT/'dist/latest-native-release.json')
    previous=read(ROOT/'test_results/ai-pvp80-r1/build.json')
    assert sha(manifest['target'])==sha(LIB/'PvZPvPNative.exe')==previous['exe']
    assert all(sha(LIB/(n+'.lib'))==h for n,h in previous['libraries'].items())
    src=DEST/'source';src.mkdir(exist_ok=True,parents=True)
    h=(ROOT/'src/ui/hand/ranked_fast_heads.h').read_text(encoding='utf8')
    h=replace(h,'std::vector<size_t> offers,bool pass){','std::vector<size_t> offers,bool pass,std::vector<std::pair<size_t,float>>* all=nullptr){')
    h=replace(h,'if(pass)candidates.push_back(none);','if(all)candidates=offers;\n    if(pass)candidates.push_back(none);')
    h=replace(h,'if(score>best_value){','if(all)all->emplace_back(id,score);\n        if(score>best_value){')
    (src/'study_ranked_heads.h').write_text(h,encoding='utf8')
    room=(ROOT/'build/pvp73-tools/ranked_draft_room.cpp').read_text(encoding='utf8')
    room=replace(room,'#include "ui/hand/ranked_fast_heads.h"','#include "study_ranked_heads.h"\n#include <set>')
    room=replace(room,'int main(){',(HERE/'ranked_options.inc').read_text(encoding='utf8')+'\nint main(){')
    room=replace(room,'}else if(q.at("op")=="selected"){','}else if(q.at("op")=="ranked_options"){out=ranked_options(room,action,q);\n                }else if(q.at("op")=="selected"){')
    (src/'fast_room.cpp').write_text(room,encoding='utf8')
    cmake=(HERE/'CMakeLists.txt').read_text(encoding='utf8').split('foreach(pair')[0].replace('set(AI "${WORKSPACE}/build/ai-nn")','set(AI "${ROOT}/build/ai-nn")')
    cmake+='add_executable(fast_room fast_room.cpp "${AI}/research_utf8.manifest")\ntarget_link_libraries(fast_room PRIVATE ${COMMON})\n'
    (src/'CMakeLists.txt').write_text(cmake,encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',(LIB.parent/'CMakeCache.txt').read_text(encoding='utf8'),re.M)[1]
    subprocess.run([cm,'-S',src,'-B',DEST/'b','-G','Visual Studio 17 2022','-A','x64','-DPIN_SOURCE='+ROOT.as_posix(),'-DPIN_LIB='+LIB.as_posix()],check=True)
    subprocess.run([cm,'--build',DEST/'b','--config','Release','--target','fast_room','--parallel','1'],check=True)
    for p in (ROOT/'test_results/ai-pvp80-r1/build/Release').glob('*.dll'):
        shutil.copyfile(p,EXE.parent/p.name)
    (DEST/'build.json').write_text(json.dumps(dict(exe=sha(EXE),release=previous['exe'],libs=previous['libraries'],header=sha(src/'study_ranked_heads.h'),source=sha(src/'fast_room.cpp'))),encoding='utf8')
if __name__=='__main__':build()
