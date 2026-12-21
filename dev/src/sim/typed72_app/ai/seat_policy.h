#pragma once
#include "core/seat_policy.h"
#include "sim/typed72_app/session.h"
#include "sim/typed72_app/ai/controller.h"
#include <set>
namespace pvz::typed72app::seat_ai {
using J=nlohmann::json;
using typed72::Seat;
inline double numeric(const J& c,const char* k){return c.contains(k)&&c.at(k).is_number()?c.at(k).get<double>():0.;}
inline double clamp(double n){return std::clamp(n,-3.,3.);}
inline const std::vector<std::string> night_card_ids={"plant:三叶草","plant:三向射手","plant:仙人掌","plant:冰冻生菜","plant:冰瓜投手","plant:南瓜头","plant:卷心菜投手","plant:原始土豆地雷","plant:原始豌豆射手","plant:双发射手","plant:双子向日葵","plant:向日葵","plant:吸金磁","plant:咖啡豆","plant:回旋镖射手","plant:土豆地雷","plant:地刺","plant:地刺王","plant:坚果","plant:墓碑吞噬者","plant:大喷菇","plant:大嘴花","plant:大蒜","plant:寒冰射手","plant:寒冰菇","plant:寒冰辣椒","plant:小喷菇","plant:巴豆","plant:幽灵辣椒","plant:弹簧草","plant:忧郁藤蔓","plant:忧郁蘑菇","plant:抓人草","plant:抓人草触手","plant:旋转芜菁","plant:旋转菠萝","plant:机枪射手","plant:杨桃","plant:模仿者","plant:樱桃炸弹","plant:毁灭菇","plant:毒镖射手","plant:水盆","plant:海蘑菇","plant:激光豆","plant:火炬树桩","plant:火爆辣椒","plant:玉米加农炮","plant:玉米投手","plant:甜椒投手","plant:甜薯","plant:睡莲","plant:石块","plant:石果子","plant:磁力菇","plant:窝瓜","plant:缠绕海草","plant:胆小菇","plant:芦笋战机","plant:花盆","plant:草坪","plant:萝卜伞","plant:蓝火树桩","plant:裂荚射手","plant:西瓜投手","plant:豌豆射手","plant:豌豆迫击炮","plant:超载芦苇","plant:路灯花","plant:金盏花","plant:闪电芦苇","plant:阳光菇","plant:阳光藤蔓","plant:雷蘑菇","plant:香蒲","plant:高坚果","plant:魅惑菇","plant:黄金蓓蕾","plant:龙蒺藜","secret:三叶草","secret:三向蓝火","secret:体香","secret:光疗","secret:卷心菜","secret:压顶","secret:咖啡","secret:地刺","secret:地雷","secret:大帝","secret:密植","secret:小喷","secret:尖刺","secret:强健","secret:抖M","secret:无土栽培","secret:核平","secret:正午","secret:毒气","secret:毒镖","secret:水兵","secret:猫尾","secret:电疗","secret:疾行","secret:石果","secret:硬化","secret:磁力","secret:聚能","secret:肆意模仿","secret:胆大","secret:蓝火","secret:补光","secret:触手","secret:豌豆杂交","secret:转向","secret:速植","secret:闪现","secret:阳光","secret:雷霆","secret:魅惑","secret:麻痹","secret:黄油","secret:龙蒺藜","zombie:三叶草僵尸","zombie:中型史莱姆","zombie:乌鸦","zombie:传送带僵尸","zombie:伴舞僵尸","zombie:倭瓜僵尸","zombie:克苏鲁之仆","zombie:双生脑光墓碑","zombie:史莱姆僵尸","zombie:吸金磁僵尸","zombie:坚固脑光墓碑","zombie:坚果僵尸","zombie:垃圾桶僵尸","zombie:墓碑吞噬者僵尸","zombie:大喷菇僵尸","zombie:小丑僵尸","zombie:小型史莱姆","zombie:小鬼僵尸","zombie:小鬼炮","zombie:巨人僵尸","zombie:成长脑光墓碑","zombie:投篮车僵尸","zombie:报纸僵尸","zombie:掷弹兵僵尸","zombie:撑杆跳僵尸","zombie:旗帜僵尸","zombie:普通僵尸","zombie:机枪僵尸","zombie:梯子僵尸","zombie:橄榄球僵尸","zombie:死神僵尸","zombie:残骸墓碑（非生产）","zombie:毁灭菇僵尸","zombie:气球僵尸","zombie:水上双生脑光墓碑","zombie:水上成长脑光墓碑","zombie:水上脑光墓碑","zombie:海盗船长","zombie:海盗鹦鹉","zombie:海豚僵尸","zombie:滚桶僵尸","zombie:潜水僵尸","zombie:盾卫僵尸","zombie:石化火炬","zombie:石化藤蔓","zombie:矿工僵尸","zombie:稻草人","zombie:红眼巨人","zombie:脑光墓碑","zombie:舞王僵尸","zombie:萝卜伞僵尸","zombie:角斗士巨人","zombie:豌豆僵尸","zombie:路灯花僵尸","zombie:路障僵尸","zombie:蹦蹦僵尸","zombie:辣椒僵尸","zombie:钢门普通僵尸","zombie:钩索僵尸","zombie:铁桶僵尸","zombie:铁桶钢门僵尸","zombie:雪人僵尸","zombie:雪橇车僵尸","zombie:雪橇车小队","zombie:雪橇车小队僵尸","zombie:飞贼僵尸","zombie:高坚果僵尸","zombie:鸭子普通僵尸","zombie:鸭子路障僵尸","zombie:鸭子铁桶僵尸","zombie:黑撑杆僵尸","zombie:黑旗帜僵尸","zombie:黑普通僵尸","zombie:黑橄榄僵尸","zombie:黑路障僵尸","zombie:黑蹦蹦僵尸","zombie:黑铁桶僵尸","zsecret:一大波僵尸","zsecret:三五成群","zsecret:不可撼动","zsecret:专注啃咬","zsecret:二手","zsecret:体育生","zsecret:僵王出品","zsecret:加急","zsecret:坤坤","zsecret:大运！小子","zsecret:头兵","zsecret:威压","zsecret:守卫","zsecret:手雷","zsecret:散弹攻击","zsecret:斩首行动","zsecret:暴怒","zsecret:最后攻势","zsecret:植物僵尸","zsecret:汇流","zsecret:沉默","zsecret:海陆空","zsecret:狂暴","zsecret:狂野舞步","zsecret:玉米卷","zsecret:生生不息","zsecret:石更！","zsecret:空输","zsecret:立棍！小子","zsecret:脑光","zsecret:自爆","zsecret:船锚","zsecret:萝卜伞","zsecret:补贴","zsecret:解除封印","zsecret:豌豆","zsecret:起床！","zsecret:蹦蹦","zsecret:远离诱惑","zsecret:遗骸","zsecret:阿姆斯特朗","zsecret:鸦群","zsecret:黏糊糊"};
struct Candidate {
    std::string card,source;
    double x=0,y=0,score=-1e9,cost=0,damage=0,range=0,speed=0,source_hp=0;
    bool valid=false;
};
struct Signals {std::set<std::string> graves,ready,affordable;};
inline bool increased(const std::set<std::string>& a,const std::set<std::string>& b){
    return std::any_of(a.begin(),a.end(),[&](const auto& k){return !b.count(k);});
}
struct Monitor {
    std::string name;
    Seat owner,seat;
    Signals previous;
    bool initialized=false,suppress_deploy=false,override_move=false;
    double next_sample=0,last_event=-100.,end=0,next_order=0;
    double next_legal_check=0;
    int phase=0;
    Candidate target;
    std::set<std::string> original_graves;
    std::string new_grave;
    std::map<std::string,J> cards;
    std::map<std::string,bool> can_spawn;
    size_t decisions=0;
    explicit Monitor(Seat s):name(pvz::typed72::seat_name(pvz::typed72::team_of(s))),owner(s),seat(pvz::typed72::team_of(s)){}
    const J& card(Session& session,const std::string& key){
        if(!cards.count(key))cards[key]=session.resolved_unit_card(owner,key);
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
            catch(const std::invalid_argument&){available=false;}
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
    std::array<Candidate,4> candidates(Session& session,const ai::View& v,const ai::Player& me,const ai::Player& foe,const Signals& sig,const std::string& focus=""){
        std::array<Candidate,4> result{};
        result[0].valid=result[2].valid=true;
        const double dir=dx(me.x,foe.x,v)>=0?1.:-1.;
        std::vector<Candidate> proposed[4];
        ai::Field field(v.tiles,v.width,v.height,v.tile);
        for(const auto& key:me.deck){
            if(!sig.ready.count(key)||!sig.affordable.count(key)||!spawnable(v,me,key))continue;
            const auto& c=card(session,key); if(!c.is_object())continue;
            const bool zombie=seat==Seat::zombie, grave=c.value("behavior",std::string())=="grave";
            if(zombie && !focus.empty() && !grave && key!=focus)continue;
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
            for(auto& a:list)if(legal(session,std::string(pvz::typed72::seat_name(owner)),a)){a.valid=true;result[i]=a;break;}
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
    static std::vector<double> run_layers(const J& layers,const std::vector<double>& input){
        std::vector<double> cur=input,next;
        for(const auto& layer:layers){
            const auto& w=layer.at("weights");
            const auto& b=layer.at("bias");
            const std::string act=layer.value("activation",std::string("tanh"));
            next.resize(w.size());
            for(size_t o=0;o<w.size();++o){
                double acc=b.at(o).get<double>();
                const auto& row=w.at(o);
                for(size_t i=0;i<cur.size();++i)acc+=cur[i]*row.at(i).get<double>();
                next[o]=seat_policy::activate(acc,act);
            }
            cur.swap(next);
        }
        return cur;
    }
    int policy(const J& model,const std::vector<double>& x,const std::array<Candidate,4>& a) const {
        const auto& mean=model.at("mean");const auto& scale=model.at("scale");
        int pick=0;double best=model.at("margin").get<double>();
        if(model.contains("layers")){
            std::vector<double> z(x.size());
            for(size_t i=0;i<x.size();++i)z[i]=std::clamp((x[i]-mean.at(i).get<double>())/scale.at(i).get<double>(),-4.,4.);
            const auto logits=run_layers(model.at("layers"),z);
            for(int k=1;k<4;++k)if(a[k].valid&&size_t(k-1)<logits.size()){
                if(logits[size_t(k-1)]>best){pick=k;best=logits[size_t(k-1)];}
            }
            return pick;
        }
        std::vector<double> hidden=model.at("b1").get<std::vector<double>>();
        for(size_t i=0;i<x.size();++i){
            const double z=std::clamp((x[i]-mean.at(i).get<double>())/scale.at(i).get<double>(),-4.,4.);
            for(size_t j=0;j<hidden.size();++j)hidden[j]+=z*model.at("w1").at(i).at(j).get<double>();
        }
        for(auto& n:hidden)n=std::tanh(n);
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
        const auto error=send(data);
        return error.empty();
    }
    void finish(){phase=0;}
    template<class Send> void act(Session& session,const ai::View& v,const ai::Player& me,const ai::Player& foe,
                                 const Signals& sig,int mask,Send send){
        if(phase==0)return;
        if(phase==2){
            if(v.time>=end || mask){finish();return;}
            suppress_deploy=true;return;
        }
        if(v.time>=end){finish();return;}
        suppress_deploy=true;
        if(phase==3){
            const double offset=dx(me.x,target.x,v);override_move=true;
            if(std::abs(offset)<=1.25*v.tile && std::abs(me.y-target.y)<3.*v.tile && legal(session,std::string(pvz::typed72::seat_name(owner)),target)){
                if(deploy(v,foe,target,send)){phase=4;end=v.time+10.;}
                else finish();
            }else if(v.time>=next_order){
                const bool jump=std::abs(me.y-target.y)>v.tile && me.grounded;
                const auto error=send(J{{"type","move"},{"move",offset>=0?1:-1},{"jump",jump},{"edge",jump}});
                if(!error.empty()){finish();return;}
                next_order=v.time+.20;
            }
        }else if(phase==4){
            for(const auto& u:v.units)if(u.side==seat && u.hp>0 && u.behavior=="grave" && u.card_id==target.card
                 && !original_graves.count(u.id) && std::hypot(dx(target.x,u.x,v),target.y-(u.y-24.))<2*v.tile){
                new_grave=u.id;
                
                for(const auto& key:me.deck)if(key.starts_with("zombie:") && sig.ready.count(key) && sig.affordable.count(key)
                    && card(session,key).value("behavior",std::string())!="grave" && spawnable(v,me,key)){
                    Candidate a;a.card=key;a.source=u.id;a.x=u.x;a.y=u.y-24.;
                    if(legal(session,std::string(pvz::typed72::seat_name(owner)),a) && deploy(v,foe,a,send)){finish();return;}
                }
                return;
            }
            if(!new_grave.empty())finish();
        }
    }
    double previous_cash=0, last_receipt=-1, income_rate=0, last_hp=-1;
    int previous_choice=0;
    template<class Send> void before(Session& session,const ai::View& v,const J& model,int64_t seed,Send send){
        suppress_deploy=phase!=0;override_move=phase==3;
        if(v.time<next_sample)return;
        const double t=session.clock().time;
        const bool plant=seat==Seat::plant;
        if(!phase && (decisions>=(plant?2u:1u) || t>450.))return;
        next_sample=t+(phase?.2:.8);
        const auto* me_ptr=v.player(name);if(!me_ptr||me_ptr->absent||me_ptr->hp<=0)return;
        const auto& me=*me_ptr;
        ai::Player goal;goal.x=std::fmod(me.x+v.width*.5,v.width);goal.y=me.y;goal.hp=goal.max_hp=1.;
        const ai::Player* enemy=v.player(plant?"zombie":"plant");
        if(!enemy){
            double nearest=v.width+v.height;
            for(const auto& u:v.units)if(u.hp>0 && u.side!=seat){
                double distance=std::hypot(dx(me.x,u.x,v),me.y-u.y);
                if(distance<nearest){nearest=distance;goal.x=u.x;goal.y=u.y;goal.hp=u.hp;goal.max_hp=u.max_hp;}
            }
        }
        const auto& foe=enemy?*enemy:goal;
        std::string focus;
        if(!plant){
            for(const auto& k:me.deck)if(k=="zombie:黑路障僵尸"||k=="zombie:路灯花僵尸"||k=="zombie:盾卫僵尸"||k=="zombie:钩索僵尸"){focus=k;break;}
            if(focus.empty())return;
        }
        constexpr double starts[]={10.,15.,30.,55.};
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
        if(t<(plant?starts[uint64_t(seed)%4]:34.) || (decisions!=0 && t-last_event<18.))return;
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
        auto a=candidates(session,v,me,foe,sig,focus);
        if(!a[1].valid&&!a[3].valid)return;
        if(!plant && !a[1].valid)return;
        const bool response_funded=plant && a[3].valid && (mask&1);
        if(plant && decisions==0 && !threatened && !response_funded)return;
        if(plant && decisions!=0 && !threatened && !mask && t-last_event<40.)return;
        if(!plant && !mask && !(a[1].valid && a[3].valid))return;
        auto x=features(v,me,foe,sig,a,mask);
        double ready_in=90.,shortfall=500.,target_cost=0.;
        for(const auto& k:me.deck)if(!plant && k.starts_with("zombie:") && spawnable(v,me,k)){
            const auto& c=card(session,k);
            if(!c.is_object() || c.value("behavior",std::string())=="grave")continue;
            const double cost=numeric(c,"cost"), deficit=std::max(0.,cost+a[3].cost-me.resource);
            const double seconds=std::max(std::max(0.,me.cooldown(k,0.)-t),deficit/std::max(.5,income_rate));
            if(seconds<ready_in || (seconds==ready_in && deficit<shortfall)){ready_in=seconds;shortfall=deficit;target_cost=cost;}
        }
        for(double n:{threat/12.,close/5.,defenders/8.,double(threatened),double(response_funded),double(decisions!=0),
                      double(previous_choice==1),double(previous_choice==2),double(previous_choice==3),income_rate/10.,
                      last_receipt<0?2.:(t-last_receipt)/25.,(me.resource-a[3].cost)/200.,target_cost/200.,shortfall/200.,ready_in/30.})x.push_back(clamp(n));
        for(const auto* player:{&me,&foe})for(const auto& key:night_card_ids)x.push_back(player->in_deck(key)?1.:0.);
        if(!plant)for(auto k:{"zombie:黑路障僵尸","zombie:路灯花僵尸","zombie:盾卫僵尸","zombie:钩索僵尸"})x.push_back(double(a[1].card==k));
        const int pick=policy(model,x,a);
        ++decisions;
        last_event=t;previous_choice=pick;
        if(!pick)return;
        if(pick==2){phase=2;end=t+6.;suppress_deploy=true;return;}
        if(!plant && pick==3){phase=3;end=t+14.;target=a[3];original_graves=sig.graves;new_grave.clear();
            act(session,v,me,foe,sig,0,send);return;}
        suppress_deploy=deploy(v,foe,a[pick],send);finish();
    }

    bool block(const std::string& kind)const{return (kind=="deploy"&&suppress_deploy)||(kind=="move"&&override_move);}
};
using Vec=std::vector<double>;
struct Site {double x,y;Vec f;};
struct Troop {std::string id;double x,y,hp;bool blue,flying;};
struct Frame {
    double width=1,tile=1;Vec context;
    std::vector<Site> sites;std::vector<Troop> troops;
    double horizontal(double a,double b)const{return std::remainder(b-a,width)/tile;}
    double distance(double x,double y,double xx,double yy)const{return std::hypot(horizontal(x,xx),(yy-y)/tile);}
    int nearest(const std::optional<std::pair<double,double>>& point)const{
        if(!point)return -1;int result=-1;double best=1e9;
        for(int i=0;i<(int)sites.size();++i){
            double d=distance(point->first,point->second,sites[i].x,sites[i].y);
            if(d<best){best=d;result=i;}
        }
        return result;
    }
    Vec blue_input(int i,int red)const{
        const auto& a=sites[i];const auto& b=sites[red];Vec v=a.f;
        v.push_back(distance(a.x,a.y,b.x,b.y)/10.);v.push_back(horizontal(b.x,a.x)/10.);v.push_back((a.y-b.y)/tile/5.);return v;
    }
    Vec unit_input(const Troop& u,int r,int b)const{
        const auto& red=sites[r];const auto& blue=sites[b];
        double dr=distance(u.x,u.y,red.x,red.y),db=distance(u.x,u.y,blue.x,blue.y);
        return {dr/12.,db/12.,(dr-db)/8.,horizontal(u.x,red.x)/12.,horizontal(u.x,blue.x)/12.,u.hp,double(u.flying),
            distance(red.x,red.y,blue.x,blue.y)/10.,double(troops.size())/12.};
    }
};
inline Frame observe(const ai::View& v){
    Frame a;a.width=v.width;a.tile=v.tile;
    const auto* hero=v.player("zombie");if(!hero)return a;
    const auto& me=*hero;ai::Player goal;goal.x=std::fmod(me.x+v.width*.5,v.width);goal.y=me.y;goal.hp=goal.max_hp=1.;
    for(const auto& u:v.units)if(u.side==Seat::plant&&u.hp>0){goal.x=u.x;goal.y=u.y;goal.hp=u.hp;goal.max_hp=u.max_hp;if(u.behavior=="brain")break;}
    const auto* defender=v.player("plant");const auto& enemy=defender?*defender:goal;
    std::vector<const ai::Unit*> plants;
    for(const auto& u:v.units)if(u.hp>0){
        if(u.side==Seat::zombie && u.rally_group && *u.rally_group!="command")
            a.troops.push_back({u.id,u.x,u.y,u.hp/std::max(1.,u.max_hp),*u.rally_group=="blue",u.flying});
        if(u.side==Seat::plant && !u.mobile && !u.flying && u.card)plants.push_back(&u);
    }
    if(a.troops.size()<2||plants.empty())return a;
    ai::Field field(v.tiles,v.width,v.height,v.tile);
    // Red and blue can occupy the standing tile at a plant or either neighbouring approach.
    std::set<std::pair<double,double>> coords;
    for(const auto* p:plants){
        for(int off:{0,-1,1}){
            double best=2.75;const ai::Spot* spot=nullptr;
            for(const auto& zone:field.spots)for(const auto& s:zone){
                double d=a.distance(p->x+off*v.tile,p->y-v.tile*.5,s.x,s.y);
                if(d<best){best=d;spot=&s;}
            }
            if(spot)coords.insert({(std::floor(spot->x/v.tile)+.5)*v.tile,(std::floor(spot->y/v.tile)+.5)*v.tile});
        }
    }
    double span=0,closest=100,balanced=0;
    for(const auto& coordinate:coords){
        const double x=coordinate.first,y=coordinate.second;
        if(x<0||x>=v.width||y<0||y>=v.height)continue;
        const ai::Unit* p=*std::min_element(plants.begin(),plants.end(),[&](auto* l,auto* r){return a.distance(x,y,l->x,l->y)<a.distance(x,y,r->x,r->y);});
        int near=0,left=0,right=0,guards=0;double dmin=100;
        for(const auto& u:a.troops){
            double dx=a.horizontal(x,u.x),d=a.distance(x,y,u.x,u.y);dmin=std::min(dmin,d);
            near+=d<=6;left+=dx<-.5 && dx>=-12;right+=dx>.5 && dx<=12;
        }
        for(const auto* q:plants)guards+=q!=p && q->card->damage>0 && a.distance(p->x,p->y,q->x,q->y)<=3.;
        for(const auto* q:plants)span=std::max(span,a.distance(q->x,q->y,p->x,p->y));
        balanced=std::max(balanced,double(std::min(left,right)));closest=std::min(closest,dmin);
        Vec f={double(p->card->producer),double(p->card_id=="plant:脑子"||p->card_id=="plant:黄金脑子"),
            p->hp/std::max(1.,p->max_hp),double(guards)/4.,dmin/12.,double(near)/8.,double(left)/8.,double(right)/8.,
            a.horizontal(p->x,x), (y-p->y)/v.tile,a.distance(x,y,p->x,p->y),a.distance(x,y,enemy.x,enemy.y)/12.,
            a.distance(x,y,me.x,me.y)/12.,double(plants.size())/8.,double(a.troops.size())/12.};
        a.sites.push_back({x,y,f});
    }
    a.context={double(a.troops.size())/12.,double(plants.size())/8.,me.hp/std::max(1.,me.max_hp),enemy.hp/std::max(1.,enemy.max_hp),
        span/12.,closest/12.,balanced/4.,v.time/300.,me.resource/250.};
    return a;
}
inline double score(const J& net,const Vec& v){
    if(net.contains("layers")){
        if(v.size()!=net.at("mean").size())throw std::runtime_error("squad feature dimension mismatch");
        Vec z(v.size());
        for(size_t i=0;i<v.size();++i)z[i]=std::clamp((v[i]-net["mean"][i].get<double>())/net["scale"][i].get<double>(),-4.,4.);
        const auto out=Monitor::run_layers(net.at("layers"),z);
        return out.at(0)+net.value("offset",0.);
    }
    const auto& w=net.at("w");Vec hidden=net.at("bias").get<Vec>();
    if(v.size()!=w.size())throw std::runtime_error("squad feature dimension mismatch");
    for(size_t i=0;i<v.size();++i){
        double x=std::clamp((v[i]-net["mean"][i].get<double>())/net["scale"][i].get<double>(),-4.,4.);
        for(size_t j=0;j<hidden.size();++j)hidden[j]+=x*w[i][j].get<double>();
    }
    double out=net.at("offset");for(size_t j=0;j<hidden.size();++j)out+=std::tanh(hidden[j])*net["out"][j].get<double>();return out;
}
struct FlagController {
    bool active=false,enabled=false;
    int64_t next=0;
    bool block(const std::string& k,const ai::Args& args)const{
        if(!enabled||(k!="rally"&&k!="rally_group"))return false;
        return active||k=="rally_group"||std::any_of(args.begin(),args.end(),[](const auto& kv){return kv.first=="color";});
    }
    template<class Send> void before(int64_t tick,const ai::View& v,const J& model,Send emit){
        enabled=v.dual_rally;
        if(!enabled||tick<next)return;
        next=tick+90;auto a=observe(v);
        if(a.sites.size()<2||score(model["split"],a.context)<=0){
            if(active){
                std::vector<std::string> ids;for(auto& u:a.troops)if(u.blue)ids.push_back(u.id);
                if(!ids.empty())emit({{"type","rally_group"},{"color","red"},{"units",ids}});
                for(auto c:{"blue","red"})emit({{"type","rally"},{"color",c},{"clear",true}});
            }
            active=false;return;
        }
        int r=0,b=-1;double best=-1e100;
        for(int i=0;i<(int)a.sites.size();++i){double y=score(model["red"],a.sites[i].f);if(y>best){best=y;r=i;}}
        best=-1e100;
        for(int i=0;i<(int)a.sites.size();++i)if(i!=r){double y=score(model["blue"],a.blue_input(i,r));if(y>best){best=y;b=i;}}
        auto post=[&](const char* c,int i,const auto& current){
            auto& g=a.sites.at(i);
            if(!current || current->first!=g.x||current->second!=g.y)emit({{"type","rally"},{"color",c},{"x",g.x},{"y",g.y}});
        };
        post("red",r,v.rally_point);post("blue",b,v.blue_rally);
        std::vector<double> logits;for(auto& u:a.troops)logits.push_back(score(model["unit"],a.unit_input(u,r,b)));
        std::vector<bool> blue;for(double n:logits)blue.push_back(n>0.);
        if(std::count(blue.begin(),blue.end(),true)==0)blue[std::max_element(logits.begin(),logits.end())-logits.begin()]=true;
        if(std::count(blue.begin(),blue.end(),false)==0)blue[std::min_element(logits.begin(),logits.end())-logits.begin()]=false;
        std::vector<std::string> tored,toblue;
        for(size_t i=0;i<blue.size();++i)if(a.troops[i].blue!=blue[i])(blue[i]?toblue:tored).push_back(a.troops[i].id);
        if(!tored.empty())emit({{"type","rally_group"},{"color","red"},{"units",tored}});
        if(!toblue.empty())emit({{"type","rally_group"},{"color","blue"},{"units",toblue}});
        active=true;
    }
};
inline std::string dispatch(const Session::AiSend& send,const J& cmd){
    ai::Args args;
    for(const auto& [key,value]:cmd.items()){
        if(key=="type")continue;
        if(value.is_boolean())args.emplace_back(key,value.get<bool>());
        else if(value.is_number())args.emplace_back(key,value.get<double>());
        else if(value.is_string())args.emplace_back(key,value.get<std::string>());
        else if(value.is_array())args.emplace_back(key,value.get<std::vector<std::string>>());
    }
    return send(cmd.at("type").get<std::string>(),args);
}
}
