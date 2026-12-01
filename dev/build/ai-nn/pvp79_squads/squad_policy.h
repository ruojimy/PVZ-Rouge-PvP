#pragma once
#include "night_monitor.h"

namespace squad_study {
using namespace branch_study;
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
    const auto& me=*v.player("zombie");const auto& enemy=*v.player("plant");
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
    for(auto [x,y]:coords){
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
    const auto& w=net.at("w");Vec hidden=net.at("bias").get<Vec>();
    if(v.size()!=w.size())throw std::runtime_error("squad feature dimension mismatch");
    for(size_t i=0;i<v.size();++i){
        double x=std::clamp((v[i]-net["mean"][i].get<double>())/net["scale"][i].get<double>(),-4.,4.);
        for(size_t j=0;j<hidden.size();++j)hidden[j]+=x*w[i][j].get<double>();
    }
    double out=net.at("offset");for(size_t j=0;j<hidden.size();++j)out+=std::tanh(hidden[j])*net["out"][j].get<double>();return out;
}
struct Controller {
    bool teacher=false,student=false,active=false,had_command=false;
    int64_t next=0,tick=0;std::optional<Frame> frame;
    J model,rows=J::array(),actions=J::array();int blocked=0,checks=0,splits=0,verified=0;
    explicit Controller(const J& c){
        teacher=c.value("teacher",false);student=c.contains("squad_model");
        if(student){std::ifstream f(c.at("squad_model").get<std::string>());model=J::parse(f);}
    }
    void capture(Session& s){if(!frame && rows.size()<96)frame=observe(s.ai_control_view(Seat::zombie));}
    bool intercept(Session& s,const std::string& k,const ai::Args& args){
        if(k!="rally" && k!="rally_group")return false;
        bool colored=k=="rally_group" || std::any_of(args.begin(),args.end(),[](auto& v){return v.first=="color";});
        if(teacher && colored){capture(s);had_command=true;}
        if(student && (colored||active)){++blocked;return true;}return false;
    }
    void after(Session& s){
        if(!teacher||!frame)return;
        auto& a=*frame;
        if(a.sites.size()>=2){
            auto v=s.ai_control_view(Seat::zombie);
            int r=a.nearest(v.rally_point),b=a.nearest(v.blue_rally);
            bool dual=r>=0 && b>=0 && v.rally_point!=v.blue_rally;
            J row={{"tick",tick},{"ctx",a.context},{"dual",dual},{"command",had_command},{"sites",J::array()},{"units",J::array()}};
            if(dual && r!=b){
                row["red"]=r;row["blue"]=b;
                row["miss"]=std::max(a.distance(a.sites[r].x,a.sites[r].y,v.rally_point->first,v.rally_point->second),
                    a.distance(a.sites[b].x,a.sites[b].y,v.blue_rally->first,v.blue_rally->second));
                for(size_t i=0;i<a.sites.size();++i)row["sites"].push_back({a.sites[i].f,a.blue_input(int(i),r)});
                std::map<std::string,bool> labels;
                for(const auto& u:v.units)if(u.rally_group)labels[u.id]=*u.rally_group=="blue";
                for(auto& u:a.troops)if(labels.count(u.id))row["units"].push_back({a.unit_input(u,r,b),labels[u.id]});
            }
            rows.push_back(std::move(row));
        }
        frame.reset();
    }
    template<class Send> void before(Session& session,Send send){
        tick=session.tick();had_command=false;
        if(tick<next)return;next=tick+90;
        if(teacher){capture(session);return;}
        if(!student)return;
        auto v=session.ai_control_view(Seat::zombie);if(!v.dual_rally)throw std::runtime_error("dual rally disabled");
        auto a=observe(v);++checks;
        auto emit=[&](J cmd){
            auto err=send(cmd);if(!err.empty())throw std::runtime_error("neural rally: "+err);
            if(actions.size()<32)actions.push_back({tick,cmd});
        };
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
        active=true;++splits;
        auto actual=session.ai_control_view(Seat::zombie);auto good=[&](const auto& q,int i){return q && q->first==a.sites[i].x && q->second==a.sites[i].y;};
        if(!good(actual.rally_point,r)||!good(actual.blue_rally,b))throw std::runtime_error("posted flags not visible");
        std::map<std::string,bool> assigned;for(auto& u:actual.units)if(u.rally_group)assigned[u.id]=*u.rally_group=="blue";
        for(size_t i=0;i<blue.size();++i)if(!assigned.count(a.troops[i].id)||assigned.at(a.troops[i].id)!=blue[i])throw std::runtime_error("group assignment not visible");
        ++verified;
    }
};
}

