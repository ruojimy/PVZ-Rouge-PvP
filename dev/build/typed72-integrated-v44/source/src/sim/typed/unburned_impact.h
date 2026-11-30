#pragma once
#include "sim/typed/state.h"

namespace pvz::typed72 {
// Keep the blast's damage and protection rules. Only a fresh lethal ash result
// needs converting to the standard death animation.
template<class Hit>
void unburned_impact(CombatRuntime& runtime,Zombie& body,Hit hit){
    const bool alive=body.hp>0.&&!body.ash.present();
    hit();
    if(!alive||!body.ash.present())return;
    body.ash.erase();
    const double fatal=body.hp+std::max(0.,body.armor_hp)+std::max(0.,body.defense.or_missing(0.))*.5;
    damage_zombie(runtime,body,1.,fatal);
}
}
