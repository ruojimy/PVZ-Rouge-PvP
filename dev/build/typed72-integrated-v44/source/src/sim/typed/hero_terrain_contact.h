#pragma once
#include "sim/typed/terrain.h"
#include <cmath>
namespace pvz::typed72 {
inline bool standing_on_non_grass(const WorldTerrain& terrain,const Motion& feet,double tile){
    // Sample the same foot and footprint as environmental contact. Grass at either foot is safe.
    const auto row=int64_t(std::floor((feet.y+.1)/tile));
    bool solid=false;
    for(double dx:{-tile*.2,0.,tile*.2}){
        const auto col=int64_t(std::floor((feet.x+dx)/tile));
        if(terrain.outside(row,col))continue;
        const auto& block=terrain.native_at(row,col).block;
        if(!block.present()||block.is_null())continue;
        const auto& name=block.get();
        if(name=="草")return false;
        if(!terrain.is_empty(name)&&name!="空"&&!name.empty()&&name!="水"&&name!="黑水")solid=true;
    }
    return solid;
}
inline bool hero_terrain_contact(const WorldTerrain& terrain,const Motion& feet,double tile,bool include_water) {
    for(double dx : {-tile*.2, 0., tile*.2}) {
        const auto col=int64_t(std::floor((feet.x+dx)/tile));
        for(double dy : {.1, -tile*.5, -tile*1.2}) {
            const auto row=int64_t(std::floor((feet.y+dy)/tile));
            if(terrain.outside(row,col))continue;
            const auto& cell=terrain.native_at(row,col);
            const auto& block=cell.block.get();
            if(block=="梯子块" || block=="上端梯子块" || block=="下端梯子块" || block=="孤独梯子块" || cell.belt.or_missing(false) || (include_water && (block=="水" || block=="黑水")))return true;
        }
    }
    return false;
}
}
