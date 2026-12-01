#pragma once
#include "event_control.h"
#include "night_cards.h"

namespace branch_study {
struct NightMonitor : Monitor {
    using Monitor::Monitor;
    double previous_cash=0, last_receipt=-1, income_rate=0, last_hp=-1;
    int previous_choice=0;
    template<class Send,class Prefix> void before(Session& session,const J& cfg,const J& model,Send send,Prefix prefix){
        suppress_deploy=phase!=0;override_move=phase==3;
        const bool probe=cfg.contains("probe_tick") && events.empty();
        if(cfg.at("side")!=name || (probe?session.tick()!=cfg.at("probe_tick").get<int>():session.clock().time<next_sample))return;
        const double t=session.clock().time;
        const bool plant=seat==Seat::plant;
        if(!phase && (events.size()>=(plant?2u:1u) || t>450.))return;
        next_sample=t+(phase?.2:.8);
        const auto v=session.ai_control_view(seat);
        const auto& me=*v.player(name);const auto& foe=*v.player(plant?"zombie":"plant");
        const auto sig=signals(session,v,me);
        int mask=increased(sig.affordable,previous.affordable) | (increased(sig.ready,previous.ready)<<1) |
                 (increased(sig.graves,previous.graves)<<2) | (increased(previous.graves,sig.graves)<<3);
        const bool hurt=last_hp>=0 && me.hp<last_hp;
        previous=sig;last_hp=me.hp;
        if(initialized && me.resource>previous_cash){
            if(last_receipt>=0)income_rate=.5*income_rate+.5*(me.resource-previous_cash)/std::max(1.,t-last_receipt);
            last_receipt=t;
        }
        previous_cash=me.resource;initialized=true;
        if(phase){act(session,v,me,foe,sig,mask,send);return;}
        if(t<cfg.value("start",10.) || (!events.empty() && t-last_event<18.))return;
        double threat=30., close=0, defenders=0;
        for(const auto& enemy:v.units)if(enemy.hp>0 && enemy.side!=seat && enemy.mobile){
            double near=std::hypot(dx(me.x,enemy.x,v),me.y-enemy.y)/v.tile;
            if(plant)for(const auto& own:v.units)if(own.hp>0 && own.side==seat && own.card && own.card->producer)
                near=std::min(near,std::hypot(dx(own.x,enemy.x,v),own.y-enemy.y)/v.tile);
            threat=std::min(threat,near);close+=near<=7.;
        }
        for(const auto& own:v.units)if(own.side==seat && own.hp>0 && own.card && !own.card->producer && own.card->damage>0)++defenders;
        const bool threatened=threat<=7. || hurt;
        if(!threatened && !mask && t<next_legal_check)return;
        next_legal_check=t+3.;
        auto a=candidates(session,v,me,foe,sig);
        if(!a[1].valid&&!a[3].valid)return;
        const bool response_funded=plant && a[3].valid && (mask&1);
        if(plant && events.empty() && !threatened && !response_funded)return;
        if(plant && !events.empty() && !threatened && !mask && t-last_event<40.)return;
        if(!plant && !probe && !mask && !(a[1].valid && a[3].valid))return;
        auto x=features(v,me,foe,sig,a,mask);
        double ready_in=90.,shortfall=500.,target_cost=0.;
        for(const auto& k:me.deck)if(!plant && k.starts_with("zombie:") && spawnable(v,me,k)){
            const auto& c=card(session,k);
            if(!c.is_object() || c.value("behavior",std::string())=="grave")continue;
            const double cost=numeric(c,"cost"), deficit=std::max(0.,cost+a[3].cost-me.resource);
            const double seconds=std::max(std::max(0.,me.cooldown(k,0.)-t),deficit/std::max(.5,income_rate));
            if(seconds<ready_in || (seconds==ready_in && deficit<shortfall)){ready_in=seconds;shortfall=deficit;target_cost=cost;}
        }
        for(double n:{threat/12.,close/5.,defenders/8.,double(threatened),double(response_funded),double(!events.empty()),
                      double(previous_choice==1),double(previous_choice==2),double(previous_choice==3),income_rate/10.,
                      last_receipt<0?2.:(t-last_receipt)/25.,(me.resource-a[3].cost)/200.,target_cost/200.,shortfall/200.,ready_in/30.})x.push_back(clamp(n));
        for(const auto* player:{&me,&foe})for(const auto& key:night_card_ids)x.push_back(player->in_deck(key)?1.:0.);
        const size_t index=events.size();
        int pick=0;
        if(!model.is_null())pick=policy(model,x,a);
        else if(index<cfg.at("path").size())pick=cfg.at("path").at(index).get<int>();
        if(!a.at(pick).valid)throw std::runtime_error("unavailable overnight action");
        J options=J::array();for(const auto& c:a)options.push_back(c.json());
        events.push_back({{"tick",session.tick()},{"prefix",prefix()},{"features",x},{"actions",options},{"choice",pick},{"status","r22"}});
        last_event=t;previous_choice=pick;active=index;
        if(!pick)return;
        ++interventions;
        if(pick==2){phase=2;end=t+6.;suppress_deploy=true;events.at(active)["status"]="waiting";return;}
        if(!plant && pick==3){phase=3;end=t+14.;target=a[3];original_graves=sig.graves;new_grave.clear();
            events.at(active)["status"]="approaching";act(session,v,me,foe,sig,0,send);return;}
        suppress_deploy=deploy(v,foe,a[pick],send);finish(suppress_deploy?"deployed":"rejected");
    }
};
}
