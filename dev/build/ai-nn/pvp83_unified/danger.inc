// Learned danger map (research build only). Included inside namespace pvz::typed72app::unified.
//
// The danger of standing at (x, y) is predicted from what is visible there, encoded by card
// attributes rather than card ids, so a new card (a laser pea, a future lobber) gets a sensible
// representation from its catalog numbers and behavior:
//   * one row per hostile unit nearby (and the enemy hero): position relative to the unit and to
//     its facing, the card's range / damage / interval / explosion / projectile flags, hp, and
//     whether a visible laser beam covers the point; plus the unit's behavior string, which the
//     trained net maps to an embedding (unknown behaviors fall back to a learned default);
//   * a context row: deathmatch, terrain contact under the hero's body (water, ladder, belt),
//     hero hp, time, crowding.
// The net is a deep set: phi(unit row) summed over units, joined with the context, -> expected
// hero damage over the next HORIZON seconds. Training labels are the hero's real hp losses,
// terrain damage included, logged by DangerLog from research games.
namespace danger {
constexpr int U=34;          // numeric features per unit row (behavior index travels separately)
constexpr int C=12;          // context features
constexpr double HORIZON=2.; // seconds of future damage the label covers (used by the trainer)
constexpr int MAX_UNITS=64;

struct Contact {bool water=false,ladder=false,belt=false;};
using ContactFn=std::function<Contact(double,double)>;
using LaserFn=std::function<std::optional<ai::LaserState>(const std::string&)>;

struct Row {std::array<float,U> f{};std::string behavior;double dist=0;};
struct Sample {std::array<float,C> ctx{};std::vector<Row> rows;};

template<class F> double opt(const F& v){return v.present()&&!v.is_null()?double(v.get()):0.;}
template<class F> double flag(const F& v){return v.present()&&!v.is_null()&&v.get()?1.:0.;}

inline Sample features(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player* foe,double x,double y,
                       const ContactFn& contact,const LaserFn& laser){
    Sample s;const double t=v.tile,W=v.width;
    int near=0,own=0;
    for(const auto& u:v.units){
        if(u.hp<=0.)continue;
        const double rel=std::remainder(x-u.x,W),dy=y-u.y;
        if(u.side==seat){if(!u.mobile&&std::abs(rel)<=3*t&&std::abs(dy)<=1.5*t)++own;continue;}
        // Which units can matter is not decided by the catalog range: the engine's real reach can
        // differ from it (the pepper pult's catalog range is 520 px, yet its lobs hit heroes 25+
        // tiles away and many floors down). Every damage-dealing unit within a wide window is kept,
        // with f[33] marking "beyond its catalog range", and the real reach is learned from data.
        const ai::ColdCard* c=u.card;
        const double cat_range=std::max(c?c->range:0.,c?opt(c->reach):0.);
        const bool armed=c&&(c->damage>0.||opt(c->explosion_damage)>0.);
        const double dist=std::hypot(rel,dy);
        const bool wide=armed&&std::abs(rel)<=40*t&&std::abs(dy)<=20*t;
        if(!wide&&!(std::abs(rel)<=12*t&&std::abs(dy)<=4*t))continue;
        const bool beyond=dist>cat_range+4*t;
        if(std::abs(rel)<=6*t&&std::abs(dy)<=2*t)++near;
        Row r;r.dist=dist-(beyond?0.:1e6);auto& f=r.f;   // units within catalog reach sort first when trimming
        const double face=u.facing<0?-1.:1.;
        const double range=c?c->range:0.,damage=c?c->damage:0.,interval=c?c->interval:0.;
        const bool in_range=range>0.&&std::abs(rel)<=range+.5*t;
        f[0]=float(rel*face/t/10.);f[1]=float(std::abs(rel)/t/10.);f[2]=float(dy/t/4.);f[3]=float(std::abs(dy)/t/4.);
        f[4]=in_range;f[5]=in_range&&rel*face>0.;f[6]=float(range/t/20.);f[7]=float(damage/50.);
        f[8]=float(interval>0.?damage/interval/50.:0.);
        if(c){
            f[9]=float(opt(c->explosion_damage)/100.);f[10]=float(opt(c->explosion_size)/t/3.);f[11]=float(std::log1p(std::max(0.,opt(c->splash))));
            f[12]=float(flag(c->lob));f[13]=float(flag(c->pierce));f[14]=float(flag(c->homing));f[15]=float(flag(c->chain));
            f[16]=float(flag(c->spread));f[17]=float(flag(c->radial));f[18]=float(flag(c->anti_air));
            f[21]=float(c->speed/50.);f[28]=float(std::log1p(std::max(0.,opt(c->burst))));f[29]=float(opt(c->reach)/t/3.);
            f[30]=float(flag(c->death_explosion));f[31]=opt(c->arm_time)>0.?1.f:0.f;
            r.behavior=c->behavior;
        }else r.behavior=u.behavior;
        f[19]=u.mobile;f[20]=u.flying;f[22]=float(u.max_hp>0.?u.hp/u.max_hp:1.);f[23]=float(std::log1p(u.hp)/6.);
        f[24]=u.awake;f[25]=u.mature;f[26]=0.f;f[33]=beyond;
        if(laser){
            if(const auto beam=laser(u.id)){
                f[27]=beam->firing;
                const double lo=std::min(beam->eye_x,beam->target_x),hi=std::max(beam->eye_x,beam->target_x);
                const double bx=beam->eye_x+std::remainder(x-beam->eye_x,W);
                f[32]=beam->firing&&bx>=lo-.5*t&&bx<=hi+.5*t&&std::abs(y-.5*t-beam->eye_y)<=t;
            }
        }
        s.rows.push_back(std::move(r));
    }
    if(foe&&!foe->absent&&foe->hp>0.){
        const double rel=std::remainder(x-foe->x,W),dy=y-foe->y;
        if(std::abs(rel)<=40*t&&std::abs(dy)<=20*t){
            Row r;r.dist=std::hypot(rel,dy);auto& f=r.f;const double face=foe->facing<0?-1.:1.;
            f[0]=float(rel*face/t/10.);f[1]=float(std::abs(rel)/t/10.);f[2]=float(dy/t/4.);f[3]=float(std::abs(dy)/t/4.);
            f[19]=1.f;f[22]=float(foe->max_hp>0.?foe->hp/foe->max_hp:1.);f[23]=float(std::log1p(foe->hp)/6.);f[24]=1.f;f[26]=1.f;
            r.behavior="hero";s.rows.push_back(std::move(r));
        }
    }
    if(int(s.rows.size())>MAX_UNITS){
        std::partial_sort(s.rows.begin(),s.rows.begin()+MAX_UNITS,s.rows.end(),[](const Row& a,const Row& b){return a.dist<b.dist;});
        s.rows.resize(MAX_UNITS);
    }
    const auto k=contact?contact(x,y):Contact{};
    auto& c=s.ctx;
    c[0]=v.deathmatch;c[1]=k.water;c[2]=k.ladder;c[3]=k.belt;c[4]=v.deathmatch&&(k.water||k.ladder||k.belt);
    c[5]=float(me.max_hp>0.?me.hp/me.max_hp:1.);c[6]=float(v.time/600.);c[7]=float(near/10.);c[8]=float(own/5.);
    c[9]=seat==Seat::zombie;
    c[10]=foe?float(std::hypot(std::remainder(foe->x-x,W),foe->y-y)/t/10.):2.f;
    c[11]=foe&&foe->max_hp>0.?float(foe->hp/foe->max_hp):0.f;
    return s;
}

// Binary sample log. Header: "DGR1", int32 U, int32 C. Then per sample, float32:
// t, seat(0 plant / 1 zombie), x, y, cumulative damage taken, hp, max_hp, alive, n,
// C context values, n * (U values + behavior index). The behavior string table is written to
// <path>.behaviors.json when the log closes.
struct DangerLog {
    std::ofstream out;std::string path;std::map<std::string,int> behaviors;
    explicit DangerLog(const std::string& p):out(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>(p.c_str()))),std::ios::binary),path(p){
        if(!out)throw std::runtime_error("PVZ_DANGER_LOG unwritable");
        out.write("DGR1",4);const int32_t dims[2]={U,C};out.write(reinterpret_cast<const char*>(dims),sizeof dims);
    }
    ~DangerLog(){
        out.flush();J table=J::object();for(const auto& [k,i]:behaviors)table[k]=i;
        std::ofstream side(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>((path+".behaviors.json").c_str()))));side<<table.dump();
    }
    std::ofstream pred;
    void prediction(float v){
        if(!pred.is_open())pred.open(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>((path+".pred").c_str()))),std::ios::binary);
        pred.write(reinterpret_cast<const char*>(&v),sizeof v);
    }
    void put(float v){out.write(reinterpret_cast<const char*>(&v),sizeof v);}
    void write(double t,Seat seat,double x,double y,double damage,const ai::Player& me,const Sample& s){
        put(float(t));put(seat==Seat::zombie?1.f:0.f);put(float(x));put(float(y));put(float(damage));
        put(float(me.hp));put(float(me.max_hp));put(me.absent||me.hp<=0.?0.f:1.f);put(float(s.rows.size()));
        for(const float c:s.ctx)put(c);
        for(const auto& r:s.rows){
            for(const float f:r.f)put(f);
            const auto it=behaviors.try_emplace(r.behavior,int(behaviors.size())).first;put(float(it->second));
        }
    }
    static DangerLog* shared(){
        static std::unique_ptr<DangerLog> log=[]{
            const char* p=std::getenv("PVZ_DANGER_LOG");
            return p&&*p?std::make_unique<DangerLog>(p):std::unique_ptr<DangerLog>{};
        }();
        return log.get();
    }
};

// Trained net: {"format":"pvz-danger-v1","phi":[{w,b},{w,b}],"head":[{w,b},{w,b}],
// "embed":{behavior:[..]},"unknown":[..],"ctx_mean","ctx_scale","row_mean","row_scale"}.
struct Net {
    struct Dense {std::vector<std::vector<double>> w;std::vector<double> b;};
    std::vector<Dense> phi,head;std::map<std::string,std::vector<double>> embed;std::vector<double> unknown;
    std::vector<double> row_mean,row_scale,ctx_mean,ctx_scale;
    static Dense dense(const J& j){return {j.at("w").get<std::vector<std::vector<double>>>(),j.at("b").get<std::vector<double>>()};}
    static std::vector<double> apply(const Dense& d,const std::vector<double>& x,bool relu){
        std::vector<double> y=d.b;
        for(size_t i=0;i<x.size();++i){if(x[i]==0.)continue;const auto& row=d.w[i];for(size_t k=0;k<y.size();++k)y[k]+=x[i]*row[k];}
        if(relu)for(auto& v:y)v=std::max(0.,v);
        return y;
    }
    explicit Net(const J& j){
        if(j.at("format")!="pvz-danger-v1")throw std::runtime_error("danger net format");
        for(const auto& l:j.at("phi"))phi.push_back(dense(l));
        for(const auto& l:j.at("head"))head.push_back(dense(l));
        for(const auto& [k,v]:j.at("embed").items())embed[k]=v.get<std::vector<double>>();
        unknown=j.at("unknown").get<std::vector<double>>();
        row_mean=j.at("row_mean").get<std::vector<double>>();row_scale=j.at("row_scale").get<std::vector<double>>();
        ctx_mean=j.at("ctx_mean").get<std::vector<double>>();ctx_scale=j.at("ctx_scale").get<std::vector<double>>();
    }
    // Expected hero damage over the next HORIZON seconds.
    double predict(const Sample& s)const{
        std::vector<double> pool(phi.back().b.size(),0.);
        for(const auto& r:s.rows){
            std::vector<double> x(U);
            for(int i=0;i<U;++i)x[size_t(i)]=std::clamp((r.f[size_t(i)]-row_mean[size_t(i)])/row_scale[size_t(i)],-5.,5.);
            const auto it=embed.find(r.behavior);const auto& e=it==embed.end()?unknown:it->second;
            x.insert(x.end(),e.begin(),e.end());
            for(size_t l=0;l<phi.size();++l)x=apply(phi[l],x,true);
            for(size_t k=0;k<pool.size();++k)pool[k]+=x[k];
        }
        std::vector<double> h=pool;
        for(int i=0;i<C;++i)h.push_back(std::clamp((s.ctx[size_t(i)]-ctx_mean[size_t(i)])/ctx_scale[size_t(i)],-5.,5.));
        for(size_t l=0;l<head.size();++l)h=apply(head[l],h,l+1<head.size());
        const double z=h.at(0);
        return z>20.?z:std::log1p(std::exp(z));
    }
    static const Net* shared(){
        static std::unique_ptr<Net> net=[]{
            const char* p=std::getenv("PVZ_DANGER_NET");
            if(!p||!*p)return std::unique_ptr<Net>{};
            std::ifstream f(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>(p))),std::ios::binary);
            if(!f)throw std::runtime_error("PVZ_DANGER_NET unreadable");
            return std::make_unique<Net>(J::parse(f));
        }();
        return net.get();
    }
};

// Per-seat tracker: accumulates real hp losses every control tick and logs a sample of the
// hero's own position every `every` seconds.
struct DangerTracker {
    double last_hp=-1,damage=0,next=0;
    void step(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player* foe,const ContactFn& contact,const LaserFn& laser,double every=.5){
        if(last_hp>=0&&me.hp<last_hp)damage+=last_hp-me.hp;
        last_hp=me.hp;
        auto* log=DangerLog::shared();
        if(!log||v.time<next)return;
        next=v.time+every;
        const auto s=features(v,seat,me,foe,me.x,me.y,contact,laser);
        log->write(v.time,seat,me.x,me.y,damage,me,s);
        if(const auto* net=Net::shared())log->prediction(float(net->predict(s)));
    }
};

} // namespace danger
