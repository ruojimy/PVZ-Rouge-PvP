#pragma once
#include "sim/typed/hero_physics.h"
#include <span>

namespace pvz::typed72 {
constexpr bool separate_zombie_commands(MatchMode mode){
    return mode==MatchMode::duo||mode==MatchMode::coop_izombie;
}
constexpr bool double_rally(MatchMode mode){return mode==MatchMode::duel||mode==MatchMode::izombie;}
struct RallyPoints {
    std::optional<Point> shared;
    std::array<std::optional<Point>,4> by_seat;
    const std::optional<Point>& for_owner(MatchMode mode,std::optional<Seat> seat)const{
        if(double_rally(mode)&&seat==Seat::zombie2)return by_seat[seat_index(Seat::zombie2)];
        return separate_zombie_commands(mode)?by_seat.at(seat_index(seat.value_or(Seat::zombie))):shared;
    }
    static bool team_has_secret(const TypedBattleState& world,std::string_view secret){
        for(const Seat s:{Seat::zombie,Seat::zombie2}){
            const auto& player=world.heroes.players[seat_index(s)];
            if(player&&std::find(player->secrets.begin(),player->secrets.end(),secret)!=player->secrets.end())return true;
        }
        return false;
    }
    static bool can_group_body(const TypedBattleState& world,const CombatZombie& z){
        if(z.body.hp<=0.||z.body.ash.present()||z.terraria||z.orphan_barrel||z.protection.grave||z.protection.hero||
           z.source.charmed.present()||z.source.content.or_missing("")=="抓人草触手")return false;
        if(z.content.headhunt.or_missing(false)||z.body.kind=="飞贼僵尸")return false;
        const auto card=z.protection.card.or_missing("");
        if(card=="zombie:稻草人"||card=="zombie:克苏鲁之仆")return false;
        if(card=="zombie:投篮车僵尸"&&team_has_secret(world,"zsecret:坤坤"))return false;
        return true;
    }
    static bool can_group(const TypedBattleState& world,const ZombieRef& ref){
        if(!ref)return false;
        return world.heroes.owner(source_ref(ref))==Seat::zombie&&can_group_body(world,*ref);
    }
    bool any(MatchMode mode,std::optional<Seat> seat)const{
        return for_owner(mode,seat).has_value()||(double_rally(mode)&&for_owner(mode,Seat::zombie2).has_value());
    }
    std::optional<Seat> bank(MatchMode mode,const CombatZombie& z)const{
        if(!double_rally(mode))return z.source.seat;
        return z.orders==CombatZombie::Orders::blue?Seat::zombie2:Seat::zombie;
    }
    std::optional<Point> for_unit(MatchMode mode,const CombatZombie& z)const{
        if(double_rally(mode)&&z.orders==CombatZombie::Orders::command)return {};
        return for_owner(mode,bank(mode,z));
    }
};
// Seat order comes from the match. Physics and ability passes are separated
// by world, plant and zombie updates in the native battle driver.
class HeroPhase {
public:
    HeroPhase(TypedBattleState& world,HeroPhysics& physics,NativeTracking& tracking,const TargetSight& map,const RallyPoints& rally)
        :world_(world),physics_(physics),tracking_(tracking),map_(map),rally_(rally){}
    void initialize(Seat,Point,double rule_hp,const std::vector<std::string>& deck,std::vector<std::string> native_secret_names);
    void advance(std::span<const Seat>);
    void effects(std::span<const Seat>,double now,double tail_activation_seconds);
private:
    TypedBattleState& world_;
    HeroPhysics& physics_;
    NativeTracking& tracking_;
    const TargetSight& map_;
    const RallyPoints& rally_;
    void rally_rise(HeroState&);
    bool float_body(HeroState&)const;
    void tag_births(Seat,HeroState&,size_t);
};
} // namespace pvz::typed72
