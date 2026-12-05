#include "sim/typed/plant_lookup.h"
#include <algorithm>

namespace pvz::typed72 {
namespace {
bool equals(const Field<std::string>& value,std::string_view name) {
    return value.present() && !value.is_null() && value.get()==name;
}
}
bool pvp_shell(const CombatPlant& plant) {
    const auto& tag=plant.source.content;
    return plant.kind=="南瓜头" || equals(tag,"阳光藤蔓") || equals(tag,"忧郁藤蔓") ||
           equals(tag,"抓人草") || (plant.kind=="模仿者" && equals(plant.copy_card,"plant:抓人草"));
}
std::vector<Cell> live_shell_cells(const TypedBattleState& world) {
    std::vector<Cell> cells;
    if(!world.dense_planting)return cells;
    for(const auto& plant:*world.plant_roster)
        if(pvp_shell(*plant) && plant->hp.or_missing(0.)>0. && !plant->dead.present() && !plant->shovel_dead.present())cells.push_back(plant->cell);
    const auto less=[](Cell a,Cell b) {return a.y!=b.y?a.y<b.y:a.x<b.x;};
    std::sort(cells.begin(),cells.end(),less);cells.erase(std::unique(cells.begin(),cells.end()),cells.end());
    return cells;
}
bool shell_covered(const std::vector<Cell>& shells,const CombatPlant& plant) {
    if(shells.empty() || pvp_shell(plant))return false;
    const auto less=[](Cell a,Cell b) {return a.y!=b.y?a.y<b.y:a.x<b.x;};
    return std::binary_search(shells.begin(),shells.end(),plant.cell,less);
}
bool untargetable_plant(const CombatPlant& plant) {
    // 幽灵辣椒 and (PvP75) 三叶草 are never selected or shot by the zombie side.
    return equals(plant.source.content,"幽灵辣椒") || (plant.kind=="三叶草"&&!plant.biteable_blover) ||
           (plant.kind=="模仿者" && (equals(plant.copy_card,"plant:幽灵辣椒") || equals(plant.copy_card,"plant:三叶草")));
}
bool september_targetable(const CombatPlant& plant) {
    return plant.hp.or_missing(0.)>0. && !plant.dead.present() && !untargetable_plant(plant);
}
std::optional<size_t> lookup_pvp_plant(const TypedBattleState& world,Cell cell,bool skip_shell) {
    const auto& active=world.heroes.active;
    const bool hide=active && active->owner==Seat::zombie &&
        (active->phase==CombatPhase::zombies || active->phase==CombatPhase::entities);
    if(world.dense_planting && hide){
        // PvP82 密植: a pumpkin, either vine or a 抓人草 root takes the hit first,
        // whatever the planting order; otherwise the newest packet is exposed.
        std::optional<size_t> newest;
        for(size_t i=world.plant_roster->size();i-->0;){
            const auto& p=*world.plant_roster->at(i);
            if(p.cell!=cell || !september_targetable(p))continue;
            if(pvp_shell(p)){if(!skip_shell)return i;}
            else if(!newest)newest=i;
        }
        return newest;
    }
    std::optional<size_t> shell,found;
    for(size_t i=0;i<world.plant_roster->size();++i) {
        const auto& p=*world.plant_roster->at(i);
        if(p.cell!=cell)continue;
        const bool is_shell=pvp_shell(p);
        if(hide && !september_targetable(p) && !is_shell)continue;
        if(is_shell) {
            if(skip_shell)continue;
            if((!world.dense_planting && !shell) || (world.dense_planting && hide))shell=i;
        }
        found=i;
    }
    return shell?shell:found;
}
std::optional<size_t> lookup_thief_plant(const TypedBattleState& world,Cell cell) {
    bool sailor=false;
    for(const auto owner:{Seat::plant,Seat::plant2}){
        const auto& player=world.heroes.players[seat_index(owner)];
        if(player && std::find(player->secrets.begin(),player->secrets.end(),"secret:水兵")!=player->secrets.end())sailor=true;
    }
    std::optional<size_t> choice;
    for(size_t i=0;i<world.plant_roster->size();++i){
        const auto& p=*world.plant_roster->at(i);
        if(p.cell!=cell || !september_targetable(p) || p.kind=="三叶草" || equals(p.source.content,"抓人草触手"))continue;
        if(sailor && (p.kind=="海蘑菇" || equals(p.copy_card,"plant:海蘑菇")))continue;
        if(!world.dense_planting && pvp_shell(p))return i;
        choice=i;
    }
    return choice;
}
bool clear_pvp_plant(TypedBattleState& world,Cell cell){
    const auto i=lookup_pvp_plant(world,cell,false);
    if(!i)return false;
    world.plant_roster->at(*i)->dead.set(DeathMarker(0.));return true;
}
PeaShellScope::PeaShellScope(TypedBattleState& world)
    : world_(world),previous_(world.pea_shell_cells),installed_(world.dense_planting) {
    if(!installed_)return;
    for(const auto& plant:*world.plant_roster) {
        if(pvp_shell(*plant) && plant->hp.or_missing(0.)>0. && !plant->dead.present())
            cells_.push_back(plant->cell);
    }
    // A row-major, sorted unique set admits negative and off-grid columns.
    const auto less=[](Cell a,Cell b) {return a.y!=b.y?a.y<b.y:a.x<b.x;};
    std::sort(cells_.begin(),cells_.end(),less);
    cells_.erase(std::unique(cells_.begin(),cells_.end()),cells_.end());
    world_.pea_shell_cells=&cells_;
}
PeaShellScope::~PeaShellScope() {
    if(installed_)world_.pea_shell_cells=previous_;
}
std::optional<Point> patch_plant_point(const TypedBattleState& world,const CombatPlant& plant) {
    if(const auto* cells=world.pea_shell_cells; cells && !pvp_shell(plant)) {
        const auto less=[](Cell a,Cell b) {return a.y!=b.y?a.y<b.y:a.x<b.x;};
        if(std::binary_search(cells->begin(),cells->end(),plant.cell,less))return {};
    }
    const auto tile=world.runtime.tile;
    return Point{plant.cell.x*tile+tile*.50,plant.cell.y*tile+tile*.45};
}
} // namespace pvz::typed72
