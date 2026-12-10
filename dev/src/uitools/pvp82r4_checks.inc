// PvP82 r4 targeted regression (12-10 AI round). Included by pvp76r3_audit.cpp.
// 1) Ranked 1v1 plant strategy plan: every r22 knob is scaled by exp(theta) of the learned common offset
//    (frozen gate plan-fixed-20261209); unranked matches and the zombie plan are unchanged.
// 2) The packaged seat policy carries the new draft head and matches the running build.
namespace pvp82r4 {
// Independent copy of test_results/ai-pvp82-r3/unified/plan-fixed-20261209/fixed-plant-theta.json (phase 0: < 150 s).
constexpr double opening_theta[12]={0.2523,-0.0932,0.0022,0.0271,-0.0539,0.0784,0.0758,0.1052,0.1183,-0.0783,0.1233,-0.1829};
// The planner input holds views into the session; the r22 reference plan is recomputed inside the observer.
struct Captured{bool seen=false;double time=0.;typed72app::AiPlanR22 plan,raw;};
std::array<double,12> plant_knobs(const typed72app::AiPlanR22& p){
    return {p.econ_goal,p.wall_goal,p.reserve,p.siege_gap,p.teleport_hp,p.panic_value,p.bomb_value,
            p.siege_step,p.siege_dwell,p.siege_lobs,p.rich,p.vine_reserve};
}
std::array<double,11> zombie_knobs(const typed72app::AiPlanR22& p){
    return {p.grave_start,p.grave_max,p.grave_every,p.save_horizon,p.wave_base,p.wave_growth,p.wave_cap,
            p.wave_hold_max,p.teleport_hp,p.tend_every,p.detonate_value};
}
// Plan both seats once at the opening; return (seat -> captured planner input, memory and published plan).
std::map<Seat,Captured> plan_once(bool ranked){
    const auto hand=decks({"plant:向日葵","plant:豌豆射手","plant:坚果"},{"zombie:脑光墓碑","zombie:普通僵尸","zombie:路障僵尸"});
    auto h=battle_from_scenario({{"seed",8204},{"decks",hand},{"rules",{{"ranked",ranked},{"local_test_mode",false}}}});
    auto session=typed72app::Session::create(typed72app::export_cold(h.battle,8204),"家院");
    std::map<Seat,Captured> out;
    session->set_ai_plan_observer([&](Seat owner,const typed72app::AiPlannerInput& in,const typed72app::AiPlannerMemory& before,const typed72app::AiPlanR22& plan){
        auto& c=out[owner];c.seen=true;c.time=in.time;c.plan=plan;
        typed72app::AiPlannerR22 r(owner==Seat::plant?Seat::plant:Seat::zombie);r.set_memory(before);c.raw=r.plan(in);});
    for(int i=0;i<3;++i)session->step();
    for(const Seat s:{Seat::plant,Seat::zombie}){session->ai_observe(s);session->ai_plan(s,false);}
    expect(out[Seat::plant].seen&&out[Seat::zombie].seen,"plan observer not called");
    expect(out[Seat::plant].time<150.,"opening phase expected");
    return out;
}
}

J pvp82r4_checks(){
    J rows=J::array();
    // 胜率模式 1v1：植物策略参数按开局段 theta 缩放；僵尸不变。
    rows.push_back(scenario("82r4.ranked_plant_plan",[](){
        auto got=pvp82r4::plan_once(true);
        const auto base=pvp82r4::plant_knobs(got[Seat::plant].raw);
        const auto live=pvp82r4::plant_knobs(got[Seat::plant].plan);
        J ratios=J::array();int scaled=0;
        for(size_t i=0;i<base.size();++i){
            const double want=base[i]*std::exp(pvp82r4::opening_theta[i]);
            expect(std::abs(live[i]-want)<=1e-9*std::max(1.,std::abs(want)),"plant knob "+std::to_string(i)+" not scaled");
            if(std::abs(base[i])>1e-12){++scaled;ratios.push_back(live[i]/base[i]);}else ratios.push_back(nullptr);
        }
        expect(scaled>=8,"too few non-zero plant knobs");
        const auto zb=pvp82r4::zombie_knobs(got[Seat::zombie].raw),zl=pvp82r4::zombie_knobs(got[Seat::zombie].plan);
        for(size_t i=0;i<zb.size();++i)expect(zb[i]==zl[i],"zombie knob changed "+std::to_string(i));
        return J{{"ratios",ratios},{"scaled",scaled},{"time",got[Seat::plant].time}};
    }));
    // 非胜率对局：植物策略与 r22 完全一致。
    rows.push_back(scenario("82r4.unranked_plan_unchanged",[](){
        auto got=pvp82r4::plan_once(false);
        const auto base=pvp82r4::plant_knobs(got[Seat::plant].raw),live=pvp82r4::plant_knobs(got[Seat::plant].plan);
        for(size_t i=0;i<base.size();++i)expect(base[i]==live[i],"unranked plant knob changed "+std::to_string(i));
        return J{{"knobs",base.size()}};
    }));
    // 选卡头：安装的策略包带新选卡头，版本与当前构建一致。
    rows.push_back(scenario("82r4.draft_policy",[](){
        const auto& p=seat_policy::installed();expect(!p.is_null()&&seat_policy::compatible(p),"policy not loaded");
        const auto revision=p.at("revision").get<std::string>();
        expect(revision.rfind("draft-value-",0)==0,"draft head not updated: "+revision);
        const auto build=py_str(rd(pm_catalog::RULES,V("build")));
        expect(p.at("draft").at("build")==build,"policy draft build");
        const auto& model=ranked_fast_heads::configured();expect(model&&model->build==build,"configured draft head build");
        return J{{"revision",revision},{"build",build},{"vocabulary",model->keys.size()}};
    }));
    return rows;
}
