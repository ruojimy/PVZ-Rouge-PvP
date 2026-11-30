#pragma once
#include "sim/typed/resources.h"
#include "sim/typed/native_tracking.h"

namespace pvz::typed72 {
inline constexpr double adjudication_seconds=600.;
inline bool deathmatch_adjudication(const TypedBattleState& world){
    return (world.mode==MatchMode::duel||world.mode==MatchMode::duo)&&!world.local_test_mode&&
           !world.solo.active()&&world.heroes.time>=adjudication_seconds;
}
struct HeroRecoveryRules {
    double delay=0.,interval=0.,amount=0.;
    bool deathmatch=false;
};
class HeroRecovery {
public:
    HeroRecovery(TypedBattleState& world,Resources& resources,const TargetSight& map)
        :world_(world),resources_(resources),map_(map){}
    void water_damage(std::span<const Seat>,double elapsed,bool deathmatch);
    void masochist(Seat);
    void sturdy(Seat);
    void regenerate(double elapsed,const HeroRecoveryRules&);
    void advance(std::span<const Seat>,double elapsed,const HeroRecoveryRules&);
private:
    TypedBattleState& world_;
    Resources& resources_;
    const TargetSight& map_;
};
} // namespace pvz::typed72
