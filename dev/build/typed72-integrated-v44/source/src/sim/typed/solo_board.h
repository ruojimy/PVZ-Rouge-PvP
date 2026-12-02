#pragma once
#include "sim/typed/targets.h"
#include <algorithm>
namespace pvz::typed72 {
inline std::vector<Cell> solo_open_cells(const TypedBattleState& world){
    const auto& map=world.terrain;
    std::vector<Cell> cells;
    for(int row=1;row+1<map.rows();++row)for(int col=0;col<map.cols();++col){
        const auto& tile=map.native_at(row,col);
        if(tile.plant.or_missing(false)||tile.block.or_missing("")!="空"||map.native_at(row-1,col).block.or_missing("")!="空")continue;
        const auto& floor=map.native_at(row+1,col).block;
        if(!floor.present()||floor.is_null()||floor.get().find("铁轨")!=std::string::npos||floor.get().find("铁路")!=std::string::npos)continue;
        if(!map.empty(row,col)||map.water(row,col))continue;
        if(!map.empty(row+1,col)||map.water(row+1,col))cells.push_back({row,col});
    }
    return cells;
}
template<class Match> void advance_solo_board(Match& match){
    auto& world=match.battle;auto& solo=world.solo;auto& rng=world.runtime.rng;
    if(solo.board_ready&&!solo.refill)return;
    if(solo.refill_wait>0){--solo.refill_wait;return;}
    const bool opening=!solo.board_ready;
    if(opening||solo.refill_step==0){
        solo.refill_cells=solo_open_cells(world);
        solo.stars_left=3;solo.cattails_left=1;solo.magnets_left=2;solo.pumpkins=0;
        if(!opening)solo.refill=std::min(solo.multiplayer?47:24,int(solo.refill_cells.size()));
    }
    auto& cells=solo.refill_cells;
    if(opening)solo.facing=rng.randrange(2)?1:-1;
    auto draw=[&](auto accepts)->std::optional<Cell>{
        std::vector<size_t> choices;
        for(size_t i=0;i<cells.size();++i)if(accepts(cells[i]))choices.push_back(i);
        if(choices.empty())return {};
        const size_t offset=choices[size_t(rng.randrange(choices.size()))];
        const Cell result=cells[offset];cells.erase(cells.begin()+offset);return result;
    };
    const auto middle=world.terrain.cols()/2-1;
    const auto own=[&](Cell c){return solo.facing==1?c.x<middle:c.x>middle;};
    const auto support=[](const std::string& k){return k=="plant:睡莲"||k=="plant:阳光藤蔓"||k=="plant:忧郁藤蔓"||k=="plant:抓人草";};
    std::vector<std::string> floats{"plant:睡莲"};
    for(const auto& k:solo.defenders)if(k!="plant:睡莲"&&support(k))floats.push_back(k);
    if(opening){
        const bool buster=std::find(solo.defenders.begin(),solo.defenders.end(),"plant:墓碑吞噬者")!=solo.defenders.end();
        for(int i=0;i<(buster?2:3);++i){
            auto pos=draw([&](Cell c){return own(c)&&!world.terrain.water(c.y+1,c.x);});if(!pos)pos=draw([&](Cell c){return !world.terrain.water(c.y+1,c.x);});
            if(!pos)pos=draw([](Cell){return true;});
            if(!pos)break;
            auto& t=world.terrain.native_at(pos->y,pos->x);t.block.set("坟墓");t.grave_art.set(rng.randint(1,5));solo.graves.push_back(*pos);
        }
        if(!solo.graves.empty()){
            const auto g=solo.graves.front();auto& p=*world.heroes.hero(Seat::zombie).frame.position.get();
            p.x=(g.x+.5)*world.runtime.tile;p.y=(g.y+1.)*world.runtime.tile;
            if(solo.multiplayer){
                const auto mate=solo.graves.back();auto& other=*world.heroes.hero(Seat::zombie2).frame.position.get();
                other.x=(mate.x+.5)*world.runtime.tile;other.y=(mate.y+1.)*world.runtime.tile;
            }
        }
        match.sync_terrain();solo.board_ready=true;
    }
    std::erase_if(cells,[&](Cell c){
        if(c.y<4)return true;
        const auto& floor=world.terrain.native_at(c.y+1,c.x).block;
        return c.y==4 && !world.terrain.water(c.y+1,c.x) && floor.or_missing("")!="草" && floor.or_missing("")!="土";
    });
    const int objectives=solo.boss()?1:3;
    const int density=solo.multiplayer?2:1;
    const int opening_slots=objectives+density*(16+3*solo.stage-objectives);
    const int count=opening?std::min(int(cells.size()),opening_slots):std::min(1,int(cells.size()));
    for(int i=0;i<count;++i){
        const int step=opening?i:solo.refill_step;
        const int targets=opening&&!solo.boss()?3:1;
        const bool objective=step<targets;
        auto pos=draw([&](Cell c){return !objective||step>=2||(solo.facing==1?c.x>middle:c.x<middle);});
        if(!pos&&objective)pos=draw([](Cell){return true;});
        if(!pos)break;
        auto c=*pos;const double tile=world.runtime.tile;
        int facing=-solo.facing;if((c.x+1)%4==0||(facing==1&&c.x>world.terrain.cols()-9)||(facing==-1&&c.x<8))facing=-facing;
        const auto call=[&](const std::string& key,Cell where){return match.cold_admission.spawn(key,Seat::plant,{(where.x+.5)*tile,(where.y+1.)*tile},facing);};
        const auto& floor=world.terrain.native_at(c.y+1,c.x).block.get();
        const bool water=world.terrain.water(c.y+1,c.x);
        std::string key;
        const bool basin=std::find(solo.defenders.begin(),solo.defenders.end(),"plant:水盆")!=solo.defenders.end();
        if(objective){
            if(water)++c.y;
            auto p=match.factory.plant(c,solo.boss()?"黄金脑子":"脑子",facing);
            if(p)solo.objectives.push_back(p);
        }else{
            if(step<targets+density*(opening?8:2))key="plant:向日葵";
            else if(opening&&step<targets+density*11)key="plant:金盏花";
            else{
                std::vector<std::string> choices;
                for(const auto& k:solo.defenders){
                    if(k=="plant:水盆"||k=="plant:睡莲"||k=="plant:向日葵"||k=="plant:金盏花"||k=="plant:墓碑吞噬者")continue;
                    if((k=="plant:地刺"||k=="plant:地刺王")&&floor!="草"&&floor!="土")continue;
                    if(!water&&!basin&&(k=="plant:海蘑菇"||k=="plant:香蒲"||k=="plant:缠绕海草"))continue;
                    if((k=="plant:杨桃"&&solo.stars_left==0)||(k=="plant:香蒲"&&solo.cattails_left==0))continue;
                    if(water&&(k=="plant:磁力菇"||k=="plant:吸金磁")&&!solo.magnets_left)continue;
                    if(k=="plant:南瓜头"&&2*solo.pumpkins>=int(world.plant_roster->size()))continue;
                    choices.push_back(k);
                }
                if(choices.empty())continue;
                key=choices[size_t(rng.randrange(choices.size()))];
            }
            if(key=="plant:杨桃")--solo.stars_left;
            if(key=="plant:香蒲")--solo.cattails_left;
            if(water&&(key=="plant:磁力菇"||key=="plant:吸金磁"))--solo.magnets_left;
            if(key=="plant:南瓜头"){
                std::vector<Cell> overlays;
                for(const auto& p:*world.plant_roster){
                    const auto it=find_plant(*world.plant_roster,p->cell);
                    if(p->cell.y>=4&&it&&world.plant_roster->at(*it)->kind!="南瓜头")overlays.push_back(p->cell);
                }
                if(!overlays.empty()){
                    cells.push_back(c);c=overlays[size_t(rng.randrange(overlays.size()))];call(key,c);++solo.pumpkins;
                }
            }else{
                if(water){
                    if(key=="plant:海蘑菇"||key=="plant:缠绕海草"||key=="plant:香蒲"||key=="plant:冰冻生菜")++c.y;
                    else if(!support(key)){
                        const auto& base=floats.size()==1?floats.front():floats[size_t(rng.randrange(floats.size()))];
                        call(base,base=="plant:睡莲"?Cell{c.y+1,c.x}:c);
                    }
                }else if(basin&&(key=="plant:海蘑菇"||key=="plant:香蒲"||key=="plant:缠绕海草")){
                    call("plant:水盆",c);
                }else if(floor!="草"&&floor!="土"){
                    call("plant:花盆",c);--c.y;
                }
                call(key,c);
            }
        }
        if(!opening){++solo.refill_step;--solo.refill;solo.refill_wait=99;}
    }
    if(!opening&&!count)solo.refill=0;
}
template<class Match> void settle_solo_board(Match& match){
    auto& world=match.battle;auto& solo=world.solo;const auto tile=world.runtime.tile;
    const auto center=[&](const PlantRef& p){return Point{(p->cell.x+.5)*tile,(p->cell.y+.5)*tile};};
    for(const auto seat:seats_for(world.mode)){
        auto& brains=seat==Seat::zombie2?solo.teammate_bite_brains:solo.bite_brains;
        if(brains)match.resources.create(seat,std::exchange(brains,0),world.heroes.players.at(seat_index(seat))->position,"plant_bite");
    }
    for(const auto& [plant,seat]:solo.marigold_hits){
        const bool first=!plant->marigold_paid;
        const auto id=match.resources.drop_coin(first?50.:10.,center(plant),first?"gold":"silver");
        plant->marigold_paid=true;
        if(solo.multiplayer)match.resources.collect(id,seat);
    }
    solo.marigold_hits.clear();
    std::erase_if(solo.objectives,[&](const auto& p){
        if(p->hp.or_missing(0.)>0.&&!p->dead.present()&&std::find(world.plant_roster->begin(),world.plant_roster->end(),p)!=world.plant_roster->end())return false;
        const auto coin=match.resources.drop_coin(solo.boss()?50.:10.,center(p),solo.boss()?"gold":"silver");
        auto bite=std::find_if(solo.bitten_objectives.begin(),solo.bitten_objectives.end(),[&](const auto& entry){return entry.first==p;});
        if(bite!=solo.bitten_objectives.end()){
            match.resources.collect(coin,bite->second);
            solo.bitten_objectives.erase(bite);
        }
        if(++solo.brains<3&&solo.boss()){solo.refill=24;solo.refill_step=0;solo.refill_wait=0;}
        return true;
    });
    if(solo.brains>=3){
        std::vector<std::string> coins;for(const auto& r:match.resources.records())if(r.coin.present())coins.push_back(r.id);
        for(const auto& id:coins)match.resources.collect(id,Seat::zombie);
        return;
    }
    const bool has_army=std::any_of(world.targets->begin(),world.targets->end(),[](const auto& t){return t.unit&&t.unit->body.hp>0.&&!t.unit->protection.grave&&!t.unit->source.plant.present();});
    solo.bankrupt=!has_army;
    for(const auto seat:seats_for(world.mode)){
        const auto& deck=match.deployment.players[seat_index(seat)].deck;
        const auto& account=match.resources.accounts[seat_index(seat)];
        if(std::any_of(deck.begin(),deck.end(),[&](const auto& key){
            const auto* entry=match.catalog.find(key);
            return entry&&entry->side=="zombie"&&entry->category!="secret"&&match.placement_view.player_card(seat,key).cost<=account.balance;
        }))solo.bankrupt=false;
    }
}
}
