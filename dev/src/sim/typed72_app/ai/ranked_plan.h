#pragma once
// PvP82 r5: ranked 1v1 strategy-plan offsets as AI-pack data.
//
// The r22 planner output of a seat is scaled knob by knob by exp(theta), with one theta row per
// phase: opening (< phases[0] s), middle (< phases[1] s), deathmatch. The offsets live in the
// installed seat policy (seat-policy-v1.json, section "plan"), so a new AI pack can change them
// without a rebuild:
//   "plan": {"format": "pvz-ranked-plan-offset-1", "phases": [150, 420],
//            "plant":  {"knobs": [12 names], "theta": [[12], [12], [12]]},
//            "zombie": {"knobs": [11 names], "theta": [[11], [11], [11]]}}
// The section is authoritative: a side it leaves out plays the plain r22 plan. A pack without a
// "plan" section, or with a malformed one, keeps the PvP82 r4 built-in plant offset (zombie
// unchanged). Builds older than r5 do not read "plan" at all. Only ranked 1v1 matches use it.
#include "core/seat_policy.h"
#include "sim/typed72_app/ai_planner_r22.h"
#include <array>
#include <cmath>
#include <mutex>
#include <string>
#include <vector>

namespace pvz::typed72app::ranked_plan {
using Json=nlohmann::json;
inline constexpr const char* kFormat="pvz-ranked-plan-offset-1";
inline constexpr std::array<const char*,12> kPlantKnobs={"econ_goal","wall_goal","reserve","siege_gap","teleport_hp","panic_value",
                                                         "bomb_value","siege_step","siege_dwell","siege_lobs","rich","vine_reserve"};
inline constexpr std::array<const char*,11> kZombieKnobs={"grave_start","grave_max","grave_every","save_horizon","wave_base","wave_growth",
                                                          "wave_cap","wave_hold_max","teleport_hp","tend_every","detonate_value"};
// PvP82 r4 plant offset (battle-plan-20261209 rounds 53-104, frozen gate plan-fixed-20261209 114:66).
inline constexpr double kBuiltinPlant[3][12]={
    {0.2523,-0.0932,0.0022,0.0271,-0.0539,0.0784,0.0758,0.1052,0.1183,-0.0783,0.1233,-0.1829},
    {-0.0388,0.1578,-0.0087,0.0835,-0.0709,-0.1269,0.0544,-0.0838,-0.0962,-0.0428,-0.0751,0.0735},
    {0.0161,-0.1032,0.0983,0.0502,-0.0772,0.1036,-0.0535,0.0799,-0.1323,-0.0806,-0.0575,-0.0238}};

struct Offsets {
    std::array<double,2> phases{150.,420.};
    std::vector<double> plant,zombie;   // 3 x knobs, phase-major; empty = that side unchanged
    std::string source;                 // "pack" or "builtin"
};

inline Offsets builtin(){
    Offsets o;o.source="builtin";
    for(const auto& row:kBuiltinPlant)for(const double x:row)o.plant.push_back(x);
    return o;
}

template<size_t N>
inline bool parse_side(const Json& s,const std::array<const char*,N>& names,std::vector<double>& out){
    if(!s.is_object() || !s.contains("knobs") || !s.contains("theta"))return false;
    const auto& k=s.at("knobs");
    if(!k.is_array() || k.size()!=N)return false;
    for(size_t i=0;i<N;++i)if(!k[i].is_string() || k[i].get<std::string>()!=names[i])return false;
    if(!seat_policy::matrix(s.at("theta"),3,N))return false;
    std::vector<double> v;v.reserve(3*N);
    for(const auto& row:s.at("theta"))for(const auto& x:row){
        const double d=x.get<double>();
        if(std::abs(d)>1.)return false;   // research clips theta to [-1, 1]
        v.push_back(d);
    }
    out=std::move(v);
    return true;
}

inline Offsets from_policy(const Json& policy){
    if(policy.is_object() && policy.contains("enabled_heads") && !seat_policy::head_enabled(policy,"plan")){
        Offsets disabled;disabled.source="disabled";return disabled;
    }
    if(!policy.is_object() || !policy.contains("plan"))return builtin();
    const auto& p=policy.at("plan");
    if(!p.is_object() || !p.contains("format") || p.at("format")!=kFormat)return builtin();
    Offsets o;o.source="pack";
    if(!p.contains("phases") || !seat_policy::numbers(p.at("phases"),2,true))return builtin();
    o.phases={p.at("phases")[0].get<double>(),p.at("phases")[1].get<double>()};
    if(!(o.phases[0]<o.phases[1]))return builtin();
    if(p.contains("plant") && !parse_side(p.at("plant"),kPlantKnobs,o.plant))return builtin();
    if(p.contains("zombie") && !parse_side(p.at("zombie"),kZombieKnobs,o.zombie))return builtin();
    return o;
}

inline const Offsets& installed(){
    static std::mutex mu;
    static uint64_t cached_gen=0;
    static Offsets offsets;
    const uint64_t g=seat_policy::generation();
    if(cached_gen!=g){
        std::lock_guard<std::mutex> lock(mu);
        if(cached_gen!=g){
            offsets=from_policy(seat_policy::installed());
            cached_gen=g;
        }
    }
    return offsets;
}

inline size_t phase(const Offsets& o,double time){return time<o.phases[0]?0:time<o.phases[1]?1:2;}

inline void apply(const Offsets& o,AiPlanR22& p,typed72::Seat side,double time){
    if(side==typed72::Seat::plant){
        if(o.plant.empty())return;
        double* knobs[]={&p.econ_goal,&p.wall_goal,&p.reserve,&p.siege_gap,&p.teleport_hp,&p.panic_value,&p.bomb_value,
                         &p.siege_step,&p.siege_dwell,&p.siege_lobs,&p.rich,&p.vine_reserve};
        const size_t at=phase(o,time)*std::size(knobs);
        for(size_t i=0;i<std::size(knobs);++i)*knobs[i]*=std::exp(o.plant[at+i]);
    }else{
        if(o.zombie.empty())return;
        double* knobs[]={&p.grave_start,&p.grave_max,&p.grave_every,&p.save_horizon,&p.wave_base,&p.wave_growth,&p.wave_cap,
                         &p.wave_hold_max,&p.teleport_hp,&p.tend_every,&p.detonate_value};
        const size_t at=phase(o,time)*std::size(knobs);
        for(size_t i=0;i<std::size(knobs);++i)*knobs[i]*=std::exp(o.zombie[at+i]);
    }
}
}
