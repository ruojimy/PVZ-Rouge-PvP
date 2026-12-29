#include "cold_zombie_secrets.h"
#include "sim/typed/air_zombies.h"
#include <algorithm>
namespace pvz::typed72 {
namespace {
bool one(std::string_view s,std::initializer_list<std::string_view> list){return std::find(list.begin(),list.end(),s)!=list.end();}
bool water(std::string_view s){return one(s,{"zombie:潜水僵尸","zombie:海豚僵尸","zombie:鸭子普通僵尸","zombie:鸭子路障僵尸","zombie:鸭子铁桶僵尸","zombie:滚桶僵尸","zombie:钩索僵尸","zombie:海盗船长","zombie:小鬼炮"});}
bool yes(const Field<bool>& f){return f.present()&&!f.is_null()&&f.get();}
// PvP76 r2: co-op (and solo PvE) carry the run's zombie secrets on the dormant zombie seat,
// which is not one of the seated seats; it still holds them for every team-wide rule.
std::vector<Seat> secret_seats(MatchMode mode){
    const auto seated=seats_for(mode);std::vector<Seat> out(seated.begin(),seated.end());
    if((mode==MatchMode::pve||mode==MatchMode::coop)&&std::find(out.begin(),out.end(),Seat::zombie)==out.end())out.push_back(Seat::zombie);
    return out;
}
}
bool ColdZombieSecrets::seat_has(Seat seat,std::string_view key)const{
    if(team_of(seat)!=Seat::zombie)return false;const auto& player=world_.heroes.players[seat_index(seat)];if(!player)return false;
    return std::find(player->secrets.begin(),player->secrets.end(),"zsecret:"+std::string(key))!=player->secrets.end();
}
bool ColdZombieSecrets::has(std::string_view key)const{for(Seat seat:secret_seats(world_.mode))if(seat_has(seat,key))return true;return false;}
bool ColdZombieSecrets::enabled()const{for(Seat seat:secret_seats(world_.mode))if(team_of(seat)==Seat::zombie)if(const auto& p=world_.heroes.players[seat_index(seat)])for(const auto& key:p->secrets)if(key.starts_with("zsecret:"))return true;return false;}
bool ColdZombieSecrets::last_stand()const{for(const auto& until:world_.heroes.last_stand)if(until)return true;return false;}
void ColdZombieSecrets::configure_locked(){
    trinity_.fill(false);
    if(world_.solo.izombie())return;  // PvP83 r2: 海陆空 isolated out of solo & co-op I, Zombie
    for(Seat seat:secret_seats(world_.mode))if(seat_has(seat,"海陆空")){
        bool land_found=false,water_found=false,air_found=false;
        const auto& roster=seat==Seat::zombie && !scripted_roster.empty()?scripted_roster:deployment_.players[seat_index(seat)].deck;
        for(const auto& key:roster){if(key.empty())continue;const auto& card=catalog_.at(key);if(card.category=="secret"||card.behavior=="grave")continue;
            water_found=water_found||water(key);air_found=air_found||air_zombie_card(key);land_found=land_found||(!water(key)&&!air_zombie_card(key));
        }trinity_[seat_index(seat)]=land_found&&water_found&&air_found;
    }
}
void ColdZombieSecrets::scale_hp(const ZombieRef& z,double factor){z->body.hp*=factor;z->max_hp.set(z->max_hp.or_missing(z->body.hp)*factor);}
bool ColdZombieSecrets::scale_speed(const ZombieRef& z,std::string tag,double bonus){
    auto& values=z->patch.speed_factors;
    const auto found=std::find_if(values.begin(),values.end(),[&](const auto& pair){return pair.first==tag;});
    const double old=found==values.end()?0.:found->second;
    if(old==bonus)return false;
    double before=1.;for(const auto& pair:values)before+=pair.second;
    if(bonus==0.)values.erase(found);
    else if(found==values.end())values.emplace_back(std::move(tag),bonus);
    else found->second=bonus;
    const double after=before-old+bonus;
    if(before==0.)throw std::domain_error("zero zombie speed bonus denominator");const double factor=after/before;
    z->native.move_speed.set(z->native.move_speed.or_missing(0.)*factor);if(z->base_speed.present())z->base_speed.get()*=factor;return true;
}
void ColdZombieSecrets::on_spawn(const ZombieRef& z,const ColdCard& card,const ColdParent* parent){
    if(!enabled()||card.side!="zombie"||z->protection.grave)return;const auto& key=card.base_id;const Seat seat=z->source.seat.value_or(Seat::zombie);
    if(key=="zombie:萝卜伞僵尸"&&seat_has(seat,"萝卜伞")){scale_hp(z,2.);z->patch.umbrella_secret.set(true);scale_speed(z,"萝卜伞",.5);}  // PvP82: +50% speed
    if(has("散弹攻击")&&key=="zombie:机枪僵尸"){z->body.defense.set(16.);scale_hp(z,2.);scale_speed(z,"散弹攻击",.5);}  // PvP82: +50% speed
    if(has("大运！小子")&&one(key,{"zombie:雪橇车僵尸","zombie:滚桶僵尸","zombie:投篮车僵尸","zombie:小鬼炮"}))scale_speed(z,"大运",1.);  // PvP76 r2: carts
    if(has("体育生")&&one(key,{"zombie:撑杆跳僵尸","zombie:橄榄球僵尸","zombie:黑撑杆僵尸","zombie:黑橄榄僵尸"})){
        scale_hp(z,1.5);scale_speed(z,"体育生",.25);if(key=="zombie:黑橄榄僵尸")z->expansion.charge_cd.set(750.);
    }
    if(has("斩首行动")&&key=="zombie:雪人僵尸"){scale_hp(z,2.);z->source.no_hero_attack.erase();z->content.headhunt.set(true);scale_speed(z,"斩首行动",.5);}
    z->protection.hurt_tick.set(double(world_.heroes.tick));
    if(has("蹦蹦")&&one(key,{"zombie:蹦蹦僵尸","zombie:黑蹦蹦僵尸"}))z->body.defense.set(10.);
    if(has("僵王出品")){
        if(z->body.armor_hp>0.){z->body.armor_hp*=UnitProtection::equipment_factor;z->armor_max.set(z->body.armor_hp);}
        if(z->body.hand_hp>0.&&UnitProtection::class_two_armor(z->body.hand)){
            z->body.hand_hp*=UnitProtection::equipment_factor;z->hand_max.set(z->body.hand_hp);
        }
    }
    if(one(z->body.hand,{"报纸","钢门","梯子","铁栅门","传送带"})){z->registration.secret_hand.set(z->body.hand);z->hand_max.set(z->body.hand_hp);}
    if(has("立棍！小子")&&one(key,{"zombie:撑杆跳僵尸","zombie:黑撑杆僵尸"}))z->registration.secret_pole.set(z->body.hand=="撑杆");
    if(trinity_[seat_index(seat)]&&(water(key)||air_zombie_card(key))){scale_hp(z,1.5);scale_speed(z,"海陆空",.25);}
    if(has("三五成群")&&one(key,{"zombie:普通僵尸","zombie:鸭子普通僵尸","zombie:黑普通僵尸"})){
        const bool native=!(parent&&parent->card&&one(*parent->card,{"zombie:旗帜僵尸","zombie:黑旗帜僵尸"}));
        z->registration.secret_crowd.set(native);
        if(native)scale_speed(z,"三五成群",.5);
    }
}
void ColdZombieSecrets::on_deployed(const std::string& entity,const std::optional<std::string>& grave){
    if(!has("头兵")||!grave||grave->empty())return;const auto g=world_.native_objects.get(*grave),u=world_.native_objects.get(entity);if(!g||!u)return;
    const auto* gz=std::get_if<ZombieRef>(&*g);const auto* uz=std::get_if<ZombieRef>(&*u);if(!gz||!uz)throw std::logic_error("zombie deployment did not resolve a zombie record");
    if(yes((*gz)->registration.first_soldier_used))return;(*gz)->registration.first_soldier_used.set(true);scale_hp(*uz,1.5);services_.first_soldier_event({*grave,entity});
}
std::optional<std::string> ColdZombieSecrets::flag_summon(const std::string& card)const{
    if(card=="zombie:旗帜僵尸"&&has("一大波僵尸"))return "zombie:路障僵尸";return {};
}
std::vector<ZombieRef> ColdZombieSecrets::own_scarecrows()const{
    auto result=scarecrows_.living();std::erase_if(result,[&](const auto& z){return world_.heroes.owner(source_ref(z))!=Seat::zombie||z->body.hp<=0.;});return result;
}
double ColdZombieSecrets::crow_surcharge(Seat seat)const{return seat_has(seat,"鸦群")?50.*own_scarecrows().size():0.;}
std::vector<std::string> ColdZombieSecrets::crow_flock(const std::string& crow,Seat seat){
    auto sources=own_scarecrows();std::stable_sort(sources.begin(),sources.end(),[](const auto& a,const auto& b){return a->source.id.or_missing("")<b->source.id.or_missing("");});
    std::vector<std::string> made;
    for(const auto& z:sources){const auto& p=z->body.motion.get();struct Exemption{int& value;Exemption(int& v):value(v){++value;}~Exemption(){--value;}} scope(world_.spawn_ban_exempt);
        ColdParent parent;parent.id=crow;if(auto child=services_.spawn_flock({p.x,p.y-world_.runtime.tile},z->body.facing,parent))made.push_back(*child);
    }services_.crow_flock_event({seat,crow,made});return made;
}
} // namespace pvz::typed72
