// Hero movement head of the unified network. Every `period` seconds it scores standing
// positions on the hero's current floor (reachable by walking, no ladders), plus the
// position r22 is heading to. When the best score beats r22's option by `margin`, r22's
// move commands are withheld and the hero walks to the chosen position instead.
struct Mover {
    bool active=false,seeded=false;
    double next=0,target_x=0,seconds=0,last_t=-1,explore_until=-1;
    int r22_dir=0,switches=0,evaluations=0,unsupported=0,explores=0;
    std::mt19937_64 rng;
    danger::ContactFn contact;danger::LaserFn laser;   // set by the session each tick
    int vetoes=0;double danger_avoided=0;
    // cross-floor mode (bundle move.cross): goal node, committed until arrival / abort / timeout
    std::optional<floors::Node> goal;double goal_until=0,progress_at=0,backoff_until=0,arrived_at=-1;
    floors::Node last_node{};bool committed=false,jump_released=true;int last_move=0;
    int cross_routes=0,cross_floor_routes=0,cross_arrivals=0,cross_aborts=0;
    int gate_checks=0,gate_opens=0;
    static bool explore_cross(){static const bool q=[]{const char* p=std::getenv("PVZ_DANGER_EXPLORE_CROSS");return p&&*p=='1';}();return q;}
    // Data collection only: PVZ_DANGER_EXPLORE=q starts, with probability q per evaluation, a
    // 2-second walk to a random reachable spot, so the danger map sees positions r22 avoids.
    static double explore_rate(){static const double q=[]{const char* p=std::getenv("PVZ_DANGER_EXPLORE");return p&&*p?std::atof(p):0.;}();return q;}
    static int floor_row(double y,double tile){return int(std::lround((y+2.)/tile));}
    static bool standable(const ai::View& v,int col,int row){
        if(row<=0||row>=int(v.tiles.size()))return false;
        const int cols=int(v.tiles[0].size());col=((col%cols)+cols)%cols;
        const auto& cell=v.tiles[size_t(row)][size_t(col)];const auto& above=v.tiles[size_t(row-1)][size_t(col)];
        return (cell.solid||cell.water)&&!above.solid;
    }
    Vec features(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player& foe,double x,bool current)const{
        const auto t=threat_at(v,seat,x,me.y);const double tile=v.tile;
        double own=20.,res=20.;
        for(const auto& u:v.units)if(u.hp>0.&&u.side==seat&&!u.mobile)own=std::min(own,std::hypot(std::remainder(u.x-x,v.width),u.y-me.y)/tile);
        const std::string mine(pvz::typed72::seat_name(seat));
        for(const auto& r:v.resources)if(r.side==mine||(r.shared&&*r.shared))res=std::min(res,std::hypot(std::remainder(r.x-x,v.width),r.y-me.y)/tile);
        const double step=std::remainder(x-me.x,v.width)/tile;
        const double align=std::abs(step)<.25?0.:(step>0?1.:-1.)*double(r22_dir);
        return {t.front_row,t.front_near,t.behind,t.lob,t.melee,std::abs(step)/6.,
            std::hypot(std::remainder(foe.x-x,v.width)/tile,(foe.y-me.y)/tile)/10.,own/6.,res/10.,align,double(current),t.crowd/5.,
            std::remainder(x-foe.x,v.width)/tile/10.*(me.facing>=0?1.:-1.)};
    }
    double score(const J& m,const Vec& phi,const Vec& e)const{
        const auto z=normalised(m,phi);double s=0;
        const auto& lin=m.at("lin");for(size_t i=0;i<z.size();++i)s+=lin[i].get<double>()*z[i];
        const auto& A=m.at("A");const auto& B=m.at("B");Vec h=m.at("c").get<Vec>();
        for(size_t i=0;i<z.size();++i)for(size_t k=0;k<h.size();++k)h[k]+=z[i]*A[i][k].get<double>();
        for(size_t j=0;j<e.size();++j)for(size_t k=0;k<h.size();++k)h[k]+=e[j]*B[j][k].get<double>();
        const auto& out=m.at("v");for(size_t k=0;k<h.size();++k)s+=out[k].get<double>()*std::tanh(h[k]);
        return s;
    }
    // Position terms mixed into the danger cost (weights trained by ES): foe distance, nearest own
    // static unit, nearest collectable resource, rows below the current floor, side of the foe.
    std::array<double,5> mix_terms(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player& foe,double x,double y)const{
        const double tile=v.tile;double own=20.,res=20.;
        for(const auto& u:v.units)if(u.hp>0.&&u.side==seat&&!u.mobile)own=std::min(own,std::hypot(std::remainder(u.x-x,v.width),u.y-y)/tile);
        const std::string mine(pvz::typed72::seat_name(seat));
        for(const auto& r:v.resources)if(r.side==mine||(r.shared&&*r.shared))res=std::min(res,std::hypot(std::remainder(r.x-x,v.width),r.y-y)/tile);
        return {std::hypot(std::remainder(foe.x-x,v.width)/tile,(foe.y-y)/tile)/10.,own/6.,res/10.,(y-me.y)/tile/5.,
                std::remainder(x-foe.x,v.width)/tile/10.*(me.facing>=0?1.:-1.)};
    }
    template<class Send> bool cross_step(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player& foe,const J& m,Send send){
        const double t=v.time,tile=v.tile;
        const auto at=floors::locate(v,me.x,me.y);
        // keep or drop the committed goal
        if(committed&&goal){
            if(at&&(at->c!=last_node.c||at->r!=last_node.r)){last_node=*at;progress_at=t;}
            const bool there=at&&at->r==goal->r&&std::abs(std::remainder(target_x-me.x,v.width))<=.25*tile;
            if(there&&arrived_at<0){arrived_at=t;++cross_arrivals;}
            if(t>goal_until||t-progress_at>2.5||(arrived_at>=0&&t-arrived_at>1.)){
                if(arrived_at<0){++cross_aborts;backoff_until=t+3.;}
                committed=false;goal.reset();active=false;
            }
        }
        if(t>=next&&!committed){
            next=t+m.at("period").get<double>();
            active=false;goal.reset();
            if(!at){++unsupported;return false;}
            ++evaluations;
            const auto& cz=m.at("cross");
            const double reach=cz.value("reach",8.);
            const auto pl=floors::plan(v,*at,int(cz.value("radius",10.)));
            struct Cand{floors::Node n;double x,y,path;};
            std::vector<Cand> cands;
            for(int j=0;j<int(pl.cost.size());++j){
                const double pc=pl.cost[size_t(j)];if(pc>reach)continue;
                const floors::Node n{pl.c0+j%pl.span,j/pl.span};
                if(!floors::standing(v,n.c,n.r))continue;
                const bool here=n.c==at->c&&n.r==at->r;
                cands.push_back({n,here?me.x:(double(n.c)+.5)*tile,here?me.y:floors::y_of(n.r,tile),pc});
            }
            if(cands.empty())return false;
            const Cand* pick=nullptr;bool explored=false;
            if(explore_rate()>0.&&(explore_cross()||!cz.value("decide",true))){
                if(std::uniform_real_distribution<double>(0.,1.)(rng)<explore_rate()){
                    pick=&cands[size_t(std::uniform_int_distribution<size_t>(0,cands.size()-1)(rng))];++explores;explored=true;
                }
            }
            if(!pick&&cz.value("decide",true)&&t>=backoff_until){
                const auto* net=danger::Net::shared();
                const auto w=cz.value("w",std::vector<double>(5,0.));
                const double travel=std::max(0.,cz.value("travel",.02)),threshold=cz.value("threshold",.15),climb=std::max(0.,cz.value("climb",.0));
                auto cost=[&](double x,double y,double path,int rows){
                    const double d=net?net->predict(danger::features(v,seat,me,&foe,x,y,contact,laser)):0.;
                    const auto g=mix_terms(v,seat,me,foe,x,y);double c=d+travel*path+climb*std::abs(rows);
                    for(size_t i=0;i<g.size()&&i<w.size();++i)c+=w[i]*g[i];
                    return c;
                };
                const double r22x=me.x+double(r22_dir)*tile;
                const double r22_cost=cost(r22x,me.y,std::abs(double(r22_dir)),0);
                // optional floor gate: leave the current floor only when the danger here exceeds it
                bool floors_open=true;
                if(cz.contains("floor_gate")){++gate_checks;
                    const double here=net?net->predict(danger::features(v,seat,me,&foe,me.x,me.y,contact,laser)):0.;
                    floors_open=here>cz.at("floor_gate").get<double>();if(floors_open)++gate_opens;}
                double best=1e100;
                for(const auto& k:cands){if(!floors_open&&k.n.r!=at->r)continue;
                    const double c=cost(k.x,k.y,k.path,k.n.r-at->r);if(c<best){best=c;pick=&k;}}
                if(pick&&r22_cost-best>threshold){++vetoes;danger_avoided+=r22_cost-best;}
                else pick=nullptr;
            }
            if(pick){
                if(!active||std::abs(std::remainder(pick->x-target_x,v.width))>.5*tile)++switches;
                active=true;target_x=pick->x;goal=pick->n;++cross_routes;
                if(pick->n.r!=at->r||explored){
                    if(pick->n.r!=at->r)++cross_floor_routes;committed=true;arrived_at=-1;progress_at=t;last_node=*at;
                    goal_until=t+4.+.8*pick->path;
                }
            }
        }
        if(!active||!goal)return false;
        // execute: next edge of a freshly planned path
        int move=0;bool jump=false,edge=false;
        if(!at){const double off=std::remainder(target_x-me.x,v.width);move=std::abs(off)<=.3*tile?0:(off>0?1:-1);}
        else if(at->r==goal->r&&(at->c==goal->c||std::abs(std::remainder(target_x-me.x,v.width))<=1.5*tile)){
            const double off=std::remainder(target_x-me.x,v.width);move=std::abs(off)<=.2*tile?0:(off>0?1:-1);
        }else{
            const auto pl=floors::plan(v,*at,int(m.at("cross").value("radius",10.)));
            const auto st=floors::first_step(pl,*at,*goal);
            if(!st){
                if(committed){++cross_aborts;backoff_until=t+3.;}
                committed=false;goal.reset();active=false;return false;
            }
            const auto [nx,climb]=*st;
            const double cx=(double(nx.c)+.5)*tile,dx=std::remainder(cx-me.x,v.width);
            if(climb){
                const bool up=nx.r<at->r;
                if(std::abs(dx)>.23*tile){move=dx>0?1:-1;jump=up&&floors::on_ladder(v,at->c,at->r)&&!floors::standing(v,at->c,at->r);}
                else{move=0;jump=up;}
            }else{
                move=std::abs(dx)<=.1*tile&&nx.c==at->c?0:(dx>0?1:-1);
                if(nx.r<at->r){jump=jump_released;edge=jump;jump_released=!jump;}else jump_released=true;
            }
        }
        last_move=move;
        if(static const char* tp=std::getenv("PVZ_CROSS_TRACE");tp&&*tp){
            static std::ofstream tr(std::filesystem::path(std::u8string(reinterpret_cast<const char8_t*>(tp))),std::ios::app);
            static bool dumped=false;
            if(!dumped){dumped=true;
                for(size_t r=0;r<v.tiles.size();++r){std::string line;for(const auto& cell:v.tiles[r])line+=cell.ladder?(cell.solid?'H':'L'):cell.water?'~':cell.solid?'#':(cell.kind.find("梯")!=std::string::npos?'l':'.');tr<<"MAP "<<r<<" "<<line<<std::endl;}}
            tr<<"T "<<t<<" "<<int(seat==Seat::zombie)<<" "<<me.x/tile<<" "<<me.y/tile<<" at "<<(at?at->c:-99)<<","<<(at?at->r:-99)
              <<" goal "<<goal->c<<","<<goal->r<<" tx "<<target_x/tile<<" mv "<<move<<" j "<<jump<<" c "<<committed<<std::endl;
        }
        (void)send(J{{"type","move"},{"move",move},{"jump",jump},{"edge",edge}});
        return true;
    }
    // Returns true while the head owns movement this tick.
    template<class Send> bool step(const ai::View& v,Seat seat,const ai::Player& me,const ai::Player& foe,const J& net,bool busy,Send send){
        const double t=v.time;
        if(last_t>=0&&active)seconds+=t-last_t;
        last_t=t;
        const auto& m=net.at("move");
        if(busy||me.absent||me.hp<=0.){active=false;goal.reset();committed=false;return false;}
        if(m.contains("cross"))return cross_step(v,seat,me,foe,m,send);
        if(t>=next){
            next=t+m.at("period").get<double>();
            const double tile=v.tile;const int col=int(std::floor(me.x/tile));
            int row=floor_row(me.y,tile);
            if(!standable(v,col,row)){
                if(standable(v,col,row+1))++row;else if(standable(v,col,row-1))--row;
                else{++unsupported;active=false;return false;}
            }
            ++evaluations;
            const auto e=trunk(net.at("trunk"),globals(v,seat,me,foe,r22_dir).g);
            const double here=me.x;
            const double r22x=here+double(r22_dir)*tile;
            double best=-1e100,best_x=here,r22_score=-1e100;
            const int reach=int(m.at("reach").get<double>());
            std::vector<std::pair<double,bool>> spots;
            for(int dir:{-1,1}){
                for(int k=0;k<=reach;++k){
                    if(dir>0&&k==0)continue;
                    const int c=col+dir*k;
                    if(!standable(v,c,row))break;
                    spots.emplace_back(k==0?here:(double(c)+.5)*tile,k==0);
                }
            }
            if(explore_rate()>0.){
                if(t<explore_until){active=true;goto walk;}
                if(spots.size()>1&&std::uniform_real_distribution<double>(0.,1.)(rng)<explore_rate()){
                    target_x=spots[size_t(std::uniform_int_distribution<size_t>(0,spots.size()-1)(rng))].first;
                    explore_until=t+2.;active=true;++explores;goto walk;
                }
            }
            for(const auto& [x,current]:spots){
                const double s=score(m,features(v,seat,me,foe,x,current),e);
                if(s>best){best=s;best_x=x;}
                if(std::abs(std::remainder(x-r22x,v.width))<=.5*tile)r22_score=std::max(r22_score,s);
            }
            if(r22_score<-1e99)r22_score=score(m,features(v,seat,me,foe,here,true),e);
            bool take=best-r22_score>m.at("margin").get<double>();
            // Danger veto: r22 keeps control unless the learned danger map predicts that the spot
            // it is heading to costs `threshold` more hp over the next 2 s than a reachable spot
            // (each tile of walking charged `travel`).
            if(!take&&m.contains("danger")&&danger::Net::shared()){
                const auto& dz=m.at("danger");const double threshold=dz.at("threshold").get<double>(),travel=dz.at("travel").get<double>();
                const auto* net=danger::Net::shared();
                double r22_danger=-1,best_cost=1e100,best_spot=here;
                for(const auto& [x,current]:spots){
                    const double d=net->predict(danger::features(v,seat,me,&foe,x,me.y,contact,laser));
                    if(std::abs(std::remainder(x-r22x,v.width))<=.5*tile||(r22_danger<0&&current&&r22_dir==0))r22_danger=std::max(r22_danger,d);
                    const double cost=d+travel*std::abs(std::remainder(x-here,v.width))/tile;
                    if(cost<best_cost){best_cost=cost;best_spot=x;}
                }
                if(r22_danger<0)r22_danger=net->predict(danger::features(v,seat,me,&foe,here,me.y,contact,laser));
                if(r22_danger-best_cost>threshold){take=true;best_x=best_spot;++vetoes;danger_avoided+=r22_danger-best_cost;}
            }
            if(take&&(!active||std::abs(std::remainder(best_x-target_x,v.width))>.5*tile))++switches;
            active=take;target_x=best_x;
        }
        walk:
        if(!active)return false;
        const double offset=std::remainder(target_x-me.x,v.width);
        const int move=std::abs(offset)<=.2*v.tile?0:(offset>0?1:-1);
        (void)send(J{{"type","move"},{"move",move},{"jump",false},{"edge",false}});
        return true;
    }
};
