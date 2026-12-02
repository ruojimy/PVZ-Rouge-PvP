#include "sim/typed/content_lantern.h"
#include "sim/typed/projectile_rules.h"
namespace pvz::typed72 {
void ContentLantern::pulses() {
    if(!phototherapy_)return;const auto plants=world_.plant_roster;
    for(size_t i=0;i<plants->size();++i) {
        const auto plant=plants->at(i);if(plant->kind!="路灯花"||plant->hp.or_missing(0.)<=0.||plant->dead.present())continue;
        const auto timer=plant->lamp,previous=plant->content_state.lantern_timer;
        if(timer.present())plant->content_state.lantern_timer=timer;else plant->content_state.lantern_timer.set_null();
        if(timer.present()&&!timer.is_null()&&previous.present()&&!previous.is_null()&&timer.get()>previous.get())wake(plant);
        if(plant->sleep.present())continue;
        auto& next=plant->content_state.lantern_next_damage;
        if(!next.present()||next.is_null())next.set(double(world_.heroes.tick)+250.);
        if(world_.heroes.tick>=next.get()){
            next.set(double(world_.heroes.tick)+250.);
            burn(plant);
        }
    }
}
void ContentLantern::wake(const PlantRef& plant) {
    const auto cell=plant->cell;const double tile=world_.runtime.tile;const Point center{(cell.x+.5)*tile,(cell.y+.5)*tile};
    const auto owner=world_.heroes.owner(source_ref(plant));std::vector<Field<std::string>> woken;
    const auto roster=world_.plant_roster;for(size_t i=0;i<roster->size();++i) {
        const auto target=roster->at(i);
        if(world_.solo.izombie()&&target->kind=="黄金蓓蕾")continue;
        if(target->hp.or_missing(0.)<=0.||target->dead.present()||!target->sleep.present()||world_.heroes.owner(source_ref(target))!=owner)continue;
        if(std::abs(wrap_delta(double(cell.x),double(target->cell.x),double(world_.terrain.cols())))>3.||std::abs(target->cell.y-cell.y)>3.)continue;
        target->sleep.erase();woken.push_back(target->source.id);PlantRef root=target;
        if(ContentPlants70::is_head(target)) {
            root.reset();const auto& parent=target->content70.parent;
            if(parent.present()&&!parent.is_null())if(const auto value=world_.native_objects.get(parent.get()))if(const auto* p=std::get_if<PlantRef>(&*value))root=*p;
        }
        if(root&&root->source.content.present()&&!root->source.content.is_null()&&root->source.content.get()=="抓人草") {
            root->sleep.erase();root->content70.was_asleep.set(true);for(const auto& head:plants70_.heads(root))head->sleep.erase();
        }
    }
    if(!woken.empty())events_.lantern_wake(plant->source.id,woken);
}
void ContentLantern::burn(const PlantRef& plant) {
    const double tile=world_.runtime.tile,half=3.5*tile;
    const Point center{(plant->cell.x+.5)*tile,(plant->cell.y+.5)*tile};
    size_t hit=0;
    for(const auto& target:queries_.enemies_in_box(source_ref(plant),{center.x-half,center.y-half,center.x+half,center.y+half})){
        ++queries_.range_exact_tests;
        const auto p=targets_.point(target);
        if(std::abs(wrap_delta(center.x,p.x,world_.world_width.get()))>half || std::abs(p.y-center.y)>half)continue;
        const auto* unit=std::get_if<CombatTarget>(&target);
        bool reinforced=false;
        if(unit && !unit->is_hero()){
            const auto seat=unit->unit->source.seat ? unit->unit->source.seat : world_.heroes.owner(source_ref(unit->unit));
            if(seat){
                const auto& books=world_.heroes.players.at(seat_index(*seat)).value().secrets;
                reinforced=std::find(books.begin(),books.end(),"zsecret:僵王出品")!=books.end()
                    && unit->unit->body.hand_hp>0. && UnitProtection::class_two_armor(unit->unit->damage_target().hand);
            }
        }
        targets_.damage(source_ref(plant),target,2.,plant->facing,reinforced);++hit;
    }
    if(hit)events_.lantern_burn(plant->source.id,hit);
}
} // namespace pvz::typed72
