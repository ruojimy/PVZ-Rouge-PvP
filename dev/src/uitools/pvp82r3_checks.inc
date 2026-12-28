// PvP82 r3 targeted regression (12-07 balance round). Included by pvp76r3_audit.cpp.
namespace pvp82r3 {
ZombieRef spawn_zombie(Fixture& f,const std::string& name,const std::string& seat,double x,double y,double facing=-1.){
    // Units are registered to a team; the seat field names the player (as in a real 2v2 match).
    auto& m=*f.match;auto id=m.spawn_unit("zombie:"+name,"zombie",x,y,facing,false);
    expect(bool(id),"zombie spawn "+name+" for "+seat);auto z=std::get<ZombieRef>(m.battle.native_objects.get(*id).value());
    z->source.seat=parse_seat(seat);
    z->native.entry.set(500.);z->body.motion.get()={x,y,0.,0.};return z;
}
PlantRef spawn_plant(Fixture& f,const std::string& name,const std::string& seat,double x,double y=960.){
    auto& m=*f.match;auto id=m.spawn_unit("plant:"+name,"plant",x,y,1.,false);
    expect(bool(id),"plant spawn "+name+" for "+seat);auto p=std::get<PlantRef>(m.battle.native_objects.get(*id).value());
    p->source.seat=parse_seat(seat);return p;
}
J duo(J plants,J zombies){J d=decks(plants,zombies);d["plant2"]=d["plant"];d["zombie2"]=d["zombie"];return d;}
double ui(const std::string& key,const std::string& field,std::vector<std::string> secrets={}){
    V list=V::list();for(const auto& s:secrets)list.append(V(s));
    return rd(pm_catalog::f_actual_card(Args{V(key),list}),V(field)).num();
}
}

J pvp82r3_checks(){
    J rows=J::array();
    // 费用与冷却：类型化内核与界面卡牌同值。
    rows.push_back(scenario("82r3.catalog_values",[](){
        Fixture f(decks({"plant:豌豆射手"},{"zombie:脑光墓碑"}));auto& m=*f.match;J out=J::object();
        for(const auto& [key,price]:std::map<std::string,double>{{"plant:玉米加农炮",300},{"plant:向日葵",60},{"zombie:伴舞僵尸",60},{"zombie:撑杆跳僵尸",40},{"zombie:海豚僵尸",25}}){
            near(m.catalog.resolve(key,{}).cost,price,key+" cost");near(pvp82r3::ui(key,"cost"),price,key+" UI cost");out[key]=price;
        }
        for(const auto& [key,seconds]:std::map<std::string,double>{{"zombie:雪人僵尸",48},{"zombie:死神僵尸",40}}){
            near(m.catalog.resolve(key,{}).cooldown,seconds,key+" cooldown");near(pvp82r3::ui(key,"cooldown"),seconds,key+" UI cooldown");
        }
        const std::vector<std::string> head={"zsecret:斩首行动"};
        near(m.catalog.resolve("zombie:雪人僵尸",head).cooldown,36.,"斩首行动 snowman cooldown");
        near(pvp82r3::ui("zombie:雪人僵尸","cooldown",head),36.,"斩首行动 snowman UI cooldown");
        const std::vector<std::string> blue={"secret:蓝火"},mine={"secret:地雷"};
        near(m.catalog.resolve("plant:火炬树桩",blue).hp.get(),72.,"blue stump card hp");
        near(pvp82r3::ui("plant:火炬树桩","hp",{"secret:蓝火"}),72.,"blue stump UI hp");
        near(m.catalog.resolve("plant:土豆地雷",mine).hp.get(),12.,"mine card hp");
        near(pvp82r3::ui("plant:土豆地雷","hp",{"secret:地雷"}),12.,"mine UI hp");
        near(m.catalog.resolve("plant:原始土豆地雷",mine).hp.get(),24.,"original mine card hp");
        near(pvp82r3::ui("plant:原始土豆地雷","hp",mine),24.,"original mine UI hp");
        near(pvp82r3::ui("plant:原始土豆地雷","hp",{"secret:地雷","secret:硬化"}),30.,"hardened original mine UI hp");
        // 图鉴只写现值：忧郁菇详细版写 1 伤害。
        const auto gloom=py_str(pm_catalog::f_describe(Args({V("plant:忧郁蘑菇")},{{SY("detailed"),V(true)}})));
        expect(gloom.find("造成 1 伤害")!=std::string::npos,"gloom almanac value: "+gloom);
        const auto reaper=py_str(rd(pm_catalog::f_actual_card(Args{V("zombie:死神僵尸"),V::list()}),V("description")));
        expect(reaper.find("125脑光")!=std::string::npos&&reaper.find("150脑光")==std::string::npos,"reaper almanac cost");
        out["snowman_cooldown_with_secret"]=36;out["blue_stump_hp"]=72;out["mine_hp"]=12;
        return out;
    }));
    // 种下后的实际生命：蓝火树桩 72、地雷翻倍，硬化照常叠加。
    rows.push_back(scenario("82r3.spawn_health",[](){
        J out=J::object();
        for(bool hard:{false,true}){
            J plants={"plant:火炬树桩","plant:土豆地雷","plant:原始土豆地雷","secret:蓝火","secret:地雷"};if(hard)plants.push_back("secret:硬化");
            Fixture f(decks(plants,{"zombie:脑光墓碑"}));auto& m=*f.match;
            const double factor=hard?m.catalog.data().hardening_hp_factor:1.;
            auto stump=f.plant("火炬树桩",1512.);near(stump->max_hp.get(),72.*factor,"blue stump hp");
            auto mine=f.plant("土豆地雷",1608.);near(mine->max_hp.get(),hard?18.:12.,"mine hp");
            auto old=f.plant("原始土豆地雷",1704.);near(old->max_hp.get(),hard?30.:24.,"original mine hp");
            out[hard?"hardened":"plain"]={{"stump",stump->max_hp.get()},{"mine",mine->max_hp.get()},{"original_mine",old->max_hp.get()}};
        }
        Fixture f(decks({"plant:火炬树桩"},{"zombie:脑光墓碑"}));auto stump=f.plant("火炬树桩",1512.);
        expect(stump->max_hp.get()!=72.,"plain torch keeps its own hp");out["plain_torch"]=stump->max_hp.get();
        return out;
    }));
    // 斩首行动：雪人僵尸生命翻倍、移速 +25%。
    rows.push_back(scenario("82r3.headhunt_snowman",[](){
        double speeds[2]={0.,0.},hps[2]={0.,0.};
        for(int with=0;with<2;++with){
            Fixture f(decks({"plant:豌豆射手"},{"zombie:雪人僵尸","zombie:脑光墓碑",with?"zsecret:斩首行动":"zsecret:加急"}));
            auto z=f.zombie("雪人僵尸");speeds[with]=z->native.move_speed.or_missing(0.);hps[with]=z->body.hp;
        }
        expect(speeds[0]>0.,"snowman base speed");
        near(speeds[1]/speeds[0],1.25,"snowman speed with 斩首行动");near(hps[1]/hps[0],2.,"snowman hp with 斩首行动");
        return J{{"speed_ratio",speeds[1]/speeds[0]},{"hp_ratio",hps[1]/hps[0]}};
    }));
    // 龙蒺藜吞巨人：三种巨人可吞，吞后咀嚼 7000（大嘴花时长）；普通僵尸仍为 1400；大嘴花不吞巨人。
    rows.push_back(scenario("82r3.caltrop_giants",[](){
        J out=J::array();
        for(const std::string name:{"巨人僵尸","红眼巨人","角斗士巨人","普通僵尸"})for(bool caltrop:{true,false}){
            J plants={"plant:大嘴花"};if(caltrop)plants.push_back("secret:龙蒺藜");
            Fixture f(decks(plants,{"zombie:脑光墓碑","zombie:"+name}));
            auto p=f.plant("大嘴花",1512.);expect(p->kind==(caltrop?"龙蒺藜":"大嘴花"),"chomper form");
            auto z=f.zombie(name,(p->cell.x+1.5)*f.tile(),-1.,(p->cell.y+1.)*f.tile());
            z->body.butter.set(100000.);const double start=z->body.hp;
            double longest=0.;
            for(int i=0;i<600&&z->body.hp>0.;++i){f.run(1);longest=std::max(longest,p->eating.or_missing(0.));}
            for(int i=0;i<3;++i){f.run(1);longest=std::max(longest,p->eating.or_missing(0.));}
            const bool giant=name!="普通僵尸",eaten=z->body.hp<=0.;
            expect(eaten==(caltrop||!giant),name+(caltrop?" by caltrop":" by chomper")+" eaten="+std::to_string(eaten));
            if(eaten){
                const double want=caltrop&&!giant?1400.:7000.;
                expect(longest<=want&&longest>want-5.,name+" chew "+std::to_string(longest));
            }
            out.push_back({{"zombie",name},{"caltrop",caltrop},{"eaten",eaten},{"start_hp",start},{"chew",longest}});
        }
        return J{{"cases",out}};
    }));
    // 黄油秘籍：僵尸被黄油定住的时间 +50%；与不可撼动的减半相乘。
    rows.push_back(scenario("82r3.butter_duration",[](){
        J out=J::array();
        for(bool giant:{false,true})for(bool secret:{false,true}){
            J plants={"plant:玉米投手"};if(secret)plants.push_back("secret:黄油");
            J zombies={"zombie:脑光墓碑",giant?"zombie:巨人僵尸":"zombie:普通僵尸"};if(giant)zombies.push_back("zsecret:不可撼动");
            Fixture f(decks(plants,zombies));
            auto p=f.plant("玉米投手",1512.);
            auto z=f.zombie(giant?"巨人僵尸":"普通僵尸",(p->cell.x+5.5)*f.tile(),-1.,(p->cell.y+1.)*f.tile());
            z->body.hp=1e6;
            double best=0.;int hits=0;double last=0.;
            for(int i=0;i<40000&&hits<3;++i){
                f.run(1);const double now=z->body.butter.or_missing(0.);
                // Measure fresh applications only: 不可撼动 halves the added part of a re-butter.
                if(now>last+1.&&last<=0.){
                    // One fixture step spends several butter units: recover the applied value from two reads.
                    ++hits;f.run(1);const double a=z->body.butter.or_missing(0.);f.run(1);const double b=z->body.butter.or_missing(0.);
                    best=std::max(best,a+(a-b));last=b;continue;
                }
                last=now;
            }
            expect(hits>0,"no butter landed");
            const double want=(secret?2250.:1500.)*(giant?.5:1.);
            expect(std::abs(best-want)<=15.,std::string(giant?"giant":"zombie")+(secret?" with":" without")+" secret butter "+std::to_string(best));
            out.push_back({{"giant",giant},{"secret",secret},{"butter",best},{"hits",hits}});
        }
        return J{{"cases",out}};
    }));
    // 2v2 稻草人：两名僵尸玩家的稻草人都生效，两名植物玩家的植物都受影响。
    rows.push_back(scenario("82r3.scarecrow_duo",[](){
        J out=J::array();
        for(const std::string zs:{"zombie","zombie2"})for(const std::string ps:{"plant","plant2"}){
            Fixture f(pvp82r3::duo({"plant:豌豆射手"},{"zombie:稻草人","zombie:脑光墓碑"}),{{"mode","duo"}});auto& m=*f.match;
            auto p=pvp82r3::spawn_plant(f,"豌豆射手",ps,1512.);
            pvp82r3::spawn_zombie(f,"稻草人",zs,(p->cell.x+2.5)*f.tile(),(p->cell.y+1.)*f.tile());
            m.garden.before_plants({});
            const double factor=p->aura_factor.or_missing(1.);
            near(factor,1.15,zs+" scarecrow slows "+ps);
            out.push_back({{"scarecrow",zs},{"plant",ps},{"factor",factor}});
        }
        return J{{"cases",out}};
    }));
    // 立棍：按阵营判敌我（2v2 第二名僵尸玩家不伤队友和己方戴夫）；魅惑秘籍让被魅惑僵尸受砸击减半。
    rows.push_back(scenario("82r3.pole_smash_sides",[](){
        J out=J::object();
        {
            Fixture f(pvp82r3::duo({"plant:豌豆射手"},{"zombie:撑杆跳僵尸","zombie:普通僵尸","zombie:脑光墓碑","zsecret:立棍！小子"}),{{"mode","duo"},{"durable_heroes",false}});auto& m=*f.match;
            m.zruntime.present={Seat::plant,Seat::zombie,Seat::plant2,Seat::zombie2};
            auto p=pvp82r3::spawn_plant(f,"豌豆射手","plant",1512.);const double y=(p->cell.y+1.)*f.tile(),x=(p->cell.x+1.5)*f.tile();
            auto pole=pvp82r3::spawn_zombie(f,"撑杆跳僵尸","zombie2",x,y);
            auto mate=pvp82r3::spawn_zombie(f,"普通僵尸","zombie",x-f.tile(),y);mate->body.hp=1000.;mate->body.armor_hp=0.;
            for(const auto seat:{Seat::plant,Seat::zombie,Seat::zombie2}){f.hero_at(seat,x-f.tile()*.8,y);}
            auto hp=[&](Seat s){return m.world.hero(s).frame.hp.get();};
            const double plant_dave=hp(Seat::plant),z1=hp(Seat::zombie),z2=hp(Seat::zombie2),plant_hp=p->hp.get();
            pole->registration.secret_pole.set(true);pole->body.hand="";m.zruntime.step(.01);
            near(mate->body.hp,1000.,"teammate zombie spared");
            near(hp(Seat::zombie),z1,"zombie Dave spared");near(hp(Seat::zombie2),z2,"own Dave spared");
            expect(hp(Seat::plant)<plant_dave,"plant Dave hit");expect(p->hp.get()<plant_hp,"plant hit");
            out["duo"]={{"plant_dave_loss",plant_dave-hp(Seat::plant)},{"plant_loss",plant_hp-p->hp.get()}};
        }
        for(bool charm:{false,true})for(bool outgoing:{false,true}){
            J plants={"plant:魅惑菇"};if(charm)plants.push_back("secret:魅惑");
            Fixture f(decks(plants,{"zombie:撑杆跳僵尸","zombie:普通僵尸","zombie:脑光墓碑","zsecret:立棍！小子"}));auto& m=*f.match;
            m.zruntime.present={Seat::plant,Seat::zombie};
            auto pole=f.zombie("撑杆跳僵尸",1700.);auto victim=f.zombie("普通僵尸",1700.-f.tile());
            victim->body.hp=1000.;victim->body.armor_hp=0.;
            if(outgoing)pole->source.charmed.set(350.);else victim->source.charmed.set(350.);
            for(const auto seat:{Seat::plant,Seat::zombie})f.hero_at(seat,600.);
            pole->registration.secret_pole.set(true);pole->body.hand="";m.zruntime.step(.01);
            const double loss=1000.-victim->body.hp,want=charm&&!outgoing?20.:40.;
            near(loss,want,std::string(outgoing?"charmed pole":"pole on charmed")+(charm?" with 魅惑":""));
            out[std::string(outgoing?"out":"in")+(charm?"_charm":"")]=loss;
        }
        return out;
    }));
    // 踩踏：魅惑秘籍让被魅惑僵尸受蹦蹦/黑蹦蹦踩踏减半，被魅惑的蹦蹦踩人仍为全额。
    rows.push_back(scenario("82r3.charm_stomp",[](){
        J out=J::object();
        for(const std::string name:{"蹦蹦僵尸","黑蹦蹦僵尸"})for(bool charm:{false,true})for(bool outgoing:{false,true}){
            J plants={"plant:魅惑菇"};if(charm)plants.push_back("secret:魅惑");
            Fixture f(decks(plants,{"zombie:脑光墓碑","zombie:"+name}));auto& m=*f.match;
            auto z=f.zombie(name,2064.),v=f.zombie("普通僵尸",2064.);v->body.hp=1000.;v->body.armor_hp=0.;
            if(outgoing)z->source.charmed.set(350.);else v->source.charmed.set(350.);
            ZombieMotionFrame land;land.index=size_t(m.chain.zombie_index(z));land.collision=1;
            land.cell=player_flood_seed({2064.,960.},f.tile());land.can_bite=false;
            HeroContext scope(m.world,{outgoing?Seat::zombie:Seat::plant,outgoing?Seat::plant:Seat::zombie,CombatPhase::zombies,source_ref(z),{}});
            m.zombies.finish(land);
            const double base=name=="黑蹦蹦僵尸"?30.:10.,want=charm&&!outgoing?base/2.:base;
            near(1000.-v->body.hp,want,name+(outgoing?" charmed stomp":" stomp on charmed")+(charm?" with 魅惑":""));
            out[name+(outgoing?"/out":"/in")+(charm?"/charm":"")]=1000.-v->body.hp;
        }
        return out;
    }));
    // 正午：有植物 x0.75，无植物与原有加快合计 x0.5（含首次掉落）。
    rows.push_back(scenario("82r3.noon_sky",[](){
        J out=J::array();
        for(bool large:{false,true}){
            J extra=J::object();if(large)extra={{"fixture_flat",false},{"team_map","ea66000000000000000000000000000a"}};
            Fixture f(decks({"plant:坚果","secret:正午"},{"zombie:脑光墓碑"}),extra);auto& m=*f.match;auto& sky=m.economy_state;
            sky.night=false;sky.rain=false;expect(m.economy_rules.noon,"noon rule installed");
            const double full=large?6.:8.;near(sky.sky_interval,full*.75,"noon interval with plants");
            auto tick=[&](double dt){m.economy.advance(m.present,dt,m.economy_rules);};
            const auto count=sky.sky_drop_index;sky.sky_progress=0.;
            tick(full*.5-.001);expect(count==sky.sky_drop_index,"empty noon early");
            tick(.001);expect(count+1==sky.sky_drop_index,"empty noon late");
            out.push_back({{"large",large},{"with_plant",full*.75},{"empty",full*.5}});
        }
        return J{{"intervals",out}};
    }));
    return rows;
}
