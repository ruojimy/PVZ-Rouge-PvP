// PvP82 r5 targeted regression (12-13 AI round). Included by pvp76r3_audit.cpp after pvp82r4_checks.inc.
// 1) Ranked 1v1 strategy-plan offsets are AI-pack data (seat-policy-v1.json "plan", ranked_plan.h);
//    a pack without the section keeps the r4 built-in plant offset; a malformed section is ignored.
// 2) The packaged pack carries the r4 plant offset and the new zombie offset (verify-20261211/zombie-delta.json,
//    confirm-20261213: 593:314 only-wins over 3424 pairs with in-game greedy zombie decks).
namespace pvp82r5 {
namespace rp=typed72app::ranked_plan;
// Independent copy of test_results/ai-pvp82-r3/unified/verify-20261211/zombie-delta.json (phase-major, 3 x 11).
constexpr double zombie_theta[33]={0.0388,0.0592,0.1022,0.0574,-0.0779,-0.0777,0.0283,0.0978,0.1309,-0.1011,0.0315,
                                   0.1442,0.0567,-0.0558,0.0194,0.1491,-0.1088,-0.1005,0.0517,0.123,0.0055,0.134,
                                   0.0177,0.0643,-0.0173,0.0154,-0.1364,-0.0173,-0.1514,-0.1182,-0.0964,-0.1075,0.1212};
J side_json(const auto& names,const std::vector<double>& theta){
    J knobs=J::array(),rows=J::array();
    for(const auto* n:names)knobs.push_back(n);
    for(size_t r=0;r<3;++r){J row=J::array();for(size_t i=0;i<names.size();++i)row.push_back(theta[r*names.size()+i]);rows.push_back(row);}
    return J{{"knobs",knobs},{"theta",rows}};
}
J pack_with(const J& plan){return J{{"format","pvz-seat-policy-v1"},{"plan",plan}};}
std::vector<double> ramp(size_t n,double scale){std::vector<double> v;for(size_t i=0;i<n;++i)v.push_back(scale*double(i%7)-.3);return v;}
void near(double got,double want,const std::string& what){
    expect(std::abs(got-want)<=1e-9*std::max(1.,std::abs(want)),what+" "+std::to_string(got)+" != "+std::to_string(want));
}
}

J pvp82r5_checks(){
    J rows=J::array();
    // 安装的策略包带 plan 节：植物 = r4 偏移，僵尸 = 新训练偏移。
    rows.push_back(scenario("82r5.pack_plan_installed",[](){
        const auto& policy=seat_policy::installed();expect(!policy.is_null()&&seat_policy::compatible(policy),"policy not loaded");
        expect(policy.contains("plan"),"packaged policy has no plan section");
        const auto& o=pvp82r5::rp::installed();
        expect(o.source=="pack","plan offsets not taken from the pack: "+o.source);
        expect(o.phases[0]==150.&&o.phases[1]==420.,"phases");
        expect(o.plant.size()==36&&o.zombie.size()==33,"plan sizes");
        for(size_t r=0;r<3;++r)for(size_t i=0;i<12;++i)pvp82r5::near(o.plant[r*12+i],pvp82r5::rp::kBuiltinPlant[r][i],"plant theta "+std::to_string(r*12+i));
        for(size_t i=0;i<33;++i)pvp82r5::near(o.zombie[i],pvp82r5::zombie_theta[i],"zombie theta "+std::to_string(i));
        return J{{"revision",policy.at("revision")},{"source",o.source}};
    }));
    // 胜率模式 1v1：双方策略参数都按开局段 theta 缩放。
    rows.push_back(scenario("82r5.ranked_both_seats",[](){
        auto got=pvp82r4::plan_once(true);
        const auto pb=pvp82r4::plant_knobs(got[Seat::plant].raw),pl=pvp82r4::plant_knobs(got[Seat::plant].plan);
        for(size_t i=0;i<pb.size();++i)pvp82r5::near(pl[i],pb[i]*std::exp(pvp82r5::rp::kBuiltinPlant[0][i]),"plant knob "+std::to_string(i));
        const auto zb=pvp82r4::zombie_knobs(got[Seat::zombie].raw),zl=pvp82r4::zombie_knobs(got[Seat::zombie].plan);
        J ratios=J::array();int scaled=0;
        for(size_t i=0;i<zb.size();++i){
            pvp82r5::near(zl[i],zb[i]*std::exp(pvp82r5::zombie_theta[i]),"zombie knob "+std::to_string(i));
            if(std::abs(zb[i])>1e-12){++scaled;ratios.push_back(zl[i]/zb[i]);}else ratios.push_back(nullptr);
        }
        expect(scaled>=7,"too few non-zero zombie knobs");
        return J{{"zombie_ratios",ratios},{"scaled",scaled},{"time",got[Seat::zombie].time}};
    }));
    // 非胜率对局：双方都与 r22 完全一致。
    rows.push_back(scenario("82r5.unranked_unchanged",[](){
        auto got=pvp82r4::plan_once(false);
        const auto pb=pvp82r4::plant_knobs(got[Seat::plant].raw),pl=pvp82r4::plant_knobs(got[Seat::plant].plan);
        for(size_t i=0;i<pb.size();++i)expect(pb[i]==pl[i],"unranked plant knob changed "+std::to_string(i));
        const auto zb=pvp82r4::zombie_knobs(got[Seat::zombie].raw),zl=pvp82r4::zombie_knobs(got[Seat::zombie].plan);
        for(size_t i=0;i<zb.size();++i)expect(zb[i]==zl[i],"unranked zombie knob changed "+std::to_string(i));
        return J{{"plant",pb.size()},{"zombie",zb.size()}};
    }));
    // 解析：无 plan → r4 内置植物偏移；格式错误 → 整节忽略；合法 → 按包；只写一方 → 另一方不变。
    rows.push_back(scenario("82r5.plan_parse",[](){
        namespace rp=pvp82r5::rp;
        const auto check_builtin=[](const rp::Offsets& o,const std::string& why){
            expect(o.source=="builtin"&&o.plant.size()==36&&o.zombie.empty(),"expected builtin fallback: "+why);
            for(size_t i=0;i<12;++i)expect(o.plant[i]==rp::kBuiltinPlant[0][i],"builtin plant "+why);
        };
        check_builtin(rp::from_policy(J{{"format","pvz-seat-policy-v1"}}),"no plan");
        check_builtin(rp::from_policy(J()),"null policy");
        const auto zt=pvp82r5::ramp(33,.1),pt=pvp82r5::ramp(36,.05);
        J good{{"format",rp::kFormat},{"phases",{100.,300.}},{"plant",pvp82r5::side_json(rp::kPlantKnobs,pt)},{"zombie",pvp82r5::side_json(rp::kZombieKnobs,zt)}};
        const auto o=rp::from_policy(pvp82r5::pack_with(good));
        expect(o.source=="pack"&&o.phases[0]==100.&&o.phases[1]==300.,"valid plan not taken");
        for(size_t i=0;i<33;++i)expect(o.zombie[i]==zt[i],"zombie value "+std::to_string(i));
        for(size_t i=0;i<36;++i)expect(o.plant[i]==pt[i],"plant value "+std::to_string(i));
        J only_zombie=good;only_zombie.erase("plant");
        const auto z=rp::from_policy(pvp82r5::pack_with(only_zombie));
        expect(z.source=="pack"&&z.plant.empty()&&z.zombie.size()==33,"zombie-only plan");
        J bad=good;bad["format"]="other";check_builtin(rp::from_policy(pvp82r5::pack_with(bad)),"format");
        bad=good;bad["zombie"]["knobs"][0]="grave_max";check_builtin(rp::from_policy(pvp82r5::pack_with(bad)),"knob name");
        bad=good;bad["zombie"]["theta"][1].erase(0);check_builtin(rp::from_policy(pvp82r5::pack_with(bad)),"row size");
        bad=good;bad["plant"]["theta"][2][3]=1.5;check_builtin(rp::from_policy(pvp82r5::pack_with(bad)),"out of range");
        bad=good;bad["phases"]={420.,150.};check_builtin(rp::from_policy(pvp82r5::pack_with(bad)),"phase order");
        bad=good;bad.erase("phases");check_builtin(rp::from_policy(pvp82r5::pack_with(bad)),"no phases");
        return J{{"cases",10}};
    }));
    // 分段：开局 / 中期 / 死斗各用一行 theta。
    rows.push_back(scenario("82r5.plan_phases",[](){
        namespace rp=pvp82r5::rp;
        rp::Offsets o;o.source="pack";o.phases={100.,300.};o.zombie=pvp82r5::ramp(33,.1);
        J out=J::array();
        for(const auto& [time,row]:{std::pair{50.,0},{299.9,1},{300.,2},{900.,2}}){
            typed72app::AiPlanR22 p;p.side=Seat::zombie;p.grave_start=2.;p.detonate_value=3.;p.econ_goal=5.;
            rp::apply(o,p,Seat::zombie,time);
            pvp82r5::near(p.grave_start,2.*std::exp(o.zombie[size_t(row)*11]),"grave_start t="+std::to_string(time));
            pvp82r5::near(p.detonate_value,3.*std::exp(o.zombie[size_t(row)*11+10]),"detonate_value t="+std::to_string(time));
            expect(p.econ_goal==5.,"plant knob touched on the zombie seat");
            rp::apply(o,p,Seat::plant,time);
            expect(p.econ_goal==5.,"empty plant offsets must leave the plan unchanged");
            out.push_back(J{{"time",time},{"row",row}});
        }
        return J{{"checked",out}};
    }));
    return rows;
}
