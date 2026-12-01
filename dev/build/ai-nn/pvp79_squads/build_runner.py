from study import *
import re
def replace(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new)
def main():
    disk();BUILD.mkdir(exist_ok=True)
    rec=read(TRANSFER/'build.json')
    assert sha(RELEASE/'PvZPvPNative.exe')==rec['exe_sha256']
    assert all(sha(PIN/'lib'/k)==v for k,v in rec['libraries'].items())
    for f in ['night_cards.h','ai_nn_build.h']:shutil.copyfile(OLD/'build'/f,BUILD/f)
    ev=(PREV/'event_control.h').read_text(encoding='utf8')
    ev=replace(ev,'const Signals& sig){\n        std::array<Candidate,4>','const Signals& sig,const std::string& focus=""){\n        std::array<Candidate,4>')
    ev=replace(ev,'const bool producer=c.value("producer",false);','if(zombie && !focus.empty() && !grave && key!=focus)continue;\n            const bool producer=c.value("producer",false);')
    (BUILD/'event_control.h').write_text(ev,encoding='utf8')
    hdr=(OLD/'build/night_monitor.h').read_text(encoding='utf8')
    hdr=replace(hdr,'auto a=candidates(session,v,me,foe,sig);','auto a=candidates(session,v,me,foe,sig,cfg.value("target_card",std::string()));')
    hdr=replace(hdr,'const size_t index=events.size();','''if(cfg.contains("target_card"))for(auto k:{"zombie:黑路障僵尸","zombie:路灯花僵尸","zombie:盾卫僵尸","zombie:钩索僵尸"})x.push_back(double(a[1].card==k));
        const size_t index=events.size();''')
    (BUILD/'night_monitor.h').write_text(hdr,encoding='utf8')
    shutil.copyfile(SRC/'squad_policy.h',BUILD/'squad_policy.h')
    t=(OLD/'build/event_match.cpp').read_text(encoding='utf8')
    t=replace(t,'#include "night_monitor.h"','#include "squad_policy.h"')
    t=replace(t,'J opponent=nullptr;','squad_study::Controller squads(config);\n    J opponent=nullptr;')
    key='(void)session->ai_control(s.seat,"r22",[&](const std::string& kind,const ai::Args& data){'
    t=replace(t,key,'if(s.seat==Seat::zombie)squads.before(*session,send_option);\n                '+key+'\n                    if(s.seat==Seat::zombie && squads.intercept(*session,kind,data))return std::string();')
    t=replace(t,'++s.control_ticks;','if(s.seat==Seat::zombie)squads.after(*session);\n                ++s.control_ticks;')
    t=replace(t,'footer["deployments"]=deployments;', '''footer["squads"]={{"rows",squads.rows},{"actions",squads.actions},{"blocked",squads.blocked},{"checks",squads.checks},{"splits",squads.splits},{"verified",squads.verified}};
    footer["deployments"]=deployments;''')
    (BUILD/'event_match.cpp').write_text(t,encoding='utf8')
    cm=re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$',(PIN/'b/CMakeCache.txt').read_text(),re.M)[1]
    subprocess.run([cm,'-S',PREV,'-B',BUILD,'-G','Visual Studio 17 2022','-A','x64',
        '-DPIN_SOURCE='+(PIN/'s').as_posix(),'-DPIN_LIB='+(PIN/'lib').as_posix()],check=True)
    subprocess.run([cm,'--build',BUILD,'--config','Release','--parallel','3','--target','event_match'],check=True)
    for f in RELEASE.glob('SDL2*.dll'):shutil.copyfile(f,BINARY.parent/f.name)
    save(OUT/'build.json',dict(runner=sha(BINARY),version=VERSION,official_exe=rec['exe_sha256'],libs=rec['libraries'],
        source={n:sha(BUILD/n) for n in ['event_match.cpp','night_monitor.h','squad_policy.h','event_control.h']},draft=rec['draft_sha256']))
if __name__=='__main__':main()

