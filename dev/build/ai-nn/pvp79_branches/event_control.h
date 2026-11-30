#pragma once
#include "neural_planner.h"
#include "sim/typed72_app/session.h"
#include "sim/typed/cold_catalog.h"
#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <set>

namespace branch_study {
using ainn::J;
using namespace pvz::typed72app;
using pvz::typed72::Seat;

inline double numeric(const J& card, const char* key) {
    auto it=card.find(key);
    return it!=card.end() && it->is_number() ? it->get<double>() : 0.;
}
inline double clamp(double n) { return std::clamp(n,-3.,3.); }
inline std::string hash(const J& payload) { ainn::Sha256 h; h.update(payload.dump(-1,' ',false,J::error_handler_t::replace)); return h.hex(); }
inline J load_config() {
    if(const auto* file=std::getenv("PVZ_BRANCH_CONFIG")) { std::ifstream f(file); return J::parse(f); }
    return J::object();
}

struct Candidate {
    std::string card,source;
    double x=0,y=0,score=-1e9,cost=0,damage=0,range=0,speed=0,source_hp=0;
    bool valid=false;
    J json() const {return {{"card",card},{"source",source},{"x",x},{"y",y},{"cost",cost},{"damage",damage},{"range",range},{"speed",speed},{"source_hp",source_hp},{"legal",valid}};}
};
struct Signals {std::set<std::string> graves,ready,affordable;};
inline bool increased(const std::set<std::string>& a,const std::set<std::string>& b){
    return std::any_of(a.begin(),a.end(),[&](const auto& k){return !b.count(k);});
}
struct Monitor {
    std::string name;
    Seat seat;
    Signals previous;
    bool initialized=false,seen[2]={false,false},suppress_deploy=false,override_move=false;
    double next_sample=0,last_event=-100.,end=0,next_order=0;
    double next_legal_check=0;
    bool had_both=false;
    int phase=0,interventions=0;
    size_t active=0;
    Candidate target;
    std::set<std::string> original_graves;
    std::string new_grave;
    std::map<std::string,J> cards;
    std::map<std::string,bool> can_spawn;
    J vetoed_templates=J::object();
    J events=J::array(),activity=J::array();
    explicit Monitor(Seat s):name(ainn::seat_text(s)),seat(s){}
    const J& card(Session& session,const std::string& key){
        if(!cards.count(key))cards[key]=session.resolved_unit_card(seat,key);
        return cards.at(key);
    }
    static double dx(double from,double to,const ai::View& v){return std::remainder(to-from,v.width);}
    bool spawnable(const ai::View& view,const ai::Player& me,const std::string& key){
        if(seat!=Seat::zombie)return true;
        if(const auto i=can_spawn.find(key);i!=can_spawn.end())return i->second;
        static const pvz::typed72::ColdCatalog catalog;
        const auto c=catalog.unit_card(key,me.secrets,view.bans,view.map_night);
        const bool expansion=c.expansion.present()&&!c.expansion.is_null()&&!c.expansion.get().empty();
        const std::string native="zombie:"+c.native_input_name;
        bool available=true;
        // ColdAdmission::native_zombie resolves the underlying native template again.
        if(c.behavior!="grave" && !expansion && c.native_input_name!="小鬼僵尸" && key!="zombie:克苏鲁之仆" && catalog.find(native)){
            try{(void)catalog.resolve(native,me.secrets,view.bans);}
            catch(const std::invalid_argument&){available=false;vetoed_templates[key]=native;}
        }
        can_spawn[key]=available;return available;
    }
    Signals signals(Session& session,const ai::View& v,const ai::Player& me){
        Signals out;
        for(const auto& u:v.units)if(u.hp>0. && u.behavior=="grave")out.graves.insert(u.id);
        for(const auto& key:me.deck){
            if(!key.starts_with(name+":"))continue;
            const auto& c=card(session,key);
            if(me.cooldown(key,0.)<=v.time)out.ready.insert(key);
            if(c.is_object() && me.resource>=numeric(c,"cost"))out.affordable.insert(key);
        }
        return out;
    }
    static bool legal(Session& session,const std::string& side,const Candidate& a){
        const J source=a.source.empty()?J(nullptr):J(a.source);
        const auto p=session.placement(side,a.card,a.x,a.y,source,nullptr);
        return (p[0].is_null() || p[0]=="") && p[1].is_object();
    }
    std::array<Candidate,4> candidates(Session& session,const ai::View& v,const ai::Player& me,const ai::Player& foe,const Signals& sig){
        std::array<Candidate,4> result{};
        result[0].valid=result[2].valid=true;
        const double dir=dx(me.x,foe.x,v)>=0?1.:-1.;
        std::vector<Candidate> proposed[4];
        ai::Field field(v.tiles,v.width,v.height,v.tile);
        for(const auto& key:me.deck){
            if(!sig.ready.count(key)||!sig.affordable.count(key)||!spawnable(v,me,key))continue;
            const auto& c=card(session,key); if(!c.is_object())continue;
            const bool zombie=seat==Seat::zombie, grave=c.value("behavior",std::string())=="grave";
            const bool producer=c.value("producer",false);
            const auto behavior=c.value("behavior",std::string());
            static const std::set<std::string> support_only={"pot","lily","coffee","lantern","support","torch","imitater","gold_magnet","shovel"};
            if(!zombie && !producer && support_only.count(behavior))continue;
            const double cost=numeric(c,"cost"), dmg=numeric(c,"damage"), range=numeric(c,"range"), speed=numeric(c,"speed");
            const int which=zombie?(grave?3:1):(producer?1:3);
            auto add=[&](double x,double y,const std::string& source,double hp,double score){
                proposed[which].push_back({key,source,x,y,score,cost,dmg,range,speed,hp,false});
            };
            if(zombie&&!grave){
                for(const auto& u:v.units)if(u.hp>0 && u.behavior=="grave" && u.side==seat){
                    const double distance=std::hypot(dx(u.x,foe.x,v),u.y-foe.y)/v.tile;
                    add(u.x,u.y-24,u.id,u.hp/std::max(1.,u.max_hp),-distance*.12+std::min(dmg,100.)*.009+std::min(speed,200.)*.0015-cost*.0015);
                }
            }else{
                for(const auto& zone:field.spots)for(const auto& spot:zone){
                    const double ahead=dx(me.x,spot.x,v)*dir/v.tile,dy=std::abs(me.y-spot.y)/v.tile;
                    if(std::abs(ahead)>6. || dy>3.5 || (zombie && (ahead<1.5 || ahead>5.)))continue;
                    const double desired=zombie?3.5:producer?-.8:1.3;
                    double tactical=0.;
                    if(!producer && !zombie){
                        double nearest=20.;for(const auto& u:v.units)if(u.hp>0. && u.side!=seat && u.mobile)nearest=std::min(nearest,std::hypot(dx(spot.x,u.x,v),spot.y-u.y)/v.tile);
                        tactical=std::min(1.,(std::max(1.,range/v.tile)+1.)/(1.+nearest))+.005*std::min(dmg,120.);
                    }
                    add(spot.x,spot.y-24.,"",0.,-std::abs(ahead-desired)*.55-dy*.5+tactical-cost*.002);
                }
            }
        }
        for(int i:{1,3}){
            auto& list=proposed[i];
            std::stable_sort(list.begin(),list.end(),[](const auto& a,const auto& b){return a.score>b.score;});
            for(auto& a:list)if(legal(session,name,a)){a.valid=true;result[i]=a;break;}
        }
        return result;
    }

    std::vector<double> features(const ai::View& v,const ai::Player& me,const ai::Player& foe,const Signals& sig,
                                const std::array<Candidate,4>& actions,int mask) const {
        double nearest=30.,own=0,enemy=0,econ=0,pressure=0;
        for(const auto& u:v.units)if(u.hp>0.){
            if(u.side==seat){++own;if(u.card&&u.card->producer)++econ;}
            else{++enemy;const double d=std::hypot(dx(me.x,u.x,v),me.y-u.y)/v.tile;nearest=std::min(nearest,d);pressure+=std::exp(-d/4.);}
        }
        double soon=60.,gap=300.;
        for(const auto& key:me.deck)if(cards.count(key)){
            const double cd=me.cooldown(key,0.)-v.time,missing=numeric(cards.at(key),"cost")-me.resource;
            if(cd>0)soon=std::min(soon,cd);if(missing>0)gap=std::min(gap,missing);
        }
        std::vector<double> f={v.time/300.,me.hp/std::max(1.,me.max_hp),foe.hp/std::max(1.,foe.max_hp),me.resource/250.,foe.resource/250.,
             std::abs(dx(me.x,foe.x,v))/v.tile/20.,nearest/15.,pressure/3.,own/10.,enemy/10.,econ/5.,sig.graves.size()/5.,
             sig.ready.size()/7.,sig.affordable.size()/7.,soon/30.,gap/180.,double(bool(mask&1)),double(bool(mask&2)),
             double(bool(mask&4)),double(bool(mask&8))};
        for(int i:{1,3}){
            const auto& a=actions[i]; f.insert(f.end(),{double(a.valid),a.cost/180.,a.damage/80.,a.range/600.,a.speed/100.,a.source_hp,
                a.valid?std::abs(dx(a.x,foe.x,v))/v.tile/20.:0.,a.valid?dx(me.x,a.x,v)/v.tile/6.:0.});
        }
        for(auto& n:f)n=clamp(n);
        return f;
    }
    int policy(const J& model,const std::vector<double>& x,const std::array<Candidate,4>& a) const {
        const auto& mean=model.at("mean");const auto& scale=model.at("scale");
        std::vector<double> hidden=model.at("b1").get<std::vector<double>>();
        for(size_t i=0;i<x.size();++i){
            const double z=std::clamp((x[i]-mean.at(i).get<double>())/scale.at(i).get<double>(),-4.,4.);
            for(size_t j=0;j<hidden.size();++j)hidden[j]+=z*model.at("w1").at(i).at(j).get<double>();
        }
        for(auto& n:hidden)n=std::tanh(n);
        int pick=0;double best=model.at("margin").get<double>();
        for(int k=1;k<4;++k)if(a[k].valid){
            double value=model.at("b2").at(k-1).get<double>();
            for(size_t j=0;j<hidden.size();++j)value+=hidden[j]*model.at("w2").at(j).at(k-1).get<double>();
            if(value>best){pick=k;best=value;}
        }
        return pick;
    }
    template<class Send> bool deploy(const ai::View& v,const ai::Player& foe,const Candidate& a,Send send){
        J data={{"type","deploy"},{"card",a.card},{"x",a.x},{"y",a.y},{"facing",dx(a.x,foe.x,v)>=0?1:-1}};
        if(!a.source.empty())data["grave"]=a.source;
        const auto error=send(data);activity.push_back({{"t",v.time},{"event",active},{"command",data},{"error",error}});
        return error.empty();
    }
    void finish(const std::string& result){events.at(active)["status"]=result;phase=0;}
    template<class Send> void act(Session& session,const ai::View& v,const ai::Player& me,const ai::Player& foe,
                                 const Signals& sig,int mask,Send send){
        if(phase==0)return;
        if(phase==2){
            if(v.time>=end || mask){finish("wait ended");return;}
            suppress_deploy=true;return;
        }
        if(v.time>=end){finish(phase==3?"approach timed out":"spawn timed out");return;}
        suppress_deploy=true;
        if(phase==3){
            const double offset=dx(me.x,target.x,v);override_move=true;
            if(std::abs(offset)<=1.25*v.tile && std::abs(me.y-target.y)<3.*v.tile && legal(session,name,target)){
                if(deploy(v,foe,target,send)){phase=4;end=v.time+10.;events.at(active)["built"]=true;}
                else finish("grave rejected");
            }else if(v.time>=next_order){
                const bool jump=std::abs(me.y-target.y)>v.tile && me.grounded;
                const auto error=send(J{{"type","move"},{"move",offset>=0?1:-1},{"jump",jump},{"edge",jump}});
                if(!error.empty())throw std::runtime_error("invalid experimental movement command: "+error);
                next_order=v.time+.20;
            }
        }else if(phase==4){
            for(const auto& u:v.units)if(u.side==seat && u.hp>0 && u.behavior=="grave" && u.card_id==target.card
                 && !original_graves.count(u.id) && std::hypot(dx(target.x,u.x,v),target.y-(u.y-24.))<2*v.tile){
                new_grave=u.id;
                events.at(active)["grave_id"]=new_grave;
                for(const auto& key:me.deck)if(key.starts_with("zombie:") && sig.ready.count(key) && sig.affordable.count(key)
                    && card(session,key).value("behavior",std::string())!="grave" && spawnable(v,me,key)){
                    Candidate a;a.card=key;a.source=u.id;a.x=u.x;a.y=u.y-24.;
                    if(legal(session,name,a) && deploy(v,foe,a,send)){events.at(active)["spawned"]=true;finish("new grave deployed");return;}
                }
                return;
            }
            if(!new_grave.empty())finish("new grave lost");
        }
    }
    template<class Send,class Prefix> void before(Session& session,const J& cfg,const J& model,Send send,Prefix prefix){
        suppress_deploy=phase!=0;override_move=phase==3;
        const double t=session.clock().time;
        const auto mode=cfg.value("mode",std::string("off"));
        if(mode=="off" || (mode!="trace" && cfg.at("side")!=name) || t<next_sample)return;
        next_sample=t+(phase==3||phase==4?.2:.5);
        if(phase==0 && (t>600. || ((mode=="trace" || mode=="force" || mode=="single") && seen[1])))return;
        const auto view=session.ai_control_view(seat);
        const auto& me=*view.player(name);const auto& foe=*view.player(name=="plant"?"zombie":"plant");
        const auto sig=signals(session,view,me);
        int mask=(increased(sig.affordable,previous.affordable)?1:0) | (increased(sig.ready,previous.ready)?2:0) |
                       (increased(sig.graves,previous.graves)?4:0) | (increased(previous.graves,sig.graves)?8:0);
        previous=sig;
        if(!initialized){initialized=true;return;}
        if(phase){act(session,view,me,foe,sig,mask,send);return;}
        const bool contested=cfg.value("both_required",false);
        if(t<10. || (!mask && (!contested || t<next_legal_check)))return;
        const int window=t<120.?0:t<=300.?1:-1;
        const bool standard=window>=0 && !seen[window];
        if(mode=="multi" && (events.size()>=8 || (!events.empty() && t-last_event<32.)))return;
        const bool additional=mode=="multi" && t-last_event>=32. && events.size()<8;
        if(!standard && !additional)return;
        if(mode=="single" && interventions)return;
        auto a=candidates(session,view,me,foe,sig);
        if(contested){
            next_legal_check=t+2.;
            const bool both=a[1].valid && a[3].valid;
            if(both && !had_both)mask|=16;
            had_both=both;
            if(!both || !mask)return;
        }
        if(!a[1].valid&&!a[3].valid)return;
        if(window>=0)seen[window]=true;
        last_event=t;
        auto x=features(view,me,foe,sig,a,mask); int pick=0;
        if(mode=="force" && session.tick()==cfg.at("tick").get<int64_t>())pick=cfg.at("choice");
        if(mode=="single"||mode=="multi")pick=policy(model,x,a);
        if(!a.at(pick).valid)throw std::runtime_error("forced option is illegal");
        J actions=J::array();for(const auto& item:a)actions.push_back(item.json());
        J event={{"tick",session.tick()},{"window",window},{"signal",mask},{"features",x},{"actions",actions},{"choice",pick},
                 {"prefix",prefix()},{"status","r22"}};
        active=events.size();events.push_back(event);
        if(!pick)return;
        ++interventions;
        if(pick==2){phase=2;end=t+6.;suppress_deploy=true;events.at(active)["status"]="waiting";return;}
        if(seat==Seat::zombie && pick==3){
            phase=3;end=t+14.;target=a[3];original_graves=sig.graves;new_grave.clear();events.at(active)["status"]="approaching";
            act(session,view,me,foe,sig,0,send);return;
        }
        suppress_deploy=true;
        const bool placed=deploy(view,foe,a[pick],send);
        suppress_deploy=placed;finish(placed?"deployed":"rejected");
    }
    bool block(const std::string& kind)const{return (kind=="deploy"&&suppress_deploy)||(kind=="move"&&override_move);}
};
} // namespace branch_study

