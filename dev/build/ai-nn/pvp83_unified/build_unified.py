"""Build the research event_match with the unified per-seat battle network.

Starts from the pinned-release runner sources that build_runner.py already wrote into
<study>/build (session_control.cpp, event_match.cpp) and adds the unified controller.
Output: <study>/build-unified/Release/event_match.exe. Nothing under src/ or dist/ changes."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = Path(os.environ.get('PVP80_STUDY_OUT', ROOT / 'test_results/ai-pvp82-r2'))
if not OUT.is_absolute():OUT = ROOT / OUT
BASE = OUT / 'build'
BUILD_NAME = os.environ.get('UNIFIED_BUILD_NAME', 'build-unified')
BUILD = OUT / BUILD_NAME
# UNIFIED_PLAN_SCALE=1: the strategy plan of each seat (r22 planner output, every 1.5 s) is scaled
# per knob by exp(theta) from PVZ_PLAN_SCALE_PLANT / PVZ_PLAN_SCALE_ZOMBIE (comma lists; unset = unchanged).
PLAN_SCALE = os.environ.get('UNIFIED_PLAN_SCALE', '') == '1'
PLAN_PHASES = [150., 420.]
PLAN_KNOBS = {'plant': ['econ_goal', 'wall_goal', 'reserve', 'siege_gap', 'teleport_hp', 'panic_value', 'bomb_value',
                        'siege_step', 'siege_dwell', 'siege_lobs', 'rich', 'vine_reserve'],
              'zombie': ['grave_start', 'grave_max', 'grave_every', 'save_horizon', 'wave_base', 'wave_growth', 'wave_cap',
                         'wave_hold_max', 'teleport_hp', 'tend_every', 'detonate_value']}
PLAN_BLOCK = '''namespace unified_plan_scale {
inline std::vector<double> parse(const char* name){
    std::vector<double> v;const char* p=std::getenv(name);
    if(!p||!*p)return v;
    while(*p){char* end=nullptr;const double x=std::strtod(p,&end);if(end==p)throw std::runtime_error(std::string("bad ")+name);v.push_back(x);p=end;if(*p==',')++p;}
    return v;
}
// theta has n values (whole game) or 3n (phases split at PVZ_PLAN_PHASES, default 150,420 s).
inline void apply(AiPlanR22& p,double time){
    static const std::vector<double> sp=parse("PVZ_PLAN_SCALE_PLANT"),sz=parse("PVZ_PLAN_SCALE_ZOMBIE");
    static const std::vector<double> cuts=[]{auto c=parse("PVZ_PLAN_PHASES");if(c.empty())c={150.,420.};if(c.size()!=2)throw std::runtime_error("plan phases");return c;}();
    const bool plant=p.side==typed72::Seat::plant;const auto& s=plant?sp:sz;
    if(s.empty())return;
    double* fp[]={%s};
    double* fz[]={%s};
    const size_t n=plant?std::size(fp):std::size(fz);
    if(s.size()!=n&&s.size()!=3*n)throw std::runtime_error("plan scale size");
    const size_t at=s.size()==n?0:n*size_t(time<cuts[0]?0:time<cuts[1]?1:2);
    for(size_t i=0;i<n;++i){double* f=plant?fp[i]:fz[i];*f*=std::exp(s[at+i]);}
}
}
''' % (','.join('&p.' + k for k in PLAN_KNOBS['plant']), ','.join('&p.' + k for k in PLAN_KNOBS['zombie']))
LIB = ROOT / 'build/app-typed72-v2/Release'


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def once(text, old, new):
    assert text.count(old) == 1, old[:90]
    return text.replace(old, new)


SESSION_BLOCK = '''        if(layer=="r22" && unified::enabled()){
            static const std::string upure=std::getenv("PVZ_STUDY_PURE_R22")?std::getenv("PVZ_STUDY_PURE_R22"):"";
            slot->mover_on=false;
            if(!slot->mover.seeded){slot->mover.rng.seed(uint64_t(policy_seed_)*2654435761ull+uint64_t(side==Seat::zombie));slot->mover.seeded=true;}
            const unified::danger::ContactFn contact=[&m](double x,double y){
                    unified::danger::Contact k;const double tile=m.battle.runtime.tile;const auto& terrain=m.battle.terrain;
                    for(double dx:{-tile*.2,0.,tile*.2})for(double dy:{.1,-tile*.5,-tile*1.2}){
                        const auto col=int64_t(std::floor((x+dx)/tile)),row=int64_t(std::floor((y+dy)/tile));
                        if(terrain.outside(row,col))continue;
                        const auto& cell=terrain.native_at(row,col);
                        const std::string block=cell.block.present()?cell.block.get():std::string{};
                        if(block=="梯子块"||block=="上端梯子块"||block=="下端梯子块"||block=="孤独梯子块")k.ladder=true;
                        if(cell.belt.or_missing(false))k.belt=true;
                        if(block=="水"||block=="黑水")k.water=true;
                    }
                    return k;};
            const unified::danger::LaserFn laser=[&services](const std::string& id){return services.laser(id);};
            if(static const char* srcp=std::getenv("PVZ_DANGER_SOURCES");srcp&&*srcp){
                static std::ofstream src(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>(srcp))),std::ios::app);
                const auto* dme=view.player(side==Seat::plant?"plant":"zombie");
                for(;slot->dlog_seen<this->log_size();++slot->dlog_seen){
                    const auto row=this->log_entry(slot->dlog_seen);
                    if(!row.is_object()||row.value("event","")!="damage"||row.value("target","")!=seat_name(side))continue;
                    seat_ai::J out={{"t",view.time},{"seat",seat_name(side)},{"amount",row.value("amount",0.)},{"kind",row.value("kind","")},
                        {"source",row.contains("source_entity")?row["source_entity"]:seat_ai::J(nullptr)},{"deathmatch",view.deathmatch}};
                    if(dme)out["hero"]={dme->x,dme->y};
                    if(dme){seat_ai::J near=seat_ai::J::array();
                        for(const auto& un:view.units)if(un.side!=side&&un.hp>0&&std::abs(std::remainder(un.x-dme->x,view.width))<=30*view.tile)
                            near.push_back({un.card_id,int(std::remainder(un.x-dme->x,view.width)/view.tile),int((un.y-dme->y)/view.tile),un.id});
                        out["near"]=near;
                        if(const auto* f=view.player(side==Seat::plant?"zombie":"plant"))out["foe"]={int(std::remainder(f->x-dme->x,view.width)/view.tile),int((f->y-dme->y)/view.tile)};}
                    if(row.contains("source_entity")&&row["source_entity"].is_string()){
                        const std::string id=row["source_entity"].get<std::string>();
                        for(const auto& un:view.units)if(un.id==id){out["card"]=un.card_id;out["behavior"]=un.behavior;out["at"]={un.x,un.y};break;}
                        for(const auto& pl:view.players)if(pl.key==id||pl.seat==id){out["card"]="hero:"+pl.key;out["at"]={pl.x,pl.y};}
                        if(!out.contains("card"))if(const auto object=m.battle.native_objects.get(id))
                            if(const auto* ref=std::get_if<std::shared_ptr<typed72::CombatPlant>>(&*object);ref&&*ref){
                                const auto& pl=**ref;out["card"]="native-plant:"+pl.kind;out["cell"]={pl.cell.y,pl.cell.x};
                                bool listed=false;for(const auto& un:view.units)if(un.card_id.find(pl.kind)!=std::string::npos){listed=true;break;}
                                out["kind_in_view"]=listed;
                            }
                    }
                    src<<out.dump()<<std::endl;
                }
                src.flush();
            }
            if(static const char* tlp=std::getenv("PVZ_TIMELINE");tlp&&*tlp&&view.time>=slot->tl_next){
                // read-only timeline for the uncapped-time experiment: what each side is doing every 10 s
                static std::ofstream tl(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>(tlp))),std::ios::app);
                slot->tl_next=view.time+10.;
                if(const auto* me=view.player(side==Seat::plant?"plant":"zombie")){
                    int mob=0,stat=0,foe_mob=0,foe_stat=0,near=0;double own_hp=0,foe_hp=0;
                    for(const auto& un:view.units){if(un.hp<=0.)continue;
                        if(un.side==side){(un.mobile?mob:stat)++;own_hp+=un.hp;}
                        else{(un.mobile?foe_mob:foe_stat)++;foe_hp+=un.hp;
                            if(un.mobile&&std::abs(std::remainder(un.x-me->x,view.width))<6*view.tile&&std::abs(un.y-me->y)<2*view.tile)++near;}}
                    // the engine grants the plant 无土栽培 at deathmatch start (room_scheduler begin_deathmatch), outside the AI view
                    bool drafted=false;for(const auto& sct:me->secrets)if(sct.find("无土栽培")!=std::string::npos)drafted=true;
                    const bool hydro=drafted||(side==Seat::plant&&view.deathmatch);
                    seat_ai::J row={{"t",view.time},{"seat",seat_name(side)},{"x",me->x/view.tile},{"y",me->y/view.tile},{"hp",me->hp},
                        {"res",me->resource},{"dm",view.deathmatch},{"mobile",mob},{"static",stat},{"foe_mobile",foe_mob},{"foe_static",foe_stat},
                        {"own_unit_hp",own_hp},{"foe_unit_hp",foe_hp},{"near_enemies",near},{"hydro",hydro},{"hydro_drafted",drafted},{"secrets",me->secrets.size()},
                        {"mover",slot->mover_on},{"absent",me->absent}};
                    tl<<row.dump()<<std::endl;
                }
            }
            if(const auto* dme=view.player(side==Seat::plant?"plant":"zombie")){
                slot->dtrack.step(view,side,*dme,view.player(side==Seat::plant?"zombie":"plant"),contact,laser);
                ctl->log.v["danger_damage"]=slot->dtrack.damage;
                ctl->log.v["mover_explores"]=double(slot->mover.explores);
            }
            if(upure!="both" && upure!=seat_name(side)){
                const auto& net=unified::bundle().at("battle").at(side==Seat::plant?"plant":"zombie");
                if(!slot->umon)slot->umon.emplace(owner);
                const auto emit=[&](const seat_ai::J& cmd){return seat_ai::dispatch(slot->send,cmd);};
                slot->umon->r22_dir=slot->mover.r22_dir;
                slot->umon->before(*this,view,net,policy_seed_,emit);
                const auto* me=view.player(side==Seat::plant?"plant":"zombie");
                const auto* foe=view.player(side==Seat::plant?"zombie":"plant");
                if(me && foe){
                    if(side==Seat::zombie){
                        const auto e=unified::trunk(net.at("trunk"),unified::globals(view,side,*me,*foe,slot->mover.r22_dir).g);
                        slot->uflags.before(this->tick(),view,net,emit,e);
                    }
                    slot->mover.contact=contact;slot->mover.laser=laser;
                    slot->mover_on=slot->mover.step(view,side,*me,*foe,net,slot->umon->override_move,emit);
                    ctl->log.v["mover_vetoes"]=double(slot->mover.vetoes);
                    ctl->log.v["mover_danger_avoided"]=slot->mover.danger_avoided;
                    ctl->log.v["mover_cross_routes"]=double(slot->mover.cross_routes);
                    ctl->log.v["mover_cross_floor_routes"]=double(slot->mover.cross_floor_routes);
                    ctl->log.v["mover_cross_arrivals"]=double(slot->mover.cross_arrivals);
                    ctl->log.v["mover_cross_aborts"]=double(slot->mover.cross_aborts);
                    ctl->log.v["mover_gate_checks"]=double(slot->mover.gate_checks);
                    ctl->log.v["mover_gate_opens"]=double(slot->mover.gate_opens);
                }
                ctl->log.v["policy_decisions"]=double(slot->umon->decisions);
                ctl->log.v["mover_seconds"]=slot->mover.seconds;
                ctl->log.v["mover_switches"]=double(slot->mover.switches);
                ctl->log.v["mover_evaluations"]=double(slot->mover.evaluations);
                ctl->log.v["mover_unsupported"]=double(slot->mover.unsupported);
            }
        }else if(layer=="r22"){'''

BIND_OLD = '''            ctl->bind([s](const std::string& k,const ai::Args& a){
                if(s->monitor && (s->monitor->block(k)||s->flags.block(k,a)))return std::string{};'''
BIND_NEW = '''            ctl->bind([s](const std::string& k,const ai::Args& a){
                if(k=="move")for(const auto& [n,val]:a)if(n=="move"&&std::holds_alternative<double>(val))s->mover.r22_dir=int(std::get<double>(val));
                if(s->umon && (s->umon->block(k)||s->uflags.block(k,a)))return std::string{};
                if(k=="move"&&s->mover_on)return std::string{};
                if(s->monitor && (s->monitor->block(k)||s->flags.block(k,a)))return std::string{};'''


def main():
    subprocess.run(['python', str(HERE / 'gen_header.py')], check=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BASE / 'ai_nn_build.h', BUILD / 'ai_nn_build.h')
    session = (BASE / 'session_control.cpp').read_text(encoding='utf8')
    session = once(session, '#include "sim/typed72_app/ai/seat_policy.h"',
                   '#include "sim/typed72_app/ai/seat_policy.h"\n#include "unified_policy.h"')
    session = once(session, 'std::optional<seat_ai::Monitor> monitor;seat_ai::FlagController flags;',
                   'std::optional<seat_ai::Monitor> monitor;seat_ai::FlagController flags;'
                   'std::optional<unified::Monitor> umon;unified::FlagController uflags;unified::Mover mover;bool mover_on=false;unified::danger::DangerTracker dtrack;size_t dlog_seen=0;double tl_next=0;')
    session = once(session, '        if(layer=="r22"){', SESSION_BLOCK)
    session = once(session, BIND_OLD, BIND_NEW)
    if PLAN_SCALE:
        session = once(session, 'namespace pvz::typed72app {\nnamespace {', 'namespace pvz::typed72app {\n' + PLAN_BLOCK + 'namespace {')
        session = once(session, '        auto plan=slot->plan(in);\n', '        auto plan=slot->plan(in);\n        unified_plan_scale::apply(plan,in.time);\n')
    (BUILD / 'session_control.cpp').write_text(session, encoding='utf8')
    runner = (BASE / 'event_match.cpp').read_text(encoding='utf8')
    runner = once(runner, '#include "core/seat_policy.h"', '#include "core/seat_policy.h"\n#include "unified_policy.h"')
    runner = once(runner, 'J regular=nullptr,deploy=J::object(),groups=J::object(),decisions=J::object();',
                  'J regular=nullptr,deploy=J::object(),groups=J::object(),decisions=J::object(),movers=J::object();\n'
                  '    header["unified_revision"]=pvz::typed72app::unified::enabled()?pvz::typed72app::unified::bundle().at("revision"):J(nullptr);')
    runner = once(runner, 'if(auto it=metrics.find("policy_decisions");it!=metrics.end())decisions[s.name]=it->second;',
                  'if(auto it=metrics.find("policy_decisions");it!=metrics.end())decisions[s.name]=it->second;\n'
                  '                if(auto it=metrics.find("mover_seconds");it!=metrics.end())movers[s.name]={{"seconds",it->second},'
                  '{"switches",metrics.at("mover_switches")},{"evaluations",metrics.at("mover_evaluations")},{"unsupported",metrics.at("mover_unsupported")},'
                  '{"vetoes",metrics.count("mover_vetoes")?metrics.at("mover_vetoes"):0.},{"danger_avoided",metrics.count("mover_danger_avoided")?metrics.at("mover_danger_avoided"):0.},'
                  '{"explores",metrics.count("mover_explores")?metrics.at("mover_explores"):0.},{"damage",metrics.count("danger_damage")?metrics.at("danger_damage"):0.}};'
                  '                for(const char* k:{"cross_routes","cross_floor_routes","cross_arrivals","cross_aborts","gate_checks","gate_opens"})'
                  'if(auto it=metrics.find(std::string("mover_")+k);it!=metrics.end()&&movers.contains(s.name))movers[s.name][k]=it->second;')
    runner = once(runner, 'footer["decisions"]=decisions;', 'footer["decisions"]=decisions;footer["mover"]=movers;')
    (BUILD / 'event_match.cpp').write_text(runner, encoding='utf8')
    cmake = (HERE.parent / 'pvp80_r1/CMakeLists.txt').read_text(encoding='utf8')
    cmake = cmake.replace('"${CMAKE_CURRENT_BINARY_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}"',
                          '"${CMAKE_CURRENT_BINARY_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}" "${AI}/pvp83_unified"')
    cmake = cmake.replace('${CMAKE_CURRENT_SOURCE_DIR}/../../..', '${CMAKE_CURRENT_SOURCE_DIR}/../../..')
    (HERE / 'CMakeLists.txt').write_text(cmake, encoding='utf8')
    cache = (LIB.parent / 'CMakeCache.txt').read_text(encoding='utf8')
    cm = re.search(r'^CMAKE_COMMAND:INTERNAL=(.+)$', cache, re.M)[1]
    subprocess.run([cm, '-S', HERE, '-B', BUILD, '-G', 'Visual Studio 17 2022', '-A', 'x64',
                    '-DPIN_SOURCE=' + ROOT.as_posix(), '-DPIN_LIB=' + LIB.as_posix()], check=True)
    subprocess.run([cm, '--build', BUILD, '--config', 'Release', '--parallel', '2', '--target', 'event_match'], check=True)
    for f in (BASE / 'Release').glob('SDL2*.dll'):
        shutil.copyfile(f, BUILD / 'Release' / f.name)
    manifest = dict(event_match=sha(BUILD / 'Release/event_match.exe'), header=sha(HERE / 'unified_policy.h'),
                    session=sha(BUILD / 'session_control.cpp'), runner=sha(BUILD / 'event_match.cpp'),
                    base_build=json.loads((OUT / 'build.json').read_text(encoding='utf8')))
    if PLAN_SCALE:manifest['plan_knobs'] = PLAN_KNOBS;manifest['plan_phases'] = PLAN_PHASES
    (OUT / (BUILD_NAME + '.json')).write_text(json.dumps(manifest, indent=2), encoding='utf8')
    print(manifest['event_match'])


if __name__ == '__main__':
    main()
