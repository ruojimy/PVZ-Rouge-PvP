#include "sim/typed/economy.h"
#include "sim/typed/projectile_rules.h"
#include "core/pymath.h"
#include <cmath>
#include <limits>
#include <tuple>

namespace pvz::typed72 {
namespace {
bool contains(std::span<const Seat> seats,Seat seat){return std::find(seats.begin(),seats.end(),seat)!=seats.end();}
bool truth(const Field<bool>& f){return f.present()&&!f.is_null()&&f.get();}
}
Seat Economy::sun_owner(NativeSun& sun,std::span<const Seat> present)const{
    const auto owner=std::exchange(sun.producer,{});
    if(owner && contains(present,*owner))return *owner;
    PlantRef best;
    std::pair<double,std::string> best_key;
    const auto tile=world_.runtime.tile,width=world_.world_width.get();
    for(const auto& p:*world_.plant_roster){
        if(std::find(producers_.begin(),producers_.end(),p->kind)==producers_.end())continue;
        const double x=(p->cell.x+.5)*tile,y=(p->cell.y+.5)*tile;
        const auto key=std::pair{std::hypot(wrap_delta(sun.motion.x,x,width),sun.motion.y-y),p->source.id.or_missing(std::string{})};
        if(!best || key<best_key){best=p;best_key=key;}
    }
    if(best && best->source.seat && contains(present,*best->source.seat))return *best->source.seat;
    return Seat::plant;
}
std::optional<double> Economy::death_sun_amount(const NativeSun& sun){
    if(sun.size!=0.)return {};
    const auto tile=world_.runtime.tile,width=world_.world_width.get();
    for(auto it=state_.death_points.begin();it!=state_.death_points.end();++it){
        if(std::abs(wrap_delta(it->x,sun.motion.x,width))<=tile && std::abs(it->y-sun.motion.y)<=tile*1.5){
            state_.death_points.erase(it);return 25.;
        }
    }
    return {};
}
void Economy::loose_suns(std::span<const Seat> present,bool multi_plant){
    for(const auto& sun:native_.loose_suns){
        auto amount=std::exchange(sun->bloom_amount,{});
        if(!amount)amount=death_sun_amount(*sun);
        const auto owner=multi_plant?sun_owner(*sun,present):Seat::plant;
        const auto p=sun->motion;
        const auto id=resources_.create(owner,amount.value_or(sun->size==0.?15.:25.),{p.x,p.y},"native_producer");
        resources_.set_motion(id,*sun);
    }
    native_.loose_suns.clear();
}
double Economy::day_payments(int64_t previous,int64_t now,double interval){
    const double count=std::max(0.,py::floordiv(double(now),interval)-py::floordiv(double(previous),interval));
    if(!state_.subsidy||count<=0.)return count;
    // PvP75 补贴: the plain clock; a payment made with no own zombie on the field
    // brings 15 more brains six seconds later.
    const bool occupied=std::any_of(world_.targets->begin(),world_.targets->end(),[&](const CombatTarget& target){
        if(target.is_hero())return false;
        const auto& u=*target.unit;
        return !u.protection.grave && !u.orphan_barrel && !u.source.plant.present() && u.body.hp>0. &&
               u.source.content.or_missing(std::string{})!="抓人草触手" && world_.heroes.owner(source_ref(target.unit))==Seat::zombie;
    });
    if(!occupied)for(double i=0.;i<count;++i)state_.subsidy_due.push_back(now+1500);
    return count;
}
void Economy::sky(double elapsed,const EconomyRules& rules,bool multi_plant){
    const bool blocked=state_.night||state_.rain;
    if(blocked){state_.sky_progress=0.;return;}
    const bool has_plant=std::any_of(world_.plant_roster->begin(),world_.plant_roster->end(),[](const auto& plant){
        return plant->hp.or_missing(0.)>0. && !plant->dead.present();
    });
    // Keep progress in base-interval seconds so planting or losing a plant preserves the fraction earned.
    state_.sky_progress+=has_plant?elapsed:elapsed/(rules.noon?2./3.:.75);
    if(state_.sky_progress+1e-9<state_.sky_interval)return;
    state_.sky_progress=std::max(0.,state_.sky_progress-state_.sky_interval);
    const auto width=world_.world_width.get(),tile=world_.runtime.tile;
    const bool fixed=world_.mode==MatchMode::duel||world_.mode==MatchMode::duo;
    double x=0.;
    if(fixed){
        uint64_t z=state_.sky_seed+(++state_.sky_drop_index)*0x9e3779b97f4a7c15ULL;
        z=(z^(z>>30))*0xbf58476d1ce4e5b9ULL;
        z=(z^(z>>27))*0x94d049bb133111ebULL;
        x=double((z^(z>>31))>>11)*0x1p-53*width;
    }else x=world_.room_rng.uniform(0.,width);
    double floor=world_.world_height.get();
    const auto col=size_t(std::floor(py::mod(x,width)/tile));
    for(size_t row=0;row<map_.solid.size();++row){
        const auto& cells=map_.solid[row];if(cells.empty())throw std::logic_error("empty published sky row");
        if(cells.at(col%cells.size())){floor=row*tile;break;}
    }
    const auto y=fixed&&!state_.sky_floor.empty()?std::max(0.,state_.sky_floor[col%state_.sky_floor.size()]-tile):std::max(0.,std::min(world_.heroes.players[seat_index(Seat::plant)]->position.y-80.,floor-tile));
    const auto id=resources_.create(Seat::plant,rules.sky_amount,{x,y},"sky");
    if(multi_plant)resources_.find(id)->shared.set(true);
}
void Economy::graves(){
    for(const auto& entry:world_.native_objects.entries()){
        const auto* pointer=std::get_if<ZombieRef>(&entry.object);
        if(!pointer)continue;
        auto& u=**pointer;
        if(!u.protection.grave || u.body.hp<=0.)continue;
        const auto& card=world_.protection.policy(Seat::zombie,u.protection.card.get());
        if(!card.producer)continue;
        const auto age=world_.heroes.time-u.born.or_missing(0.);
        const bool mature=age>=card.mature_at.or_missing(std::numeric_limits<double>::infinity());
        if(mature && card.mature_hp.present() && !card.mature_hp.is_null() && card.mature_hp.get()!=0. && !truth(u.mature)){
            u.body.hp*=2.;u.max_hp.set(card.mature_hp.get());u.mature.set(true);
        }
        auto& progress=state_.grave_progress[entry.key];
        const auto period=truth(u.produced)?card.period.get():6.;
        if(progress+1e-9>=period){
            progress=std::max(0.,progress-period);u.produced.set(true);
            const auto amount=mature?card.mature_yield.or_missing(card.yield_amount.get()):card.yield_amount.get();
            const auto& p=u.body.motion.get();
            resources_.create(u.source.seat.value_or(Seat::zombie),amount,{p.x,p.y},entry.key);
        }
    }
}
void Economy::advance(std::span<const Seat> present,double elapsed,const EconomyRules& rules){
    if(world_.solo.izombie()){
        native_.loose_suns.clear();resources_.settle(rules.sun_lifetime);return;
    }
    const auto seats=seats_for(world_.mode);
    const bool multi_plant=std::count_if(seats.begin(),seats.end(),[](Seat s){return team_of(s)==Seat::plant;})>1;
    resources_.merge_suns();loose_suns(present,multi_plant);
    const auto previous=state_.previous_tick,now=world_.heroes.tick;state_.previous_tick=now;
    if(!state_.night){
        const auto interval=std::max(1.,py::round0(rules.day_interval*250.));
        const auto count=day_payments(previous,now,interval);
        for(double i=0.;i<count;++i)for(const auto side:seats){
            if(team_of(side)!=Seat::zombie)continue;
            resources_.create(side,rules.day_amount,world_.heroes.players[seat_index(side)]->position,"day_income");
        }
    }
    if(!state_.subsidy_due.empty()){
        std::vector<int64_t> keep;size_t due=0;
        for(const auto tick:state_.subsidy_due)if(tick<=now)++due;else keep.push_back(tick);
        state_.subsidy_due=std::move(keep);
        for(size_t i=0;i<due;++i)for(const auto side:seats)if(team_of(side)==Seat::zombie)
            resources_.create(side,15.,world_.heroes.players[seat_index(side)]->position,"zsecret_subsidy");
    }
    sky(elapsed,rules,multi_plant);graves();resources_.settle(rules.sun_lifetime);
}
void Economy::plant_production(const ProductionRules& rules){
    for(const auto& p:*world_.plant_roster){
        if(p->sleep.present() || std::find(producers_.begin(),producers_.end(),p->kind)==producers_.end())continue;
        const auto& card=world_.protection.policy(Seat::plant,"plant:"+p->kind);
        const auto hp=p->hp.or_missing(0.);
        if(!p->rest_hp.present() || p->rest_hp.is_null() || hp<p->rest_hp.get())p->rest_since.set(double(world_.heroes.tick));
        p->rest_hp.set(hp);
        const auto quiet=(world_.heroes.tick-p->rest_since.get())/250.;
        const auto ramp=(quiet-rules.rest_seconds)/std::max(1e-9,rules.ramp_seconds);
        const auto rest=1.+rules.rest_bonus*std::min(1.,std::max(0.,ramp));
        const auto aura=p->aura_factor.or_missing(1.);
        if(aura==0.)throw std::domain_error("zero producer aura interval");
        auto due=p->sun_due.or_missing(1500.)-(rules.deathmatch?rules.multiplier:1.)*rest/aura;
        p->sun.set(1000000.);
        if(due<=125. && (!p->burst.present() || p->burst.is_null() || p->burst.get()==0.))p->burst.set(1.);
        if(due<=1e-7){p->burst.set(124.);due+=card.period.get()*250.;}
        else if(p->burst.present() && !p->burst.is_null() && p->burst.get()==124.)p->burst.set(123.);
        p->sun_due.set(due);
    }
}
} // namespace pvz::typed72
