J pvp80_checks(){
    J rows=J::array();
    rows.push_back(scenario("80.catalog",[](){
        Fixture f(decks({"plant:芦笋战机"},{"zombie:普通僵尸","zombie:脑光墓碑"}));auto& m=*f.match;
        std::map<std::string,double> prices={{"plant:大蒜",75},{"plant:毁灭菇",75},{"plant:弹簧草",60},{"plant:忧郁蘑菇",150},{"plant:甜椒投手",175},
            {"plant:豌豆迫击炮",200},{"plant:西瓜投手",250},{"plant:杨桃",275},{"plant:冰瓜投手",300},{"plant:芦笋战机",225},{"plant:地刺王",125},{"zombie:盾卫僵尸",175}};
        for(const auto& [id,cost]:prices){
            near(m.catalog.resolve(id,{}).cost,cost,id);
            near(rd(pm_catalog::f_actual_card(Args{V(id),V::list()}),V("cost")).num(),cost,id+" UI");
        }
        near(m.catalog.resolve("plant:冰冻生菜",{}).cooldown,20,"lettuce");
        near(m.catalog.resolve("plant:三叶草",std::vector<std::string>{"secret:三叶草"}).cooldown,30,"blover");
        near(m.catalog.resolve("plant:路灯花",std::vector<std::string>{"secret:光疗"}).cost,100,"lantern");
        for(const auto pair:{std::pair{"普通僵尸",6.}, {"路障僵尸",8.},{"铁桶僵尸",16.}}){
            near(m.catalog.resolve(std::string("zombie:鸭子")+pair.first,{}).cooldown,pair.second,"water-mobile");
            near(m.catalog.resolve(std::string("zombie:")+pair.first,{}).cooldown,2*pair.second,"land-mobile");
        }
        for(const auto& [name,land_cd,water_cd]:std::vector<std::tuple<const char*,double,double>>{
            {"脑光墓碑",12.,8.},{"双生脑光墓碑",24.,16.},{"成长脑光墓碑",12.,8.}}){
            auto land=m.catalog.resolve(std::string("zombie:")+name,{}),water=m.catalog.resolve(std::string("zombie:水上")+name,{});
            near(water.cost,land.cost,name);near(water.hp.get(),land.hp.get(),name);
            near(land.cooldown,land_cd,std::string(name)+" land cd");near(water.cooldown,water_cd,std::string(name)+" water cd");
            near(water.period.get(),land.period.get(),name);
            if(std::string(name)=="双生脑光墓碑"){
                near(rd(pm_catalog::f_actual_card(Args{V(land.id),V::list()}),V("cooldown")).num(),24.,land.id+" UI");
                near(rd(pm_catalog::f_actual_card(Args{V(water.id),V::list()}),V("cooldown")).num(),16.,water.id+" UI");
            }
            if(std::string(name)=="成长脑光墓碑"){near(land.cost,50,name);near(land.hp.get(),50,name);near(land.mature_hp.get(),100,name);near(water.mature_hp.get(),100,name);}
            else if(std::string(name)=="脑光墓碑")near(land.cost,60,name);
        }
        return J{{"prices",prices},{"water_grave_pairs",3},{"water_mobile_pairs",3}};
    }));
    rows.push_back(scenario("80.mine_hp",[](){
        Fixture f(decks({"plant:土豆地雷","plant:原始土豆地雷","secret:地雷","secret:硬化"},{"zombie:普通僵尸","zombie:脑光墓碑"}));
        J result;for(const char* name:{"土豆地雷","原始土豆地雷"}){
            // 硬化先按基础血量生效，再由地雷秘籍翻倍。
            const double expected=std::string(name)=="原始土豆地雷"?30.:18.;
            auto p=f.plant(name);near(p->hp.get(),expected,name);near(p->max_hp.get(),expected,name);result[name]=p->max_hp.get();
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
    rows.push_back(scenario("80.hybrid_soil",[](){
        const auto base=battle_from_scenario({{"fixture_flat",true},{"seed",76301}});
        const auto terrain=getattr(base.battle,SY("map")),rules=getattr(base.battle,SY("rules"));
        J results=J::array();const J peas={"plant:豌豆射手","plant:寒冰射手","plant:双发射手","plant:机枪射手","plant:原始豌豆射手","plant:裂荚射手"};
        for(bool book:{false,true}){
            J deck=peas;deck.push_back("plant:模仿者");deck.push_back("plant:三向射手");
            if(book)deck.push_back("secret:豌豆杂交");
            Fixture f(decks(deck,{"zombie:脑光墓碑"}),{{"clear_cooldowns",true},{"rules",{{"plant_slots",12}}}});
            auto& m=*f.match;m.fixture_player(Seat::plant,{{"resource",9000}});
            int col=12;
            for(const auto& entry:deck){
                const auto key=entry.get<std::string>();
                if(key=="plant:模仿者"||key.starts_with("secret:"))continue;
                auto& floor=m.battle.terrain.native_at(20,col).block;floor.set("石头");
                const Point site{(col+.5)*f.tile(),19.5*f.tile()};++col;
                const bool wanted=book && key!="plant:三向射手";
                auto valid=[&](const std::string& slot,std::optional<std::string> copy){
                    return m.cold_deployment.placement(Seat::plant,slot,site,{},copy).plan.has_value();
                };
                auto tile_data=rd(rd(rd(terrain,V("tiles")),V(20)),V(col-1));
                setitem(tile_data,V("kind"),V("石头"));setitem(rd(tile_data,V("native")),V("方块"),V("石头"));
                const auto preview=pm_preview::new_PreviewBattle(Args({py::json_loads(V(m.snapshot_json(false,true).dump())),terrain,rules},{{SY("bridge"),base.bridge}}));
                const auto check_preview=[&](const std::string& slot,const V& copy){
                    const auto r=callm(preview,SY("placement"),Args{V("plant"),V(slot),V(site.x),V(site.y),V::none(),copy});
                    expect(!r.idx(0).truthy()==wanted,key+" peer "+slot+": "+py_str(r.idx(0)));
                };
                check_preview(key,V::none());check_preview("plant:模仿者",V(key));
                expect(valid(key,{})==wanted,key+" direct");
                expect(valid("plant:模仿者",key)==wanted,key+" copy");
                if(wanted){
                    floor.set("空");expect(!valid(key,{}),"hybrid floating "+key);floor.set("石头");
                    const auto err=m.cold_deployment.deploy(Seat::plant,key,site,{},{},1.);expect(err.empty(),key+err);
                    expect(!valid("plant:模仿者",key),"occupied cell "+key);
                }
                results.push_back({{"plant",key},{"secret",book},{"legal",wanted}});
            }
        }return J{{"cases",results}};
    }));
    rows.push_back(scenario("80.cabbage_empty_lane",[](){
        J rows=J::array();
        for(const auto& [kind,book,facing,target]:std::vector<std::tuple<std::string,bool,int,bool>>{
            {"卷心菜投手",true,1,false},{"卷心菜投手",true,-1,false},{"卷心菜投手",false,1,false},
            {"卷心菜投手",false,1,true},{"玉米投手",true,1,false},{"西瓜投手",true,1,false}}){
            J deck={"plant:"+kind};
            if(book){if(kind!="卷心菜投手")deck.push_back("plant:卷心菜投手");deck.push_back("secret:卷心菜");}
            Fixture f(decks(deck,{"zombie:脑光墓碑"}));auto& m=*f.match;
            f.hero_at(Seat::plant,312.);f.hero_at(Seat::zombie,target?1656.:312.);
            auto plant=f.plant(kind,1512.,facing);
            const auto wanted=int(kind=="卷心菜投手"&&(target||book));
            std::vector<EntityRef> volleys;int bounce=0;
            for(int step=0;step<1150;step+=5){
                f.run(5);
                for(const auto& e:*m.battle.runtime.entities.list()){
                    if(e->kind!="卷心菜"&&e->kind!="玉米粒"&&e->kind!="黄油"&&e->kind!="西瓜")continue;
                    if(std::find(volleys.begin(),volleys.end(),e)==volleys.end()){
                        volleys.push_back(e);expect(e->facing==facing,"wrong projectile direction");
                        if(book&&kind=="卷心菜投手"){bounce=int(e->squash.bounce_x.or_missing(0.));expect(bounce==5,"bounce budget");}
                    }
                }
            }
            expect(wanted?volleys.size()>=2:volleys.empty(),kind+" volleys "+std::to_string(volleys.size()));
            rows.push_back({{"card",kind},{"secret",book},{"target",target},{"facing",facing},{"volleys",volleys.size()},{"bounce",bounce}});
        }return J{{"lanes",rows}};
    }));
    rows.push_back(scenario("80.empty_sky_interval",[](){
        J rows=J::array();
        for(bool large:{false,true})for(bool noon:{false,true}){
            J deck={"plant:坚果"};if(noon)deck.push_back("secret:正午");
            J extra=J::object();
            if(large)extra={{"fixture_flat",false},{"team_map","ea66000000000000000000000000000a"}};
            Fixture f(decks(deck,{"zombie:脑光墓碑"}),extra);auto& m=*f.match;auto& sky=m.economy_state;
            sky.night=false;sky.rain=false;
            // PvP82 r3: 正午 x0.75 with plants; an empty field adds its 25%, x0.5 in all.
            const auto base=(large?6.:8.)*(noon?.75:1.),k=noon?2./3.:.75;
            near(sky.sky_interval,base,"map and noon interval");
            auto tick=[&](double dt){m.economy.advance(m.present,dt,m.economy_rules);};
            auto due=[&](double seconds){
                const auto count=sky.sky_drop_index;
                tick(seconds-.001);expect(count==sky.sky_drop_index,"sky dropped early");
                tick(.001);expect(count+1==sky.sky_drop_index,"sky dropped late");
            };
            sky.sky_progress=base*.5;due(base*.5*k);due(base*k);
            tick(base*.5*k);
            auto body=f.plant("坚果");due(base*.5);due(base);
            body->hp.set(0.);due(base*k);
            sky.night=true;tick(base);near(sky.sky_progress,0.,"night accumulation");sky.night=false;
            sky.rain=true;tick(base);near(sky.sky_progress,0.,"rain accumulation");sky.rain=false;due(base*k);
            rows.push_back({{"large",large},{"noon",noon},{"with_plant",base},{"empty",base*k},{"first_empty",base*.5*k}});
        }return J{{"intervals",rows}};
    }));
    rows.push_back(scenario("80.air_shells",[](){
        J cases=J::array();
        for(const auto& [plant,secret]:{std::pair{"海蘑菇","水兵"},{"路灯花","光疗"},{"海蘑菇",""}}){
            const bool aquatic=!*secret;
            for(const std::string shell:{"plant:南瓜头","plant:阳光藤蔓","plant:忧郁藤蔓"}){
                const auto host=std::string("plant:")+plant;
                J deck={host,shell};
                if(!aquatic)deck.push_back(std::string("secret:")+secret);
                Fixture f(decks(deck,{"zombie:脑光墓碑"}),{{"clear_cooldowns",true}});
                auto& m=*f.match;
                const Cell cell{13,31};const auto tile=f.tile();
                const Point body{(cell.x+.5)*tile,(cell.y+.5)*tile};
                const Point cover{body.x,body.y-(aquatic?tile:0.)};
                if(aquatic){
                    m.battle.terrain.native_at(cell.y,cell.x).block.set("水");
                    m.battle.terrain.native_at(cell.y+1,cell.x).block.set("水");
                }
                m.fixture_player(Seat::plant,{{"resource",1000}});
                auto plant_card=[&](const std::string& key,Point point){
                    auto error=m.cold_deployment.deploy(Seat::plant,key,point,{},{},1.);
                    expect(error.empty(),host+"/"+shell+" deployment: "+error);
                };
                plant_card(host,body);
                auto& funds=m.resources.accounts[seat_index(Seat::plant)].balance;
                const auto before=funds;
                plant_card(shell,cover);
                near(before-funds,m.placement_view.player_card(Seat::plant,shell).cost,"paid for shell");
                const auto host_ref=m.battle.plant_roster->front(), shell_ref=m.battle.plant_roster->back();
                expect(host_ref!=shell_ref&&pvp_shell(*shell_ref),"shell was not spawned");
                f.run(300);
                const auto alive=[&](const PlantRef& unit){
                    const auto& roster=*m.battle.plant_roster;
                    return std::find(roster.begin(),roster.end(),unit)!=roster.end()&&unit->hp.or_missing(0.)>0.&&!unit->dead.present();
                };
                expect(alive(host_ref)&&alive(shell_ref),host+"/"+secret+"/"+shell+" disappeared after payment host="+std::to_string(alive(host_ref))+" shell="+std::to_string(alive(shell_ref)));
                m.battle.heroes.players[seat_index(Seat::plant)]->cooldowns.clear();
                expect(!m.cold_deployment.placement(Seat::plant,shell,cover,{},{}).plan,"second shell allowed");
                cases.push_back({{"host",plant},{"secret",secret},{"shell",shell},{"ticks",300}});
            }
        }return J{{"placements",cases}};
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
            if(!iz){
                const auto prepared=rd(rd(pve,V("campaign78_seats")),seat);
                expect(py::in(V("plant:模仿者"),rd(prepared,V("deck"))),"missing mandatory lottery imitater");
            }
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
            int seq=0,commands=0,deployed=0,imitations=0;bool loaded=false;std::string last_error;
            for(int frame=0;frame<720 && !session->finished() && (iz?!deployed:!imitations);++frame){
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
                        if(k=="deploy"){
                            if(error.empty()){++deployed;if(cmd.value("card",std::string())=="plant:模仿者")++imitations;}
                            else last_error=error;
                        }
                        return error;
                    });
                    loaded=log.count("policy_decisions")>0;
                }
                session->step();
            }
            expect(loaded&&deployed,seat+" no accepted bot deployment: "+last_error+", commands="+std::to_string(commands));
            expect(iz||imitations>0,"lottery AI did not deploy a random imitater");
            runs.push_back({{"seat",seat},{"accepted_deployments",deployed},{"random_imitaters",imitations},{"commands",commands}});
        }return J{{"runs",runs}};
    }));
    rows.push_back(scenario("80.policy",[](){
        const auto& p=seat_policy::installed();expect(!p.is_null()&&seat_policy::compatible(p),"policy not loaded");
        expect(ranked_fast_heads::configured().has_value(),"no selection head");
        auto bad=p;bad["spawn"]["w1"][0]=J::array();expect(!seat_policy::compatible(bad),"invalid model accepted");
        return J{{"revision",p.at("revision")},{"heads",p.at("origin_sha256")}};
    }));return rows;
}
