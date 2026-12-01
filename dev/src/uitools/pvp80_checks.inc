J pvp80_checks(){
    J rows=J::array();
    rows.push_back(scenario("80.catalog",[](){
        Fixture f(decks({"plant:芦笋战机"},{"zombie:普通僵尸","zombie:脑光墓碑"}));auto& m=*f.match;
        std::map<std::string,double> prices={{"plant:大蒜",75},{"plant:毁灭菇",75},{"plant:弹簧草",50},{"plant:忧郁蘑菇",125},{"plant:甜椒投手",175},
            {"plant:豌豆迫击炮",200},{"plant:西瓜投手",250},{"plant:杨桃",275},{"plant:冰瓜投手",300},{"plant:芦笋战机",175},{"zombie:盾卫僵尸",175}};
        for(const auto& [id,cost]:prices){
            near(m.catalog.resolve(id,{}).cost,cost,id);
            near(rd(pm_catalog::f_actual_card(Args{V(id),V::list()}),V("cost")).num(),cost,id+" UI");
        }
        near(m.catalog.resolve("plant:冰冻生菜",{}).cooldown,16,"lettuce");
        near(m.catalog.resolve("plant:三叶草",std::vector<std::string>{"secret:三叶草"}).cooldown,30,"blover");
        near(m.catalog.resolve("plant:路灯花",std::vector<std::string>{"secret:光疗"}).cost,100,"lantern");
        for(const auto pair:{std::pair{"普通僵尸",6.}, {"路障僵尸",8.},{"铁桶僵尸",12.}}){
            near(m.catalog.resolve(std::string("zombie:鸭子")+pair.first,{}).cooldown,pair.second,"water-mobile");
            near(m.catalog.resolve(std::string("zombie:")+pair.first,{}).cooldown,2*pair.second,"land-mobile");
        }
        for(const char* name:{"脑光墓碑","双生脑光墓碑","成长脑光墓碑"}){
            auto land=m.catalog.resolve(std::string("zombie:")+name,{}),water=m.catalog.resolve(std::string("zombie:水上")+name,{});
            near(water.cost,land.cost,name);near(water.hp.get(),land.hp.get(),name);near(water.cooldown,land.cooldown,name);
            near(water.period.get(),land.period.get(),name);
            if(std::string(name)=="成长脑光墓碑"){near(land.cost,50,name);near(land.hp.get(),50,name);near(land.mature_hp.get(),100,name);near(water.mature_hp.get(),100,name);}
            else if(std::string(name)=="脑光墓碑")near(land.cost,60,name);
        }
        return J{{"prices",prices},{"water_grave_pairs",3},{"water_mobile_pairs",3}};
    }));
    rows.push_back(scenario("80.mine_hp",[](){
        Fixture f(decks({"plant:土豆地雷","plant:原始土豆地雷","secret:地雷","secret:硬化"},{"zombie:普通僵尸","zombie:脑光墓碑"}));
        J result;for(const char* name:{"土豆地雷","原始土豆地雷"}){
            auto p=f.plant(name);near(p->hp.get(),13.5,name);near(p->max_hp.get(),13.5,name);result[name]=p->max_hp.get();
        }
        return result;
    }));
    rows.push_back(scenario("80.asparagus",[](){
        J values=J::array();
        for(int armor:{0,20,10}){
            Fixture f(decks({"plant:芦笋战机"},{"zombie:普通僵尸","zombie:钢门普通僵尸","zombie:脑光墓碑"}));auto& m=*f.match;
            auto plant=f.plant("芦笋战机",1400.);auto front=f.zombie(armor?"钢门普通僵尸":"普通僵尸",1600.);
            auto back=f.zombie("普通僵尸",1680.);front->body.hand_hp=armor;front->body.armor_hp=back->body.armor_hp=0.;
            if(armor)front->body.hand="钢门";
            m.publish(true);m.queries.invalidate();
            const auto center=m.target_dispatch.point(CombatTarget::zombie(front));auto shot=m.flying.fire(plant,0.);
            shot->motion.get()={center.x-45.,center.y,185.,0.};auto hp=back->body.hp;
            m.flying.before_tick();m.flying.projectiles();
            const bool rear_hit=back->body.hp<hp;
            expect(shot->flying.hits.get().size()>=1,"missed front");
            expect(rear_hit==(armor==0),"unexpected rear damage at shield durability "+std::to_string(armor));
            if(armor)near(front->body.hand_hp,std::max(0,armor-10),"shield damage");
            values.push_back({{"front_armor",armor},{"rear_damage",hp-back->body.hp}});
        }return J{{"cases",values}};
    }));
    rows.push_back(scenario("80.asparagus_hero",[](){
        Fixture f(decks({"plant:芦笋战机"},{"zombie:普通僵尸","zombie:脑光墓碑"}));auto& m=*f.match;
        auto p=f.plant("芦笋战机",1400.);f.hero_at(Seat::zombie,3000.);
        m.battle.heroes.sync_proxies();auto& hero=m.battle.heroes.hero(Seat::zombie).frame;
        hero.hp.set(40.);hero.down.set(0.);
        auto center=m.target_dispatch.point(CombatTarget::player(Seat::zombie));auto e=m.flying.fire(p,0.);
        e->motion.get()={center.x-4.,center.y,8.,0.};
        m.flying.before_tick();m.flying.projectiles();near(hero.hp.get(),38.,"hero damage");near(hero.down.get(),0.,"no knockdown");
        m.flying.before_tick();m.flying.projectiles();near(hero.hp.get(),38.,"one hit per projectile");
        return J{{"hp",hero.hp.get()},{"down",hero.down.get()}};
    }));
    rows.push_back(scenario("80.squash_splash",[](){
        Fixture f(decks({"plant:窝瓜","secret:压顶"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;auto plant=f.plant("窝瓜");
        auto left=f.zombie("普通僵尸",1600.),right=f.zombie("普通僵尸",1624.),nearby=f.zombie("普通僵尸",1704.),far=f.zombie("普通僵尸",1896.);
        for(auto z:{left,right,nearby,far})z->body.hp=2000.;
        HeroContext ctx(m.battle.heroes,{Seat::zombie,Seat::plant,CombatPhase::entities,source_ref(plant),{}});
        auto e=std::make_shared<Entity>("窝瓜x",1.,Motion{1600.,959.,0.,4.});
        e->gravity.set(0.);e->expires.set(-1.);e->squash.big_sit.set(2.);e->squash.sit.set(0.);
        m.battle.heroes.tag_entity(source_ref(e),&e->motion.get(),e->flight,{},source_ref(plant));
        m.battle.runtime.entities.emplace(e);m.region.run();
        near(e->squash.sit.get(),2.,"ground impact");
        near(nearby->body.hp,1250.,"overlapping splash hits once");near(far->body.hp,2000.,"outside radius");
        near(left->body.hp,1250.,"first direct hit exactly once");near(right->body.hp,1250.,"second direct hit exactly once");
        return J{{"nearby_damage",750},{"beyond_radius",0},{"overlap_hits",1}};
    }));
    rows.push_back(scenario("80.grave_status",[](){
        Fixture f(decks({"plant:坚果"},{"zombie:普通僵尸","zombie:脑光墓碑"}),{{"clear_cooldowns",true}});auto& m=*f.match;
        m.fixture_player(Seat::zombie,{{"resource",1000}});auto g=f.zombie("脑光墓碑",1704.);
        m.publish(true);const auto id=g->source.id.get();
        auto placement=[&](){return m.cold_deployment.placement(Seat::zombie,"zombie:普通僵尸",{1704.,936.},id,{}).error;};
        expect(placement().empty(),"baseline "+placement());
        g->body.ice.set(1001.);expect(placement()=="墓碑受控，暂时无法出兵","full freeze");
        g->body.ice.set(1000.);expect(placement().empty(),"slow");g->body.butter.set(1.);
        expect(placement()=="墓碑受控，暂时无法出兵","butter");g->body.butter.set(0.);g->body.stun.set(1.);
        expect(placement()=="墓碑受控，暂时无法出兵","stun");g->body.stun.set(0.);expect(placement().empty(),"expired");
        return J{{"conditions",6}};
    }));
    rows.push_back(scenario("80.sky",[](){
        auto trajectory=[](int rng,double hero){
            Fixture f(decks({"plant:坚果"},{"zombie:普通僵尸","zombie:脑光墓碑"}));auto& m=*f.match;
            m.battle.room_rng.seed(rng);f.hero_at(Seat::plant,800.,hero);auto& state=m.economy_state;
            state.night=false;state.rain=false;J drops=J::array();
            for(int i=0;i<6;++i){
                state.sky_progress=state.sky_interval;
                m.economy.advance(m.present,0.,m.economy_rules);
                const auto& all=m.resources.records();
                const auto it=std::find_if(all.rbegin(),all.rend(),[](const auto& r){return r.source=="sky";});
                expect(it!=all.rend(),"missing sky sun");drops.push_back({it->position.x,it->position.y});
            }return drops;
        };
        const auto a=trajectory(3,940.),b=trajectory(944,80.);expect(a==b&&a[0]!=a[1],"sky sequence");return J{{"drops",a}};
    }));
    rows.push_back(scenario("80.air_shells",[](){
        J result=J::array();
        for(const auto& [plant,secret]:{std::pair{"路灯花","光疗"},{"海蘑菇","水兵"}})
            for(const std::string shell:{"plant:南瓜头","plant:阳光藤蔓"}){
                const std::string host=std::string("plant:")+plant,book=std::string("secret:")+secret;
                Fixture f(decks({host,book,shell},{"zombie:脑光墓碑"}),{{"clear_cooldowns",true}});
                auto& m=*f.match;m.fixture_player(Seat::plant,{{"resource",1000}});
                auto unit=f.plant(plant,1512.,1.,720.);const auto cell=unit->cell;
                const Point point{(cell.x+.5)*f.tile(),(cell.y+.5)*f.tile()};
                auto placement=m.cold_deployment.placement(Seat::plant,shell,point,{},{});
                expect(placement.plan.has_value(),host+" shell "+shell+" "+placement.error);
                result.push_back({plant,shell});
            }return J{{"placements",result}};
    }));
    rows.push_back(scenario("80.host_invites",[](){
        auto h=battle_from_scenario({{"seed",80}});auto pgmod=pg::pygame_module();
        auto screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(1024),V(768)})});
        J runs=J::array();
        for(const char* variant:{"lottery","izombie"}){
            const bool iz=std::string(variant)=="izombie";const V seat(iz?"zombie2":"plant2");
            auto app=pm_app::new_Application(Args{pgmod,screen,h.bridge});
            callm(app,SY("create_offline_host"),Args{});const auto room=getattr(app,SY("room"));
            callm(room,SY("set_mode"),Args{V("coop")});setitem(getattr(app,SY("state")),V("coop78_variant"),V(variant));
            solo77::init_coop(app);callm(app,SY("refresh"),Args{});
            callm(app,SY("action"),Args{V::tuple({V("fill_ai"),seat})});
            const auto ai=getattr(app,SY("ai_room"));expect(ai.truthy(),"no host AI");
            const auto peers=callm(ai,SY("peers"),Args{});expect(peers.len()==1,"invite failed "+std::string(variant));
            const auto peer=peers.idx(0);expect(callm(room,SY("side_for"),Args{peer})==seat,"wrong AI seat");
            const auto host=callm(room,SY("side_for"),Args{V("host")});const auto pve=getattr(room,SY("pve"));
            const auto c=rd(rd(pve,V("campaign78_seats")),host);
            auto error=callm(room,SY("command"),Args{V("host"),py_dict({{V("type"),V("campaign78")},{V("operation"),V("prepare")},
                      {V("stage"),rd(c,V("stage"))},{V("match"),rd(c,V("last_result"))}})});
            expect(!error.truthy(),"host preparation "+py_str(error));
            const auto bot=rd(getattr(ai,SY("seats")),peer);
            for(int n=0;n<12&&getattr(room,SY("phase"))==V("config");++n){
                setattr(bot,SY("clock"),V(n*10.));callm(bot,SY("tick"),Args{});
            }
            if(getattr(room,SY("phase"))==V("loading")){
                const auto ack=py_dict({{V("type"),V("loaded")},{V("loading_id"),getattr(room,SY("loading_id"))},
                    {V("terrain_hash"),getattr(getattr(room,SY("map")),SY("terrain_hash"))}});
                auto loaded=callm(room,SY("command"),Args{V("host"),ack});expect(!loaded.truthy(),py_str(loaded));
                callm(bot,SY("tick"),Args{});
            }
            expect(getattr(room,SY("phase"))==V("battle"),std::string(variant)+" AI did not launch: "+py_str(getattr(room,SY("phase"))));
            runs.push_back({{"campaign",variant},{"bot",py_str(seat)},{"phase","battle"}});callm(app,SY("close_room"),Args{});
        }return J{{"runs",runs}};
    }));
    rows.push_back(scenario("80.campaign_bots",[](){
        J runs=J::array();
        for(const bool iz:{false,true}){
            J d=decks({"plant:向日葵","plant:花盆","plant:模仿者","secret:无土栽培"},{"zombie:脑光墓碑","zombie:普通僵尸"});
            if(iz){d["plant"]=J::array();d["zombie2"]=d["zombie"];}
            d["plant2"]=d["plant"];
            J rules={{"pvp77_mode",iz?"izombie":"lottery"},{"pvp78_coop_campaign",true},{"pvp77_battle_seed",94},
                     {"pvp77_stage",1},{"pvp77_defenders",{"plant:豌豆射手","plant:向日葵"}}};
            auto h=battle_from_scenario({{"seed",94},{"fixture_flat",true},{"mode",iz?"duo":"coop"},{"decks",d},
                                        {"rules",rules},{"clear_cooldowns",true}});
            auto session=typed72app::Session::create(typed72app::export_cold(h.battle,94),"性能固定场景");
            const auto owner=iz?Seat::zombie2:Seat::plant2;const std::string seat(seat_name(owner));
            session->fixture_player(seat,{{"resource",1500.}});
            int seq=0,commands=0,deployed=0;bool loaded=false;std::string last_error;
            for(int frame=0;frame<360 && !session->finished() && !deployed;++frame){
                if(frame%6==0){
                    session->ai_observe(owner);session->ai_plan(owner,false);
                    const auto& log=session->ai_control(owner,"r22",[&](const std::string& k,const typed72app::ai::Args& args){
                        J cmd={{"type",k},{"seq",++seq}};
                        for(const auto& [key,v]:args)std::visit([&](const auto& value){
                            using T=std::decay_t<decltype(value)>;
                            if constexpr(std::is_same_v<T,double>){
                                if(std::trunc(value)==value)cmd[key]=int64_t(value);else cmd[key]=value;
                            }else if constexpr(!std::is_same_v<T,std::monostate>)cmd[key]=value;
                        },v);
                        auto error=session->command(seat,cmd);++commands;
                        if(k=="deploy"){if(error.empty())++deployed;else last_error=error;}
                        return error;
                    });
                    loaded=log.count("policy_decisions")>0;
                }
                session->step();
            }
            expect(loaded&&deployed,seat+" no accepted bot deployment: "+last_error+", commands="+std::to_string(commands));
            runs.push_back({{"seat",seat},{"accepted_deployments",deployed},{"commands",commands}});
        }return J{{"runs",runs}};
    }));
    rows.push_back(scenario("80.policy",[](){
        const auto& p=seat_policy::installed();expect(!p.is_null()&&seat_policy::compatible(p),"policy not loaded");
        expect(ranked_fast_heads::configured().has_value(),"no selection head");
        auto bad=p;bad["spawn"]["w1"][0]=J::array();expect(!seat_policy::compatible(bad),"invalid model accepted");
        return J{{"revision",p.at("revision")},{"heads",p.at("origin_sha256")}};
    }));return rows;
}
