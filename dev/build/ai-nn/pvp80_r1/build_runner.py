from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = Path(os.environ.get('PVP80_STUDY_OUT', ROOT / 'test_results/ai-pvp80-r1'))
BUILD = OUT / 'build'
LIB = ROOT / 'build/app-typed72-v2/Release'
VERSION = os.environ.get('PVP80_VERSION', '1.6.0.80-typed.20261201-r1')
DEFAULT_MANIFEST = OUT / 'pinned-release.json'
if not DEFAULT_MANIFEST.exists():
    DEFAULT_MANIFEST = ROOT / 'dist/latest-native-release.json'
RELEASE_MANIFEST = Path(os.environ.get('PVP80_RELEASE_MANIFEST', DEFAULT_MANIFEST))

def read(p):
    return json.loads(Path(p).read_bytes())

def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def replace(src, old, new):
    assert src.count(old) == 1, old
    return src.replace(old, new)

def main():
    release = read(RELEASE_MANIFEST)
    assert release['version'] == VERSION
    official = Path(release['release'])
    assert sha(release['target']) == sha(official/'PvZPvPNative.exe') == sha(LIB/'PvZPvPNative.exe') == release['exe_sha256']
    assert sha(release['developer_package']) == release['developer_sha256']
    sources = {}
    with zipfile.ZipFile(release['developer_package']) as z:
        for entry in z.namelist():
            rel = entry.partition('/')[2]
            if rel.startswith(('src/sim/typed72_app/','build/typed72-integrated-v44/source/src/','src/core/','src/sim/pvp/','src/ui/hand/ranked_fast_heads')) and rel.endswith(('.h','.cpp','.inc')):
                h = hashlib.sha256(z.read(entry)).hexdigest()
                assert h == sha(ROOT/rel), rel
                sources[rel] = h
    assert len(sources) > 200
    libs = {p:sha(LIB/(p+'.lib')) for p in ['pvzcore','pvzui','pvztyped72app','pvztyped72kernel','pvzsnapshot_zlib']}
    manifest = dict(version=release['version'], exe=release['exe_sha256'], developer=release['developer_sha256'],
                    libraries=libs, source_count=len(sources), source_digest=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest())
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD/'ai_nn_build.h').write_text('#pragma once\n#define AI_NN_SIM_FINGERPRINT "'+manifest['source_digest']+'"\n',encoding='utf8')
    session = (ROOT/'src/sim/typed72_app/session.cpp').read_text(encoding='utf8')
    session = replace(session, 'if(!policy.is_null()){', '''static const std::string pure=std::getenv("PVZ_STUDY_PURE_R22")?std::getenv("PVZ_STUDY_PURE_R22"):"";
            if(!policy.is_null() && pure!="both" && pure!=seat_name(side)){''')
    (BUILD/'session_control.cpp').write_text(session,encoding='utf8')
    runner = (ROOT/'build/ai-nn/src/headless_match.cpp').read_text(encoding='utf8')
    runner = '#include "core/seat_policy.h"\n'+runner
    runner = replace(runner,'auto session=Session::create(load_corpus_entry(entry),entry.map);','auto cold=load_corpus_entry(entry);const auto rules=cold.cold.at("battle").at("rules");auto session=Session::create(std::move(cold),entry.map);')
    runner = replace(runner,'out<<header.dump()', '''header["rules"]=rules;
    const auto& policy=pvz::seat_policy::installed();
    header["revision"]=policy.is_null()?"absent":policy.at("revision").get<std::string>();
    J regular=nullptr,deploy=J::object(),groups=J::object(),decisions=J::object();
    out<<header.dump()''')
    runner = replace(runner,'const auto event=session->log_entry(log_read);','''const auto event=session->log_entry(log_read);
            if(event.value("event",std::string())=="deploy"){auto k=event.at("side").get<std::string>();deploy[k]=deploy.value(k,0)+1;}''')
    runner = replace(runner,'(void)session->ai_control(s.seat,"r22",','const auto& metrics=session->ai_control(s.seat,"r22",')
    runner = replace(runner,'++s.sends;if(!error.empty())++s.send_errors;', '''++s.sends;if(!error.empty())++s.send_errors;
                    if(error.empty() && (kind=="rally_group" || (kind=="rally" && payload.contains("color")))){
                        auto k=kind+"_"+payload.value("color",std::string());groups[k]=groups.value(k,0)+1;
                    }''')
    runner = replace(runner,'++s.control_ticks;', '''if(auto it=metrics.find("policy_decisions");it!=metrics.end())decisions[s.name]=it->second;
                ++s.control_ticks;''')
    runner = replace(runner,'session->step();','''session->step();
        if(session->tick()==18000)regular={{"finished",session->finished()},{"result",session->result_json()}};''')
    runner = replace(runner,'footer["ai"]=ai;', '''footer["regular"]=regular.is_null()?J{{"finished",session->finished()},{"result",session->result_json()}}:regular;
    footer["deploy"]=deploy;footer["groups"]=groups;footer["decisions"]=decisions;footer["ai"]=ai;''')
    (BUILD/'event_match.cpp').write_text(runner,encoding='utf8')
    src=HERE.parent/'pvp79_branches'
    cmake=(src/'CMakeLists.txt').read_text(encoding='utf8').replace('native_cold_export native_cold_export.cpp','native_cold_export "${AI}/pvp79_branches/native_cold_export.cpp"')
    cmake+='\ntarget_sources(event_match PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/session_control.cpp")\ntarget_include_directories(event_match PRIVATE "${ROOT}/src/sim/typed72_app/composition" "${ROOT}/src/sim/typed72_app/composition/probes" "${ROOT}/tools/typed72")\n'
    (HERE/'CMakeLists.txt').write_text(cmake,encoding='utf8')
    cache=(LIB.parent/'CMakeCache.txt').read_text(encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',cache,re.M)[1]
    subprocess.run([cm,'-S',HERE,'-B',BUILD,'-G','Visual Studio 17 2022','-A','x64','-DPIN_SOURCE='+ROOT.as_posix(),'-DPIN_LIB='+LIB.as_posix()],check=True)
    subprocess.run([cm,'--build',BUILD,'--config','Release','--parallel','2','--target','ranked_draft_room','native_cold_export','reference_match','event_match'],check=True)
    for f in official.glob('SDL2*.dll'):
        shutil.copyfile(f,BUILD/'Release'/f.name)
    assert libs == {p:sha(LIB/(p+'.lib')) for p in libs}
    manifest['binaries']={f.stem:sha(f) for f in (BUILD/'Release').glob('*.exe')}
    (OUT/'build.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')

if __name__=='__main__':
    main()
