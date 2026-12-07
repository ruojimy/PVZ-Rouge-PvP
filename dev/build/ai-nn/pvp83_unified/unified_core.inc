// Unified per-seat battle network (research build only).
// One network per side: a shared trunk over the global state feeds every head
// (event choice, zombie squad flags, hero movement). Cross weights start at zero,
// so a converted v1 bundle plays exactly like the shipped seat policy until training
// moves them. Included inside namespace pvz::typed72app::unified.

inline const J& bundle(){
    static const J b=[]{
        const char* p=std::getenv("PVZ_UNIFIED_POLICY");
        if(!p||!*p)return J{};
        std::ifstream f(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>(p))),std::ios::binary);
        if(!f)throw std::runtime_error("PVZ_UNIFIED_POLICY unreadable");
        J j=J::parse(f);
        if(j.at("format")!="pvz-seat-policy-v2")throw std::runtime_error("unified bundle format");
        return j;
    }();
    return b;
}
inline bool enabled(){return !bundle().is_null();}

using Vec=std::vector<double>;
inline Vec normalised(const J& net,const Vec& x){
    Vec z(x.size());
    for(size_t i=0;i<x.size();++i)z[i]=std::clamp((x[i]-net.at("mean").at(i).get<double>())/net.at("scale").at(i).get<double>(),-4.,4.);
    return z;
}
// Trunk embedding e = tanh(W z + b).
inline Vec trunk(const J& net,const Vec& g){
    const auto z=normalised(net,g);const auto& w=net.at("w");
    if(w.size()!=z.size())throw std::runtime_error("trunk dimension mismatch");
    Vec e=net.at("b").get<Vec>();
    for(size_t i=0;i<z.size();++i)for(size_t j=0;j<e.size();++j)e[j]+=z[i]*w[i][j].get<double>();
    for(auto& n:e)n=std::tanh(n);
    return e;
}
// Bilinear cross term e^T C z (C is E x n). With z empty, C is E x 1 and acts on e alone.
inline double cross(const J& c,const Vec& e,const Vec& z){
    double out=0;
    for(size_t j=0;j<e.size();++j){
        const auto& row=c.at(j);
        if(z.empty())out+=e[j]*row.at(0).get<double>();
        else for(size_t i=0;i<z.size();++i)out+=e[j]*row.at(i).get<double>()*z[i];
    }
    return out;
}

// ---------------------------------------------------------------- threat features
struct Threat {double front_row=0,front_near=0,behind=0,lob=0,melee=0,crowd=0;};
inline Threat threat_at(const ai::View& v,Seat seat,double x,double y){
    Threat t;const double tile=v.tile;
    for(const auto& u:v.units){
        if(u.hp<=0.||u.side==seat)continue;
        const double ddx=std::remainder(x-u.x,v.width),dy=std::abs(y-u.y)/tile;
        const double dist=std::hypot(ddx/tile,dy);
        if(dist<3.)t.crowd+=1.;
        if(u.mobile&&dist<2.)t.melee+=std::max(0.,1.-dist/2.);
        if(!u.card)continue;
        const double damage=u.card->damage,range=u.card->range;
        if(damage<=0.||range<=0.)continue;
        const double dps=damage/std::max(.25,u.card->interval)/20.;
        const double toward=ddx*(u.facing>=0?1.:-1.);
        const bool lob=u.card->lob.present()&&!u.card->lob.is_null()&&u.card->lob.get();
        if(0<=toward&&toward<range){
            if(dy<1.)t.front_row+=dps;else if(dy<2.5)t.front_near+=dps;
            if(lob&&dy<2.5)t.lob+=dps;
        }else if(toward<0&&toward>-2*tile&&dy<1.)t.behind+=dps;
    }
    return t;
}

struct Globals {Vec g;Threat here;};
inline Globals globals(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player& foe,int r22_dir){
    double nearest=30.,own=0,enemy=0,econ=0,pressure=0,graves=0;
    for(const auto& u:v.units)if(u.hp>0.){
        if(u.side==seat){++own;if(u.card&&u.card->producer)++econ;if(u.behavior=="grave")++graves;}
        else{++enemy;const double d=std::hypot(std::remainder(u.x-me.x,v.width),me.y-u.y)/v.tile;nearest=std::min(nearest,d);pressure+=std::exp(-d/4.);}
    }
    Globals out;out.here=threat_at(v,seat,me.x,me.y);const auto& h=out.here;
    out.g={v.time/300.,me.hp/std::max(1.,me.max_hp),foe.hp/std::max(1.,foe.max_hp),me.resource/250.,foe.resource/250.,
        std::abs(std::remainder(foe.x-me.x,v.width))/v.tile/20.,nearest/15.,pressure/3.,own/10.,enemy/10.,econ/5.,graves/5.,
        h.front_row,h.front_near,h.behind,h.lob,h.melee,h.crowd/5.,double(r22_dir),double(me.grounded)};
    for(auto& n:out.g)n=std::clamp(n,-3.,3.);
    return out;
}
inline constexpr size_t GLOBALS=20,MOVE_FEATURES=13;
