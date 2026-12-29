// Numeric PvP damage policy. Called before the native death/armor branches.
#pragma once
#include "sim/typed/hero.h"
#include <bitset>
#include <functional>

namespace pvz::typed72 {

enum class DamageSecret : size_t { focus, rage, armstrong, basketball_lock, seal, relic, secondhand, king_shield, count };
struct DamageSecrets {
    std::array<std::bitset<size_t(DamageSecret::count)>,4> seats;
    std::bitset<size_t(DamageSecret::count)> team;
    bool enabled = false;
    // Same lock-time derivation as ZombieSecrets.by_seat; subsequent hero
    // aliasing cannot change which player's secret is held.
    void configure(const std::array<std::optional<HeroPlayer>,4>&);
    bool has(DamageSecret s) const { return team.test(size_t(s)); }
    bool seat_has(Seat seat,DamageSecret s) const { return seats.at(seat_index(seat)).test(size_t(s)); }
};

struct UnitProtectionState {
    Field<std::string> card;
    bool hero = false, grave = false;
    Field<double> anchor_until, hurt_tick, crowd_factor, relic_until, basketball;
    Field<double> reaper_hurt;
    bool lock_done = false;
    Field<bool> locked;
    // PvP82 解除封印: inside a holder's view window this tick (recomputed by ZombieSecretRuntime).
    bool seal_view = false;
};

// Borrowed views point at a unit's authoritative fields. They do not clone a
// zombie, plant or hero into a damage-specific world.
struct DamageTarget {
    double& hp;
    const std::string& hand;
    AttackSource& identity;
    UnitProtectionState& state;
};
struct ProducerPolicy {
    bool producer=false;
    Field<double> period,yield_amount,mature_at,mature_hp,mature_yield;
};

struct CombatZombie;
class UnitProtection {
public:
    explicit UnitProtection(HeroCombat& heroes) : events(heroes.events),heroes_(heroes) {}
    DamageSecrets secrets;
    static constexpr double equipment_factor=1.30;
    std::function<double(const CombatZombie&)> defense_bonus;
    double bonus(const CombatZombie& z)const{return defense_bonus?defense_bonus(z):0.;}
    std::unordered_map<std::string,ProducerPolicy> cards;
    // NativeBattle._card(side,key): the card resolved with that side's secrets, the bans and the
    // CURRENT map night (co-op daylight flips it; night 向日葵/脑光墓碑 produce every 20 s).
    // When unset (fixtures), the raw catalog policy in `cards` is used.
    std::function<const ProducerPolicy&(Seat,const std::string&)> resolve;
    const ProducerPolicy& policy(Seat side,const std::string& key)const{return resolve?resolve(side,key):cards.at(key);}
    std::array<std::optional<std::string>,4> selected_grave;  // pre-PvP82 解除封印 (no longer protects)
    // PvP82 解除封印: each holder's camera window, centred on (x,y) or following its Dave.
    struct SealView {bool follow=true;double x=0.,y=0.,w=0.,h=0.;};
    std::array<SealView,4> seal_view{};
    static constexpr double seal_factor=.85;
    int64_t until = 0;
    double producer_factor = 1.;
    bool deathmatch = false;
    std::vector<BattleEvent>& events;

    double amount(DamageTarget, double);
    double multiplier(const DamageTarget&) const;
    double damage_factor(const DamageTarget&) const;
    static bool class_two_armor(const std::string& hand);
    bool shield_first(const DamageTarget&, double hand_hp) const;
    bool selected(const DamageTarget&) const;
    bool focused(const DamageTarget&) const;
    bool berserk() const;
private:
    HeroCombat& heroes_;
    std::optional<Seat> owner(const AttackSource&) const;
    bool own(const DamageTarget&) const;
    double adjust(DamageTarget,double);
    double relic(DamageTarget,double);
};
} // namespace pvz::typed72
