#pragma once
#include "sim/pvp/pvprt.h"
#include <algorithm>
#include <cmath>
#include <cstdlib>

namespace pvz::pressure741::blend {
// This affects presentation only. Keep the translated sampler as an A/B control.
inline bool enabled() {
    static const bool on=[] { const char* setting=std::getenv("PVP83_BLEND");return !setting||*setting!='0'; }();
    return on;
}
inline double duration(double delta,double gap,bool slow,double prior) {
    // A 20 Hz producer alternates 1 and 2 native ticks. Use the actual arrival
    // interval to fill short ticks too. Never extrapolate across packet loss.
    const double base=std::min(delta,slow?.120:.050);
    const double window=std::min({gap,delta*(slow?4.:2.),slow?.160:.120});
    // A burst after a delayed update often leaves an unfinished segment.
    // Retain a fraction of that time, never whole additional snapshots.
    // Once the arrival interval recovers, the adjustment disappears.
    const double reserve=(!slow && gap>=0. && gap<.045 && prior>.047 && delta>=.024)
        ? std::min(.090,.050+.35*(prior-gap)) : 0.;
    return std::max({base,window,reserve});
}

inline V sample(const V& view,const V& previous,double remaining) {
    const V latest=view.get(SV("battle")), prior=previous.get(SV("battle"));
    V terrain=view.get(SV("map"));
    if(!terrain.truthy())terrain=latest.get(SV("map"));
    const double width=terrain.get(SV("width"),V(0.)).num();
    const double limit=2.*terrain.get(SV("tile_size"),V(48.)).num();
    const V zero=V::tuple({V(0.),V(0.)});
    auto offset=[&](double dx,double dy)->V {
        if(width>0. && (dx>=width*.5||dx< -width*.5))
            dx-=width*std::floor(dx/width+.5);
        if(std::abs(dx)>limit||std::abs(dy)>limit||(!dx&&!dy))return zero;
        return V::tuple({V(dx*remaining),V(dy*remaining)});
    };
    auto moved=[&](const V& entity,const V& d)->V {
        if(!d.idx(0).num()&&!d.idx(1).num())return entity;
        double x=entity.get(SV("x")).num()+d.idx(0).num();
        if(width>0. && (x<0.||x>=width))x-=width*std::floor(x/width);
        return py::dict_of(entity,{{SV("x"),V(x)},{SV("y"),V(entity.get(SV("y")).num()+d.idx(1).num())}});
    };
    // Process the snapshot dictionaries in place for reads. Allocate only a
    // sparse overlay and copies for moving units, never touch the source.
    const V positions=latest.get(SV("native_frame")).get(SV("positions"));
    const V old=prior.get(SV("native_frame")).get(SV("positions"));
    const V prior_offsets=prior.get(SV("_visual_offsets"));
    V offsets=V::dict();
    if(positions.is_dict()&&old.is_dict()) {
        offsets.kv().reserve(positions.len()+4);
        for(const auto& [uid,p]:positions.kv()) {
            const V* from=old.find(uid);
            if(!from)continue;
            const V* d=prior_offsets.find(uid);
            const double dx=from->idx(0).num()+(d?d->idx(0).num():0.)-p.idx(0).num();
            const double dy=from->idx(1).num()+(d?d->idx(1).num():0.)-p.idx(1).num();
            if(dx||dy)offsets.at(uid)=offset(dx,dy);
        }
    }
    const V roster=latest.get(SV("players")), prior_players=prior.get(SV("players"));
    const V seat=latest.get(SV("local_seat"));
    V players=V::dict();
    if(roster.is_dict())for(const auto& [side,player]:roster.kv()) {
        const V before=prior_players.get(side);
        V d=zero;
        if(before.truthy() && before.get(SV("teleport_ready_at"))==player.get(SV("teleport_ready_at"))
            && !before.get(SV("absent")).truthy() && !player.get(SV("absent")).truthy()
            && before.get(SV("hp"),V(1.)).num()>0. && player.get(SV("hp"),V(1.)).num()>0.)
            d=offset(before.get(SV("x")).num()-player.get(SV("x")).num(),
                     before.get(SV("y")).num()-player.get(SV("y")).num());
        V real=side;
        if(seat==SV("plant2")||seat==SV("zombie2")) {
            const V faction=seat==SV("plant2")?SV("plant"):SV("zombie");
            if(side==faction)real=seat;
            else if(side==seat)real=faction;
        }
        offsets.at(SV("hero:")+real)=d;
        players.at(side)=moved(player,d);
    }
    const V units=latest.get(SV("units"));
    V shown=V::list();
    if(units.is_list()) {
        shown.items().reserve(units.len());
        for(const V& unit:units.items()) {
            const V* d=offsets.find(unit.get(SV("id")));
            shown.append(d?moved(unit,*d):unit);
        }
    }
    const V battle=py::dict_of(latest,{{SV("players"),players},{SV("units"),shown},{SV("_visual_offsets"),offsets}});
    return py::dict_of(view,{{SV("battle"),battle}});
}
}
