#include "ui/gen/pm_hud.h"
#include "ui/gen/pm_deathmatch_presentation.h"
#include "ui/gen/pm_rendering.h"
#include "sim/typed/hero_terrain_contact.h"
#include "ui/gen/pm_pve_ui.h"
#include "ui/gen/pm_tutorial.h"
#include "ui/gen/pm_replay.h"
#include "ui/hand/rally79.h"
// Production composition checks for both new cards and campaign rules.
J pvp79_checks(){
    J rows=J::array();
    rows.push_back(scenario("pvp79.darts",[](){
        Fixture f(decks({"plant:回旋镖射手"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;
        near(m.placement_view.player_card(Seat::plant,"plant:回旋镖射手").cost,100.,"boomerang deployment cost");
        auto& hero=m.battle.heroes.hero(Seat::zombie).frame;
        f.hero_at(Seat::zombie,3000.);
        m.battle.heroes.sync_proxies();
        const auto center=m.target_dispatch.point(CombatTarget::player(Seat::zombie));
        auto shoot=[&](bool poison,Point point){
            auto e=std::make_shared<Entity>("豌豆",1.,Motion{point.x-1.,point.y,1.,0.});
            e->source.content.set(poison?"毒镖射手":"回旋镖射手");
            m.battle.heroes.tag_entity(source_ref(e),&e->motion.get(),e->flight,Seat::plant);
            ContentDarts::prepare(e);
            m.darts.pending->push_back(e);m.darts.projectiles();return e;
        };
        for(bool poison:{false,true}){
            hero.hp.set(40.);hero.down.set(0.);
            auto e=shoot(poison,center);const double damage=poison?4.:2.;
            near(40.-hero.hp.get(),damage,"outbound hero damage");
            near(hero.down.get(),0.,"outbound knockdown");
            m.darts.separate();m.darts.projectiles();
            near(40.-hero.hp.get(),damage,"duplicate hit on same leg");
            f.hero_at(Seat::zombie,center.x,center.y+f.tile());
            hero.down.set(7.);
            e->content_state.returning.set(true);e->motion.get().vx=0.;
            m.darts.separate();m.darts.projectiles();
            near(40.-hero.hp.get(),2.*damage,"return hero damage");
            near(hero.down.get(),7.,"existing knockdown timer");
            m.battle.runtime.entities.replace(std::make_shared<EntityRoster>());
        }
        // Only the zombie is on the flight line. Dave is within the poison splash.
        auto unit=f.zombie("普通僵尸",center.x+f.tile());
        const auto body=m.target_dispatch.point(CombatTarget::zombie(unit));
        hero.hp.set(40.);hero.down.set(0.);
        double hp=unit->body.hp;
        shoot(false,body);near(hp-unit->body.hp,4.,"ordinary target boomerang");near(hero.hp.get(),40.,"ordinary splash");
        hp=unit->body.hp;
        shoot(true,body);near(hp-unit->body.hp,8.,"ordinary target poison dart");
        near(40.-hero.hp.get(),4.,"poison splash hero damage");near(hero.down.get(),0.,"splash knockdown");
        return J{{"sun",100},{"hero_outbound_and_return",{2,4}},{"ordinary_target",{4,8}},{"poison_splash_hero",4}};
    }));
    rows.push_back(scenario("pvp79.poison",[](){
        Fixture f(decks({"plant:巴豆"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        const std::array seats{Seat::plant,Seat::zombie};
        for(const auto target:seats){
            m.battle.heroes.proxy(target);
            auto& avatar=m.battle.heroes.hero(target).frame;
            const auto enemy=target==Seat::plant?Seat::zombie:Seat::plant;
            for(int level:{1,2}){
                avatar.hp.set(40.);avatar.down.set(0.);m.battle.heroes.sync_proxies();
                m.poison.apply(CombatTarget::player(target),level,4.,enemy);
                for(int tick=1;tick<=4;++tick){
                    const double down=tick==4?17.:0.;
                    avatar.down.set(down);m.battle.heroes.tick+=250;m.poison.tick(seats);
                    near(avatar.hp.get(),40.-tick*level,"poison pulse damage");
                    near(avatar.down.get(),down,"poison changed knockdown timer");
                }
            }
        }
        return J{{"levels",{1,2}},{"seats",2},{"pulses_checked",16},{"existing_knockdown_preserved",true}};
    }));
    rows.push_back(scenario("pvp79r3.pineapple_health_bar",[](){
        J readings=J::array();
        auto handle=battle_from_scenario({{"fixture_flat",true},{"seed",7933}});
        const auto pgm=pg::pygame_module(),canvas=pg::new_surface(960,640,true);
        const auto world=pm_world_view::new_WorldView(Args{pgm,handle.bridge});
        const auto terrain=getattr(handle.battle,SY("map"));
        const auto full=callm(canvas,SY("get_rect"),Args{});
        for(const bool hard:{false,true}){
            J plants={"plant:旋转菠萝"};if(hard)plants.push_back("secret:硬化");
            Fixture f(decks(plants,{"zombie:脑光墓碑"}));
            auto p=f.plant("旋转菠萝");const double max=hard?67.5:54.;
            int last_width=1000;
            for(double hp:{max,max-3.,max/2.,10.,5.}){
                p->hp.set(hp);f.run(1);f.match->publish(false);
                const J units=f.match->snapshot_json(false).at("units");bool seen=false;
                for(const auto& u:units)if(u.at("card_id")=="plant:旋转菠萝"){
                    near(u.at("max_hp").get<double>(),max,"bar maximum");
                    near(u.at("hp").get<double>(),hp,"current hit points");
                    const V scene=py::json_loads(V(f.match->snapshot_json(false).dump()));
                    const auto settings=py_dict({{V("outro_camera"),V::tuple({V(u.at("x").get<double>()),V(u.at("y").get<double>())})},{V("zoom"),V(1.5)}});
                    callm(world,SY("render"),Args{canvas,scene,full,V("plant"),settings,terrain});
                    const auto visual=py::m_get(getattr(world,SY("last_visuals")),V(u.at("id").get<std::string>()));
                    expect(!visual.is_none(),"missing pineapple visual");
                    const int bar_y=pg::rect_of(visual).y-4;
                    int pixels=0;
                    for(int x=440;x<=520;++x){
                        const auto rgb=callm(canvas,SY("get_at"),Args{V::tuple({V(x),V(bar_y)})});
                        if(rgb.idx(0)==V(113)&&rgb.idx(1)==V(224)&&rgb.idx(2)==V(70))++pixels;
                    }
                    expect(pixels>0&&pixels<last_width,"bar width at "+std::to_string(hp)+": "+std::to_string(pixels));
                    last_width=pixels;readings.push_back({{"hp",hp},{"max",max},{"green_pixels",pixels}});seen=true;
                }
                expect(seen,"pineapple absent from public units");
            }
        }
        return J{{"public_hp_and_max",readings}};
    }));
    rows.push_back(scenario("pvp79.reflect",[](){
        Fixture f(decks({"plant:旋转菠萝"},{"zombie:脑光墓碑","zombie:黑蹦蹦僵尸"}));
        auto& m=*f.match;
        auto p=f.plant("旋转菠萝");
        near(p->hp.get(),54,"deployed pineapple HP");
        expect(std::find(m.plant_rules.flying_plants.begin(),m.plant_rules.flying_plants.end(),p->kind)!=m.plant_rules.flying_plants.end(),"air support rule");
        const Point center=m.target_dispatch.point(p);
        auto shot=[&](std::string fire,double tiles){
            auto e=std::make_shared<Entity>("僵尸豌豆",-1.,Motion{center.x+tiles*f.tile(),center.y,-3.,1.});
            e->pea.zombie_pea.set(true);e->source.zombie_projectile=true;
            if(!fire.empty())e->source.zombie_fire.set(fire);
            m.battle.heroes.tag_entity(source_ref(e),&e->motion.get(),e->flight,Seat::zombie);
            m.battle.runtime.entities.emplace(e);return e;
        };
        auto beyond=shot("",2.01);m.flying.advance(p);
        expect(p->flying.mode.get()=="idle","out-of-range pea activated skill");
        auto a=shot("",2.),b=shot("fire",1.),c=shot("blue",0.);
        m.flying.advance(p);
        for(auto pair:{std::pair{a,"豌豆"},std::pair{b,"火豆"},std::pair{c,"蓝火豆"}}){
            expect(pair.first->kind==pair.second,"projectile form "+pair.first->kind);
            near(pair.first->motion.get().vx,3,"reflected vx");near(pair.first->motion.get().vy,-1,"reflected vy");
            expect(m.battle.heroes.owner(source_ref(pair.first))==Seat::plant,"reflected allegiance");
        }
        for(int i=1;i<999;++i)m.flying.advance(p);
        expect(p->flying.mode.get()=="spin","spin ended early");
        auto last=shot("blue",.5);m.flying.advance(p);expect(last->kind=="蓝火豆","final active tick");
        auto waiting=shot("",1.);
        for(int i=0;i<2000;++i)m.flying.advance(p);
        expect(waiting->kind=="僵尸豌豆","cooldown reflected a pea");
        m.flying.advance(p);expect(waiting->kind=="豌豆"&&beyond->kind=="僵尸豌豆","reactivation");
        return J{{"hp",p->hp.get()},{"active_ticks",1000},{"cooldown_ticks",2000},{"forms",3}};
    }));
    rows.push_back(scenario("pvp79.pogo",[](){
        Fixture f(decks({"plant:高坚果","secret:石果"},{"zombie:脑光墓碑","zombie:蹦蹦僵尸","zombie:黑蹦蹦僵尸"}));auto& m=*f.match;
        auto stone=f.plant("石果子");auto black=f.zombie("黑蹦蹦僵尸"),ordinary=f.zombie("蹦蹦僵尸",1800.);
        near(black->body.hp,120.,"black pogo HP");
        auto land=[&](ZombieRef z,Cell c){
            auto& targets=*m.battle.targets;
            auto found=std::find_if(targets.begin(),targets.end(),[&](const CombatTarget& t){return t.unit==z;});
            expect(found!=targets.end(),"unregistered pogo");
            ZombieMotionFrame frame;frame.index=size_t(found-targets.begin());frame.cell=c;frame.collision=1;frame.can_bite=false;
            m.zombies.finish(frame);return z->body.motion.get().vy;
        };
        double old=stone->hp.get();double v=land(black,stone->cell);double base=land(ordinary,stone->cell);
        near(v,1.5*base,"initial pogo jump");near(old-stone->hp.get(),3.,"stonefruit stomp");
        return J{{"black_jump",v},{"ordinary_jump",base},{"stomp",old-stone->hp.get()}};
    }));
    rows.push_back(scenario("pvp79.catalog_and_pools",[](){
        Fixture f(decks({"plant:向日葵","plant:墓碑吞噬者"},{"zombie:脑光墓碑","zombie:蹦蹦僵尸"}));auto& m=*f.match;
        const auto& pools=solo77::campaign_pools();
        auto in=[](const auto& values,const char* k){return std::find(values.begin(),values.end(),k)!=values.end();};
        for(auto key:{"plant:旋转菠萝","plant:水盆","plant:阳光藤蔓","plant:忧郁藤蔓","plant:抓人草"})
            expect(in(pools.defenders,key),std::string("defender ")+key);
        expect(in(pools.random_plants,"plant:旋转菠萝")&&in(pools.random_zombies,"zombie:黑蹦蹦僵尸"),"lottery");
        bool black=false;
        for(const auto& c:pools.zombies){black|=c.key=="zombie:黑蹦蹦僵尸";
            expect(c.key!="zombie:乌鸦"&&c.key!="zombie:海盗鹦鹉"&&c.key!="zsecret:三五成群","commander pool "+c.key);}
        expect(black,"commander black pogo");
        for(auto [id,cost,cd]:std::vector<std::tuple<std::string,int,int>>{
            {"zombie:垃圾桶僵尸",25,28},{"zombie:稻草人",25,12},{"zombie:报纸僵尸",250,48},{"zombie:黑橄榄僵尸",300,36},
            {"plant:裂荚射手",125,20},{"plant:阳光藤蔓",15,16},{"plant:旋转菠萝",100,40},{"zombie:黑蹦蹦僵尸",200,36},{"plant:墓碑吞噬者",75,32},{"zombie:黑旗帜僵尸",250,60},
            {"zombie:鸭子铁桶僵尸",75,12},{"zombie:钢门普通僵尸",90,24}}){
            const auto c=m.catalog.resolve(id,{},{},false);
            near(c.cost,cost,id+" deployment cost");near(c.cooldown,cd,id+" deployment cooldown");
            auto row=rd(pm_catalog::CARDS,V(id));near(rd(row,V("cost")).num(),cost,id+" display cost");near(rd(row,V("cooldown")).num(),cd,id+" display cooldown");
        }
        return J{{"defenders",pools.defenders.size()},{"zombie_cards",pools.zombies.size()}};
    }));
    rows.push_back(scenario("pvp79r2.deployment_prices",[](){
        const std::vector<std::pair<std::string,int>> cards={{"zombie:垃圾桶僵尸",25},{"zombie:稻草人",25},{"zombie:报纸僵尸",250},{"zombie:黑橄榄僵尸",300}};
        J hand={"zombie:脑光墓碑"};for(const auto& [card,cost]:cards)hand.push_back(card);
        auto h=battle_from_scenario({{"fixture_flat",true},{"clear_cooldowns",true},{"decks",decks({"plant:坚果"},hand)}});
        auto session=typed72app::Session::create(typed72app::export_cold(h.battle,791),"性能固定场景");
        session->fixture_player("zombie",{{"resource",2000.}});
        auto grave=session->spawn("zombie:脑光墓碑","zombie",1704.,936.,-1,false);
        expect(grave.has_value(),"missing deployment grave");
        auto balance=[&](){session->sync_public();auto view=session->ai_control_view(Seat::zombie);return view.player("zombie")->resource;};
        int seq=0;J payments=J::object();
        for(const auto& [card,cost]:cards){
            const auto before=balance();const auto error=session->command("zombie",{{"type","deploy"},{"seq",++seq},{"card",card},{"grave",*grave},{"x",1704},{"y",936},{"facing",-1}});
            expect(error.empty(),card+" deployment rejected "+error);
            const auto debit=before-balance();near(debit,cost,card+" actual debit");payments[card]=debit;
        }
        return J{{"charged",payments}};
    }));
    rows.push_back(scenario("pvp79.brains",[](){
        Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:滚桶僵尸"}));auto& m=*f.match;
        m.battle.solo.mode=SoloMode::izombie;
        for(const char* name:{"脑子","黄金脑子"}){
            auto brain=m.factory.plant({10,24},name,1.);
            expect(brain&&brain->hp.get()>0.,std::string("brain spawn ")+name);
            expect(m.zombies.flatten_plant(brain->cell)&&brain->hp.get()==0.,std::string("brain crush ")+name);
            std::erase(*m.battle.plant_roster,brain);
        }
        return J{{"objective_forms",2}};
    }));
    rows.push_back(scenario("pvp79.sun",[](){
        Fixture f(decks({"plant:黄金蓓蕾","secret:阳光"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        auto& h=m.battle.heroes;const auto id=m.resources.create(Seat::plant,25.,{f.hero_x(Seat::plant)+8*f.tile(),100.},"plant");
        CommandAttempt cmd;cmd.sequence={InputFieldState::value,1};cmd.payload=CollectCommand{sval(id)};
        h.time=119.999;m.resources.settle(999.);
        expect(m.resources.find(id)!=nullptr,"auto collected before two minutes");
        auto error=m.inputs.apply(Seat::plant,cmd);expect(error.find("黄金蓓蕾")!=std::string::npos,"mouse collect: "+error);
        h.time=120.;m.resources.settle(999.);expect(m.resources.find(id)==nullptr,"two-minute auto collection");
        expect(m.resources.sun_chills==0,"sun collection caused a cold");
        return J{{"auto_start_seconds",120},{"chills",0}};
    }));
    rows.push_back(scenario("pvp79.basin_layout",[](){
        Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        auto& solo=m.battle.solo;solo.mode=SoloMode::izombie;solo.stage=9;
        solo.defenders={"plant:水盆","plant:海蘑菇","plant:缠绕海草"};
        advance_solo_board(m);
        int basins=0,paired=0;
        for(const auto& p:*m.battle.plant_roster)if(p->kind=="水盆"||p->source.content.or_missing("")=="水盆"){
            ++basins;
            for(const auto& q:*m.battle.plant_roster)if(q->cell==p->cell&&(q->kind=="海蘑菇"||q->kind=="缠绕海草")){++paired;break;}
        }
        expect(basins>0&&paired==basins,"aquatic defenders on basin "+std::to_string(paired)+"/"+std::to_string(basins));
        return J{{"basins",basins},{"aquatic_occupants",paired}};
    }));
    rows.push_back(scenario("pvp79.rooms",[](){
        auto h=battle_from_scenario({{"seed",91}});
        auto screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(1024),V(640)})});
        std::set<int> seeds;
        for(const char* mode:{"coop","coop","duel"}){
            auto app=pm_app::new_Application(Args{pg::pygame_module(),screen,h.bridge});
            callm(app,SY("create_offline_host"),Args{});auto room=getattr(app,SY("room"));
            seeds.insert(int(getattr(room,SY("seed")).num()));
            callm(room,SY("set_mode"),Args{V(mode)});
            setitem(getattr(room,SY("members")),V("peer"),V(std::string(mode)=="coop"?"plant2":"zombie"));
            setattr(room,SY("phase"),V("battle"));
            callm(room,SY("_forfeit"),Args{V("peer"),V("disconnect")});
            const auto result=getattr(room,SY("result"));
            expect(result.is_dict()&&(std::string(mode)=="coop"?py_is(rd(result,V("winner")),V::none()):rd(result,V("winner"))==V("plant")),"wrong disconnect winner");
            callm(room,SY("close"),Args{});
        }
        expect(seeds.size()>1,"identical seeds across rooms");
        return J{{"independent_seeds",seeds}};
    }));
    rows.push_back(scenario("pvp79.shop_pixels",[](){
        auto h=battle_from_scenario({{"seed",79}});
        auto screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(540)})});
        auto app=pm_app::new_Application(Args{pg::pygame_module(),screen,h.bridge});
        auto renderer=getattr(app,SY("renderer"));screen=getattr(renderer,SY("screen"));auto stage=pm_pve_ui::new_Stage(Args{renderer,V(true)});
        callm(screen,SY("fill"),Args{V::tuple({V(255),V(255),V(255)})});
        for(auto [kind,key,x]:std::vector<std::tuple<std::string,std::string,double>>{
            {"plant","zombie:黑蹦蹦僵尸",3.},{"plant","plant:旋转菠萝",7.},{"secret","zsecret:黏糊糊",11.}}){
            auto offer=py_dict({{V("kind"),V(kind)},{V("key"),V(key)}});
            auto box=solo77::shop_rect(stage,offer,V(x),V(3.25));
            auto copy=callm(screen,SY("copy"),Args{});
            pm_pve_ui::f_draw_item(Args{renderer,stage,offer,V(x),V(3.25)});
            auto left=int(box.idx(0).num()),top=int(box.idx(1).num()),w=int(box.idx(2).num()),height=int(box.idx(3).num());
            solo77::shade_sold(renderer,box);
            auto px=[&](const V& canvas,int a,int b){return callm(canvas,SY("get_at"),Args{V::tuple({V(a),V(b)})}).idx(0).num();};
            callm(pg::image_module(),SY("save"),Args{screen,V(p8(armor_output/"shop-pixels.png"))});
            for(int a:{left,left+w-1})for(int b:{top,top+height-1})expect(px(screen,a,b)<185,"sold shade misses corner "+key+" at "+std::to_string(a)+","+std::to_string(b)+" intensity "+std::to_string(px(screen,a,b))+" box "+py_str(box));
            for(int a:{left-1,left+w})expect(px(screen,a,top)==px(copy,a,top),"shade exceeds box "+key);
        }
        callm(pg::image_module(),SY("save"),Args{screen,V(p8(armor_output/"shop-pixels.png"))});
        return J{{"checked_cards",3},{"image","shop-pixels.png"}};
    }));
    rows.push_back(scenario("pvp79r2.secret_ranges",[](){
        Fixture f(decks({"plant:甜薯","plant:坚果"},{"zombie:脑光墓碑","zombie:普通僵尸","zsecret:远离诱惑","zsecret:汇流","zsecret:自爆"}));
        auto& m=*f.match;
        auto sweet=f.plant("甜薯");auto unit=f.zombie("普通僵尸");
        const double tile=f.tile(),px=(sweet->cell.x+.5)*tile,py=(sweet->cell.y+1.5)*tile;
        auto& pos=unit->body.motion.get();pos={px+3.*tile,py,0.,0.};
        m.taunts.mark_dirty();
        expect(bool(m.taunts.taunting(CombatTarget::zombie(unit))),"sweet potato misses at 3 tiles");
        pos.x+=.1;expect(!m.taunts.taunting(CombatTarget::zombie(unit)),"sweet potato attracts beyond 3 tiles");
        const double speed=unit->native.move_speed.get();
        ColdZombieSecrets::scale_speed(unit,"其他",.5);
        auto& avatar=m.world.hero(Seat::zombie).frame;const double base=avatar.speed_max.get();
        m.hero_flags.shared=Point{pos.x,pos.y};f.hero_at(Seat::zombie,pos.x,pos.y);
        m.zruntime.step(.04);near(unit->native.move_speed.get(),speed*1.75,"rally additive");near(avatar.speed_max.get(),base*1.25,"Dave rally");
        m.zruntime.step(.04);near(unit->native.move_speed.get(),speed*1.75,"rally double counted");
        m.hero_flags.shared=Point{pos.x+tile*6.01,pos.y};
        m.zruntime.step(.04);near(unit->native.move_speed.get(),speed*1.5,"rally left");near(avatar.speed_max.get(),base,"Dave left");
        auto target=f.plant("坚果",2300.);const double x=(target->cell.x+.5)*tile,y=(target->cell.y+1.)*tile;
        const double hp=target->hp.get();
        for(double distance:{3.601,3.599}){
            auto z=f.zombie("普通僵尸",x+distance*tile,-1.,y);
            expect(m.self_destruct(Seat::zombie,z->source.id.get()).empty(),"self destruct rejected");
            if(distance>3.6)near(target->hp.get(),hp,"outside blast");else expect(target->hp.get()<hp,"inside blast");
        }
        return J{{"taunt_tiles",3},{"blast_tiles",3.6},{"additive_factor",1.75},{"dave_factor",1.25}};
    }));
    rows.push_back(scenario("pvp79r2.lethal_animations",[](){
        for(bool ice:{false,true}){
            Fixture f(decks({"plant:土豆地雷","plant:寒冰菇"},{"zombie:脑光墓碑","zombie:普通僵尸"}));auto& m=*f.match;
            auto p=f.plant(ice?"寒冰菇":"土豆地雷");auto z=f.zombie("普通僵尸",(p->cell.x+.5)*f.tile(),-1.,(p->cell.y+1.)*f.tile());
            z->body.hp=5.;
            if(ice){p->expires.set(199.);p->sleep.erase();}
            else{p->buried.set(0.);p->dead.set(DeathMarker(0.));}
            for(int i=0;i<10 && z->body.hp>0.&&!z->body.ash.present();++i)f.run(1);
            expect(z->body.hp<=0.&&!z->body.ash.present(),std::string(ice?"ice":"mine")+" kill "+std::to_string(z->body.hp));
        }return J{{"normal_deaths",2}};
    }));
    rows.push_back(scenario("pvp79r2.hero_hits",[](){
        Fixture f(decks({"plant:仙人掌"},{"zombie:脑光墓碑","zombie:倭瓜僵尸","zombie:辣椒僵尸"}));auto& m=*f.match;
        auto reset=[&](Seat side){auto& a=m.world.hero(side).frame;a.hp.set(40.);a.down.set(0.);};
        auto e=std::make_shared<Entity>("尖刺",1.,Motion{});
        m.world.tag_entity(source_ref(e),&e->motion.get(),e->flight,Seat::plant);
        reset(Seat::zombie);{HeroContext scope(m.world,{Seat::zombie,Seat::plant,CombatPhase::entities,source_ref(e),{}});
            m.chain.damage.ordinary(CombatTarget::player(Seat::zombie),1.,10.);}
        near(m.world.hero(Seat::zombie).frame.hp.get(),34.,"cactus direct damage");
        for(bool pepper:{false,true}){
            auto z=f.zombie(pepper?"辣椒僵尸":"倭瓜僵尸");
            reset(Seat::plant);
            {HeroContext scope(m.world,{Seat::plant,Seat::zombie,CombatPhase::entities,source_ref(z),{}});
             auto pos=m.world.globals.position.get();
             if(pepper)m.chili.damage_player(pos->x,{pos->x-50,pos->x+50,pos->y-50,pos->y+50},f.tile(),ChiliKey::number(1.),{});
             else m.squash.damage_player(std::make_shared<Entity>("窝瓜x",1.,Motion{}),pos->x,1.);
            }
            near(m.world.hero(Seat::plant).frame.hp.get(),pepper?28.:30.,pepper?"chili damage":"squash damage");
        }
        return J{{"cactus",6},{"squash_zombie",10},{"jalapeno_zombie",12}};
    }));
    rows.push_back(scenario("pvp79r2.equipment",[](){
        Fixture f(decks({"plant:磁力菇"},{"zombie:脑光墓碑","zsecret:二手"}));auto& m=*f.match;int checked=0;
        for(const auto& [name,hand,art]:std::vector<std::tuple<std::string,std::string,std::string>>{
             {"黑蹦蹦僵尸","弹跳杆","黑蹦蹦僵尸-跳跃0-杆"},{"传送带僵尸","梯子","传送带"},{"垃圾桶僵尸","钢门","垃圾桶-手持"}}){
            auto z=f.zombie(name);expect(ExpansionCombat::equipment_art(z,hand)==art,name+" equipped art");
            z->body.hand=hand;z->body.hand_hp=1.;const auto first=m.battle.runtime.entities.list()->size();
            m.chain.damage.surface(CombatTarget::zombie(z),1.,10.);
            bool seen=false;const auto entities=m.battle.runtime.entities.list();
            for(size_t i=first;i<entities->size();++i)if(entities->at(i)->kind==hand&&entities->at(i)->art_name.or_missing("")==art)seen=true;
            expect(seen,name+" physical drop");
            expect(!m.zruntime.pickups.empty(),name+" second-hand pickup");++checked;
        }
        return J{{"variant_drops",checked}};
    }));
    rows.push_back(scenario("pvp79r2.butter_frames",[](){
        Fixture f(decks({"plant:玉米投手"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        J frames=J::array();
        auto handle=battle_from_scenario({{"seed",792}});auto worldview=pm_world_view::new_WorldView(Args{pg::pygame_module(),handle.bridge});
        auto replay=callm(worldview,SY("_ensure_native_replay"),Args{getattr(handle.battle,SY("map")),V(48)});
        for(const std::string name:{"普通僵尸","黑蹦蹦僵尸","豌豆僵尸","乌鸦","史莱姆僵尸","小鬼炮"}){
            auto z=f.zombie(name);
            for(double direction:{1.,-1.}){
                z->body.facing=direction;z->body.butter.set(999.);m.driver.run(true);
                const auto frame=m.canvas.frame_json(m.canvas.frames.frame());int count=0;
                for(const auto& cmd:frame.at("commands"))
                    if(cmd.value("entity",std::string{})==z->source.id.get()&&cmd.dump().find("黄油砸")!=std::string::npos){
                        ++count;frames.push_back({{"zombie",name},{"facing",direction},{"command",cmd}});
                    }
                expect(count==1,name+" butter layers "+std::to_string(count));
                auto crop=frame;std::erase_if(crop["commands"].get_ref<decltype(crop)::array_t&>(),[&](const auto& cmd){return cmd.value("entity",std::string{})!=z->source.id.get();});
                const auto pos=z->body.motion.get();auto screen=pg::new_surface(190,180,true);
                const auto offset=V::func([pos](const Args& a){return V::tuple({a.pos[0]-V(pos.x-95.),a.pos[1]-V(pos.y-155.)});});
                callm(replay,SY("render"),Args{screen,py::json_loads(V(crop.dump())),offset});
                const auto pixels=texture74::pixels(screen);
                expect(std::count_if(pixels.begin(),pixels.end(),[](auto pixel){return (pixel&255)>128;})>60,name+" empty raster");
                callm(pg::image_module(),SY("save"),Args{screen,V(p8(armor_output/u8p(name+(direction>0?"-right.png":"-left.png"))))});
            }
        }
        std::ofstream(armor_output/"butter-frames.json")<<frames.dump();
        return J{{"rendered_poses",frames.size()}};
    }));
    rows.push_back(scenario("pvp79r2.rally_groups",[](){
        J tested=J::array();
        for(const std::string mode:{"duel","izombie","duo","coop_adventure","coop_lottery","coop_izombie"}){
            const bool izombie=mode=="izombie"||mode=="coop_izombie";
            const bool co_op=mode.starts_with("coop_");
            const std::string protocol=mode=="coop_izombie"?"duo":co_op?"coop":izombie?"pve":mode;
            J d=decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:普通僵尸"});
            if(izombie)d["plant"]=J::array();
            if(protocol=="duo"){d["zombie2"]=d["zombie"];d["plant2"]=d["plant"];}
            if(protocol=="coop")d["plant2"]=d["plant"];
            const J rules={{"pvp77_mode",izombie?"izombie":mode=="coop_lottery"?"lottery":""},{"pvp78_coop_campaign",co_op}};
            Fixture f(d,{{"mode",protocol},{"rules",rules}});auto& m=*f.match;int sequence=100;
            const auto send=[&](J cmd){cmd["seq"]=++sequence;return m.inputs.apply(Seat::zombie,decode_command(cmd));};
            auto a=f.zombie("普通僵尸"),b=f.zombie("普通僵尸",1720.);
            const bool dual=double_rally(m.battle.mode);expect(dual==(mode=="duel"||mode=="izombie"),"unexpected dual flags in "+mode);
            auto err=send({{"type","rally_group"},{"units",{a->source.id.get()}},{"color","blue"}});
            if(dual){
                expect(err.empty(),"group rejected "+mode);
                expect(!m.rally_destination(a),"blue group has premature destination");
                expect(send({{"type","rally"},{"color","red"},{"x",850},{"y",930}}).empty(),"red flag");
                expect(!m.rally_destination(a)&&m.rally_destination(b).has_value(),"red default group");
                expect(send({{"type","rally"},{"color","blue"},{"x",1900},{"y",930}}).empty(),"blue flag");
                auto blue=m.rally_destination(a),red=m.rally_destination(b);expect(blue&&red&&blue->x!=red->x,"independent routes");
                expect(send({{"type","rally"},{"color","blue"},{"x",2120},{"y",930}}).empty(),"move blue");
                expect(m.rally_destination(a)->x!=blue->x && m.rally_destination(b)->x==red->x,"move only blue");
                expect(send({{"type","rally_group"},{"color","command"},{"units",{b->source.id.get()}}}).empty(),"F group");
                auto order=m.commands.shared;expect(send({{"type","command"}}).empty()&&order!=m.commands.shared,"F not toggled");
                expect(!m.rally_destination(b)&&m.rally_destination(a).has_value(),"command overwrote flags");
                auto snap=m.snapshot_json(false);
                expect(snap["dual_rally"]==true&&snap["rally_groups"][a->source.id.get()]=="blue"&&snap["rally_groups"][b->source.id.get()]=="command","lost public groups");
            }else expect(!err.empty()&&!m.snapshot_json(false).contains("dual_rally"),"co-op/duo group leak");
            tested.push_back({{"mode",mode},{"dual",dual}});
        }return J{{"modes",tested}};
    }));
    rows.push_back(scenario("pvp79r2.r22_cards",[](){
        const auto& model=ranked_fast_heads::configured();expect(model.has_value(),"missing draft bundle");
        const std::string pineapple="plant:旋转菠萝",pogo="zombie:黑蹦蹦僵尸";
        for(const auto& key:{pineapple,pogo}){
            const auto side=key.substr(0,key.find(':'));size_t id=model->id(key);
            const auto choice=ranked_fast_heads::rank(*model,side,"pick",false,V::list(),V::list(),V::list(),{id},false);
            expect(choice&&*choice==V(key),"new card missing in candidate scores");
        }
        const auto d=decks({pineapple},{"zombie:脑光墓碑",pogo});
        auto h=battle_from_scenario({{"seed",792},{"fixture_flat",true},{"decks",d},{"clear_cooldowns",true}});
        auto session=typed72app::Session::create(typed72app::export_cold(h.battle,792),"性能固定场景");
        for(const char* seat:{"plant","zombie"})session->fixture_player(seat,{{"resource",3000.}});
        session->fixture_set_avatar("plant",{{"玩家位置",{1420.,960.,0.,0.}}});
        session->fixture_set_avatar("zombie",{{"玩家位置",{1860.,960.,0.,0.}}});
        session->spawn("zombie:脑光墓碑","zombie",1848.,936.,-1,false);
        session->spawn("plant:坚果","plant",1656.,936.,1,false);
        session->spawn("zombie:豌豆僵尸","zombie",1740.,960.,-1,false);session->sync_public();
        std::set<std::string> deployed;int seq=0;J attempts=J::object();
        for(int t=0;t<500&&deployed.size()<2;++t){
            for(Seat owner:{Seat::plant,Seat::zombie}){
                const std::string seat(seat_name(owner));session->ai_observe(owner);session->ai_plan(owner,false);
                session->ai_control(owner,"r22",[&](const std::string& kind,const typed72app::ai::Args& args){
                    J cmd={{"type",kind},{"seq",++seq}};
                    for(const auto& [k,v]:args)std::visit([&](const auto& val){
                        using T=std::decay_t<decltype(val)>;
                        if constexpr(std::is_same_v<T,double>){if(std::trunc(val)==val)cmd[k]=int64_t(val);else cmd[k]=val;}
                        else if constexpr(!std::is_same_v<T,std::monostate>)cmd[k]=val;
                    },v);
                    const auto error=session->command(seat,cmd);auto card=cmd.value("card",std::string{});
                    if(kind=="deploy"){attempts[card+":"+error]=true;if(error.empty()&&(card==pineapple||card==pogo))deployed.insert(card);}
                    return error;
                });
            }session->step();
        }
        expect(deployed.size()==2,"r22 did not deploy both cards "+attempts.dump());
        return J{{"draft_keys",model->keys.size()},{"accepted_deployments",deployed}};
    }));
    rows.push_back(scenario("pvp79r2.r22_squad_tactics",[](){
        const auto hand=decks({"plant:向日葵","plant:坚果"},{"zombie:脑光墓碑","zombie:普通僵尸"});
        auto h=battle_from_scenario({{"seed",799},{"fixture_flat",true},{"decks",hand}});
        auto session=typed72app::Session::create(typed72app::export_cold(h.battle,799),"性能固定场景");
        session->fixture_player("zombie",{{"resource",0.}});
        const auto a=session->spawn("plant:向日葵","plant",984.,936.,1.,false);
        const auto b=session->spawn("plant:向日葵","plant",1848.,936.,1.,false);
        expect(a&&b,"two exposed producers required");
        std::vector<std::string> army;
        for(double x:{888.,936.,1920.,1968.}){
            auto unit=session->spawn("zombie:普通僵尸","zombie",x,936.,-1.,false);
            expect(unit.has_value(),"zombie spawn");army.push_back(*unit);
            session->fixture_place_zombie(*unit,x,960.,-1.);
        }
        session->sync_public();int seq=0;J accepted=J::array();
        auto control=[&](){
            session->ai_observe(Seat::zombie);session->ai_plan(Seat::zombie,false);
            return session->ai_control(Seat::zombie,"r22",[&](const std::string& k,const typed72app::ai::Args& args){
                J command={{"type",k},{"seq",++seq}};
                for(const auto& [key,v]:args)std::visit([&](const auto& val){
                    using T=std::decay_t<decltype(val)>;
                    if constexpr(std::is_same_v<T,double>){if(std::trunc(val)==val)command[key]=int64_t(val);else command[key]=val;}
                    else if constexpr(!std::is_same_v<T,std::monostate>)command[key]=val;
                },v);
                const auto error=session->command("zombie",command);
                if((k=="rally_group"||k=="rally")&&error.empty())accepted.push_back(command);
                return error;
            });
        };
        for(int i=0;i<18;++i){control();session->step();}
        const auto view=session->ai_control_view(Seat::zombie);
        if(!pvz::seat_policy::installed().is_null()){
            // PvP80+ (PvP82 review): with the seat policy installed its "flags" head owns the
            // two-flag split and FlagController blocks every scripted r22 rally/rally_group.
            // Every accepted flag command therefore comes from the policy, never the scripted squads.
            const auto log=control();
            expect(log.count("dual_rally_two_targets")||log.count("dual_rally_pincer")||log.count("dual_rally_regroup"),"scripted squad layer did not run");
            for(const auto& cmd:accepted)expect(cmd.at("type")=="rally"||cmd.at("type")=="rally_group","unexpected flag command "+cmd.dump());
            const bool split=view.rally_point.has_value()&&view.blue_rally.has_value();
            return J{{"policy_owned_flags",true},{"policy_split",split},{"accepted",accepted}};
        }
        expect(view.rally_point&&view.blue_rally,"r22 missing two flags "+accepted.dump());
        int reds=0,blues=0;
        for(const auto& unit:view.units)if(unit.rally_group){
            const bool blue=*unit.rally_group=="blue";blue?++blues:++reds;
            const double dest=(blue?view.blue_rally:view.rally_point)->first;
            expect(std::abs(unit.x-dest)<6*view.tile,"r22 sends a squad past its nearer exposed flank");
        }
        expect(reds==2&&blues==2,"r22 squad sizes "+accepted.dump());
        expect(std::abs(view.rally_point->first-view.blue_rally->first)>10*view.tile,"r22 identical attack objectives");
        session->native_set(false,*a,{{"植物血",3000.}});
        while(session->ai_control_view(Seat::zombie).time<2.98){session->step();control();}
        session->native_set(false,*b,{{"植物血",0.}});
        for(int i=0;i<4;++i){
            const double x=984.+(i<2?-1.:1.)*(i%2+4)*48.;
            session->fixture_place_zombie(army[i],x,960.,i<2?1.:-1.);
        }
        session->sync_public();bool pinched=false;
        for(int i=0;i<240&&!pinched;++i){auto log=control();pinched=log["dual_rally_pincer"]>0.;session->step();}
        expect(pinched,"r22 missed single-objective pincer "+accepted.dump());
        const auto pinch=session->ai_control_view(Seat::zombie);
        expect(pinch.rally_point&&pinch.blue_rally&&pinch.rally_point->first<984.&&pinch.blue_rally->first>984.,"flags do not bracket the plant");
        auto prior_log=control();const auto previous_regroups=prior_log["dual_rally_regroup"];
        for(int i=0;i<2;++i)session->native_set(false,army[i],{{"血量",0.}});
        session->sync_public();
        bool regrouped=false;
        for(int i=0;i<240&&!regrouped;++i){session->step();auto log=control();regrouped=log["dual_rally_regroup"]>previous_regroups&&!session->ai_control_view(Seat::zombie).blue_rally;}
        expect(regrouped&&!session->ai_control_view(Seat::zombie).blue_rally,"r22 did not regroup surviving troops: "+accepted.dump());
        return J{{"red",reds},{"blue",blues},{"native_orders",accepted},{"single_target_pincer",pinched},{"regrouped",regrouped}};
    }));
    rows.push_back(scenario("pvp79r2.dual_replay",[](){
        auto h=battle_from_scenario({{"seed",7991}});
        const V battle=typed72app::wrap_battle(h.battle);
        typed72app::start_battle_session(battle);
        auto decks=V::dict();for(const auto& [seat,player]:py::items_vec(getattr(battle,SY("players"))))setitem(decks,seat,rd(player,V("deck")));
        const auto original_map=pm_maps::f_build_snapshot(Args({h.bridge,V("家院"),V(7991)},{{SY("weather"),V("clear")}}));
        const auto rec=pm_replay::new_Recording(Args{battle,V(7991),decks,V::list(),callm(original_map,SY("to_dict"),Args{})});
        int seq=0;
        auto send=[&](V input){setitem(input,V("seq"),V(++seq));const auto error=callm(battle,SY("command_input"),Args{V("zombie"),input});
            expect(!error.truthy(),"replay input rejected "+error.str());callm(battle,SY("step"),Args{V(2)});};
        for(const char* color:{"red","blue"})send(py_dict({{V("type"),V("rally")},{V("color"),V(color)},{V("x"),V(seq?1800:900)},{V("y"),V(425)}}));
        send(py_dict({{V("type"),V("rally_group")},{V("units"),V::list({V("u1")})},{V("color"),V("blue")}}));
        const auto path=V(p8(armor_output/"two-flags-replay.json"));
        callm(rec,SY("export"),Args{path});
        const auto data=pm_replay::f_read_recording(Args{path});
        bool group=false;for(const auto& op:rd(data,V("operations")).items()){
            const auto cmd=rally79::get(op,"payload");if(rally79::get(cmd,"type")==V("rally_group"))
                group=rally79::get(cmd,"units")==V::list({V("u1")})&&rally79::get(cmd,"color")==V("blue");
        }
        expect(group,"recording lost group or color");
        const auto replay=pm_replay::new_Playback(Args{data,h.bridge,pg::pygame_module()});
        callm(replay,SY("seek"),Args{getattr(battle,SY("tick"))});
        for(int i=0;i<32&&!getattr(replay,SY("target")).is_none();++i)callm(replay,SY("update"),Args({V(0)},{{SY("max_steps"),V(60)},{SY("budget"),V(1.)}}));
        expect(getattr(replay,SY("verified")).truthy(),"dual replay end hash: "+getattr(replay,SY("error")).str());
        const auto flags=rally79::get(callm(getattr(replay,SY("battle")),SY("snapshot"),Args{}),"rally_points");
        expect(!rally79::get(flags,"zombie").is_none()&&!rally79::get(flags,"zombie2").is_none(),"replay flag state");
        callm(replay,SY("close"),Args{});callm(battle,SY("close"),Args{});
        return J{{"independent_flags",2},{"group_input_roundtrip",true},{"verified",true}};
    }));
    rows.push_back(scenario("pvp79r2.tutorial_controls",[](){
        auto h=battle_from_scenario({{"seed",7922}});
        const V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(640)})});
        const V app=pm_app::new_Application(Args{pgm,screen,h.bridge});
        const V lesson=pm_tutorial::new_Lesson(Args{app,V("zombie")});callm(lesson,SY("start"),Args{});
        const auto room=getattr(app,SY("room"));
        for(int i=0;i<16&&getattr(room,SY("phase"))!=V("battle");++i){
            callm(lesson,SY("tick"),Args{V(.1)});callm(app,SY("refresh"),Args{});
            if(getattr(room,SY("phase"))==V("loading")){
                auto cmd=py_dict({{V("type"),V("loaded")},{V("loading_id"),getattr(room,SY("loading_id"))},
                    {V("terrain_hash"),getattr(getattr(room,SY("map")),SY("terrain_hash"))},{V("revision"),getattr(room,SY("revision"))}});
                callm(room,SY("command"),Args{V("host"),cmd});
            }
        }
        expect(getattr(room,SY("phase"))==V("battle"),"tutorial did not start");
        const auto b=getattr(room,SY("battle")),s=getattr(app,SY("state")),renderer=getattr(app,SY("renderer"));
        const auto spawned=callm(b,SY("spawn"),Args{V("zombie:普通僵尸"),V("zombie"),V(1440.),V(960.),V(1.)});
        const auto id=spawned.is_dict()?rd(spawned,V("id")):spawned;
        callm(b,SY("_sync_public"),Args{});callm(app,SY("refresh"),Args{});
        setitem(s,V("active_side"),V("zombie"));expect(rally79::enabled(app),"tutorial did not expose dual flag controls");
        setattr(renderer,SY("world"),pm_world_view::new_WorldView(Args{pgm,h.bridge}));
        const auto R=[&](int x,int y,int w,int h){return callm(pgm,SY("Rect"),Args{V(x),V(y),V(w),V(h)});};
        auto setup=[&](){
            setattr(renderer,SY("camera"),V::tuple({V(1000),V(600),V(1),R(0,0,960,640),V(4800)}));
            setattr(renderer,SY("controls"),V::list());
            setattr(getattr(renderer,SY("world")),SY("last_visuals"),py_dict({{id,R(420,260,40,80)}}));
        };
        auto pos=[](int x,int y){return V::tuple({V(x),V(y)});};
        auto flags=[&](){return rd(callm(b,SY("snapshot"),Args{}),V("rally_points"));};
        auto group=[&](){return rd(rd(callm(b,SY("snapshot"),Args{}),V("rally_groups")),id);};
        auto key=[&](const char* name){const auto keys=getattr(pgm,SY("event"));auto event=callm(keys,SY("Event"),Args({getattr(pgm,SY("KEYDOWN"))},{{SY("key"),rd(rd(s,V("bindings")),V(name))},{SY("mod"),V(0)}}));callm(app,SY("keyboard"),Args{event});};
        setup();callm(app,SY("action"),Args{V::tuple({V("rally")})});callm(app,SY("place_rally"),Args{pos(250,285)});
        expect(!rd(flags(),V("zombie")).is_none(),"R did not place red");
        auto mousebox=[&](int button){
            setup();callm(app,SY("pointer_down"),Args{pos(399,240),V(button)});
            auto box=rally79::get(s,"flag_box");expect(box.truthy(),"no mouse candidate");
            setitem(box,V(2),V(rally79::now()-.6));
            callm(app,SY("pointer_motion"),Args{pos(480,350)});callm(app,SY("pointer_up"),Args{pos(480,350),V(button)});
        };
        // Route real mouse events through handle_events, including the motion after click capture is lost.
        // Exercise world zoom, the display pipeline's render size, and window-to-logical conversion independently.
        const V world=getattr(renderer,SY("world")),canvas=getattr(renderer,SY("screen"));
        const auto scene=rally79::battle(app),terrain=rally79::get(getattr(app,SY("view")),"map");
        const auto full=callm(canvas,SY("get_rect"),Args{}),events=getattr(pgm,SY("event"));
        auto post=[&](const char* type,const V& logical,int button,double ratio){
            const V raw=V::tuple({logical.idx(0)/V(ratio),logical.idx(1)/V(ratio)});
            auto ev=callm(events,SY("Event"),Args({getattr(pgm,Sym(type))},{{SY("pos"),raw},{SY("button"),V(button)}}));
            callm(events,SY("post"),Args{ev});callm(app,SY("handle_events"),Args{});
        };
        callm(events,SY("get"),Args{});
        J drag_cases=J::array();
        for(double zoom:{.65,1.,1.5})for(const char* quality:{"native","performance"}){
            setup();rally79::clear(s);
            setitem(s,V("outro_camera"),pos(1440,960));setitem(s,V("zoom"),V(zoom));setitem(s,V("world_quality"),V(quality));
            setattr(renderer,SY("camera"),callm(world,SY("render"),Args{canvas,scene,full,V("zombie"),s,terrain}));
            const V bounds=py::m_get(getattr(world,SY("last_visuals")),id);
            expect(!bounds.is_none(),"zoomed unit bounds missing");
            const auto r=pg::rect_of(bounds);
            const V lt=pos(r.x-9,r.y-8),rb=pos(r.x+r.w+9,r.y+r.h+8);
            const bool reverse=std::string(quality)=="performance";
            const double ratio=reverse?.75:1.;const int button=reverse?3:1;
            setattr(app,SY("scale_x"),V(ratio));setattr(app,SY("scale_y"),V(ratio));
            const V start=reverse?rb:lt,end=reverse?lt:rb;
            post("MOUSEBUTTONDOWN",start,button,ratio);
            auto box=rally79::get(s,"flag_box");expect(box.truthy(),"mouse event not captured");
            setitem(box,V(2),V(rally79::now()-.20));expect(!rally79::held(box),"premature drag");
            setitem(box,V(2),V(rally79::now()-.31));
            post("MOUSEMOTION",pos(r.x+r.w/2,r.y+r.h/2),button,ratio);
            post("MOUSEMOTION",end,button,ratio);
            near(box.idx(1).idx(0).num(),end.idx(0).num(),"drag x");near(box.idx(1).idx(1).num(),end.idx(1).num(),"drag y");
            rally79::overlay(app);
            const auto edge=callm(canvas,SY("get_at"),Args{end});
            expect(edge.idx(0)==V(251)&&edge.idx(1)==V(232)&&edge.idx(2)==V(151),"rectangle pixel at cursor");
            post("MOUSEBUTTONUP",end,button,ratio);
            expect(py::in(id,rally79::get(s,"flag_selected"))&&group()==V(reverse?"command":"red"),"selection diverged from rectangle");
            drag_cases.push_back({{"zoom",zoom},{"quality",quality},{"window_scale",ratio},{"rect",{r.x,r.y,r.w,r.h}}});
        }
        setattr(app,SY("scale_x"),V(1));setattr(app,SY("scale_y"),V(1));
        mousebox(1);expect(group()==V("red")&&rally79::get(s,"flag_selected").len()==1,"left select");
        key("copy");expect(group()==V("blue"),"V did not reassign selected zombie");
        setup();key("rally");callm(app,SY("place_rally"),Args{pos(650,285)});
        expect(!rd(flags(),V("zombie2")).is_none()&&!rd(flags(),V("zombie")).is_none(),"second flag replaced first");
        key("cancel");expect(rally79::get(s,"flag_selected").len()==0&&group()==V("blue"),"C forgot group");
        mousebox(3);expect(group()==V("command"),"right select");
        const auto touch=getattr(app,SY("touch"));
        auto touchbox=[&](int facing,const char* expected){
            setup();setitem(s,V("touch_facing"),V(facing));callm(touch,SY("_down"),Args{V(91),pos(399,240)});
            auto box=rally79::get(s,"flag_box");expect(box.truthy(),"missing touch box");setitem(box,V(2),V(rally79::now()-.20));
            expect(!rally79::held(box),"early touch selection");setitem(box,V(2),V(rally79::now()-.31));
            callm(touch,SY("_motion"),Args{V(91),pos(480,350)});callm(touch,SY("_up"),Args{V(91),pos(480,350)});
            expect(group()==V(expected),"touch box direction");
        };
        touchbox(-1,"blue");touchbox(1,"command");
        namespace tx=pvz::texture74;
        auto& material=tx::state();const auto saved_doc=material.document;
        auto restore=py::finally([&](){tx::activate(saved_doc);material.document=saved_doc;material.selected_key.clear();material.canvas={};material.dirty=false;});
        J flag_pack={{"format","pvz-texture-pack-v1"},{"name","flag test"},{"entries",J::object()}};
        for(const bool blue:{false,true}){
            const std::string key=blue?"ui:rally-blue":"ui:rally-red";
            const auto* res=tx::resource(key);expect(res&&res->heroes==std::vector<std::string>{"hero:zombie"},"workshop flag lookup");
            tx::open_resource(key);auto& layer=material.canvas.layers.front().pixels;
            expect(layer.size()==38*54&&std::find(layer.begin(),layer.end(),blue?0x499bffffu:0xe33530ffu)!=layer.end(),"wrong flag original");
            std::fill(layer.begin(),layer.end(),blue?0xff00ffffu:0x00ff00ffu);
            material.dirty=true;tx::commit_canvas();flag_pack["entries"][key]=material.document.at("entries").at(key);
        }
        tx::activate(flag_pack);
        for(const char* quality:{"native","performance"})for(bool blue:{false,true}){
            setitem(s,V("world_quality"),V(quality));setitem(s,V("zoom"),V(1));setitem(s,V("flag_color"),V(blue?"blue":"red"));
            setitem(s,V("rally"),V(true));setitem(s,V("rally_drag"),pos(315,280));
            callm(world,SY("render"),Args{canvas,scene,full,V("zombie"),s,terrain});
            const auto pixel=callm(canvas,SY("get_at"),Args{pos(318,266)});
            expect(pixel.idx(0)==V(blue?255:0)&&pixel.idx(1)==V(blue?0:255)&&pixel.idx(2)==V(blue?255:0),"preview marker color or scale");
        }
        setitem(s,V("rally"),V(false));setitem(s,V("rally_drag"),V::none());
        expect(rally79::preview_seat(V::dict(),s,V("zombie2"))==V("zombie2"),"2v2 owner color");
        const auto controls=callm(touch,SY("layout"),Args{});V rally_pos,copy_pos;
        for(size_t i=0;i<controls.len();++i){const auto item=controls.idx(i),payload=item.idx(2);
            if(payload==V::tuple({V("rally")}))rally_pos=item.idx(0);
            if(payload==V::tuple({V("copy_target")}))copy_pos=item.idx(0);}
        expect(!rally_pos.is_none()&&!copy_pos.is_none(),"missing zombie buttons");
        return J{{"tutorial_steps",getattr(lesson,SY("steps")).len()},{"mouse_groups",2},{"touch_groups",2},{"both_flags",true},{"C_preserves_group",true},{"workshop_preview_colors_and_qualities",4},{"mouse_zoom_cases",drag_cases},{"mouse_touch_hold_seconds",rally79::box_hold_seconds}};
    }));
    return rows;
}

J pvp79_followup_checks(){
    J rows=J::array();
    rows.push_back(scenario("postr3.speedruns",campaign_trophy_checks));
    rows.push_back(scenario("r4.economy_bans",[](){
        const std::array<V,3> plants{V("plant:阳光菇"),V("plant:向日葵"),V("plant:双子向日葵")};
        const std::array<V,3> graves{V("zombie:脑光墓碑"),V("zombie:双生脑光墓碑"),V("zombie:成长脑光墓碑")};
        const auto bridge=pm_native_bridge::C_NativeBridge::m_from_marshaled(Args{});
        J counts=J::object();
        for(bool duo:{false,true}){
            int rejected=0,cross_seat=0;
            for(size_t first=0;first<3;++first){
                auto rules=py::copy(pm_catalog::RULES);
                pm_pvp61_ranked::f_apply_options(Args{rules,V(true),V(false)});
                auto room=pm_room::new_Room(Args{bridge,rules});
                if(duo)callm(room,SY("set_mode"),Args{V("duo")});
                else{
                    const auto terrain=pm_maps::f_build_snapshot(Args({bridge,V("家院"),V(794)},{{SY("weather"),V("clear")}}));
                    setattr(room,SY("map"),terrain);setattr(room,SY("map_id"),V("家院"));setattr(room,SY("seed"),V(794));
                }
                callm(room,SY("_start_bans"),Args{});
                std::map<std::string,V> first_actor;
                int completed=0;
                for(int turn=0;turn<16&&completed<2;++turn){
                    const auto action=callm(room,SY("_draft_action"),Args{});
                    expect(rd(action,V("kind"))==V("ban"),"missing second unit ban");
                    const V side=rd(action,V("side")),actor=py::m_get(action,V("seat"),side),category=rd(action,V("category"));
                    V choice=V::none();
                    if(category!=V("secret")){
                        const auto& group=category==V("plant")?plants:graves;
                        const auto id=category.str();
                        if(!first_actor.count(id)){choice=group[first];first_actor[id]=actor;}
                        else{
                            const auto before=dump(getattr(room,SY("bans")));
                            for(size_t j=0;j<group.size();++j)if(j!=first){
                                auto reason=callm(room,SY("_ban"),Args{side,group[j],V(false),actor});
                                expect(reason.str().find("三者中最多禁用一个")!=std::string::npos,"second ban accepted or wrong denial");
                                expect(dump(getattr(room,SY("bans")))==before,"denial changed bans");++rejected;
                                if(actor!=first_actor[id])++cross_seat;
                            }
                            choice=category==V("plant")?V("plant:豌豆射手"):V("zombie:普通僵尸");++completed;
                        }
                    }
                    auto error=callm(room,SY("_ban"),Args{side,choice,V(false),actor});
                    expect(!error.truthy(),"expected legal ban "+dump(choice)+" "+dump(error));
                }
                expect(completed==2,"ban action flow");
            }
            expect(rejected==12&&cross_seat==(duo?12:0),"directed ban coverage");
            counts[duo?"2v2":"1v1"]={{"ordered_second_bans_rejected",rejected},{"cross_seat",cross_seat}};
        }
        for(const auto& group:{plants,graves})for(const auto& id:group){
            expect(pm_catalog::f_describe(Args{id}).str().find("三者中最多禁用一个")!=std::string::npos,"almanac rule");
        }
        return counts;
    }));
    rows.push_back(scenario("postr3.card_tables",[](){
        Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑"}));
        const auto& catalog=f.match->catalog;
        const auto actual=[](const std::string& key){return pm_catalog::f_actual_card(Args{V(key)});};
        const std::vector<std::pair<std::string,int>> cooldowns={{"普通僵尸",12},{"鸭子普通僵尸",6},{"伴舞僵尸",6},{"黑普通僵尸",16},{"路障僵尸",16},{"鸭子路障僵尸",8},{"铁桶僵尸",24},{"鸭子铁桶僵尸",12},{"垃圾桶僵尸",28},{"克苏鲁之仆",40},{"坚果僵尸",24},{"传送带僵尸",28},{"史莱姆僵尸",40}};
        for(const auto& [name,seconds]:cooldowns){
            const auto key="zombie:"+name;const auto card=catalog.resolve(key);
            near(card.cooldown,seconds,key);near(catalog.at(key).native_cd.get(),250*seconds,key+" base native cd");
            near(rd(actual(key),V("cooldown")).num(),seconds,key+" HUD");
        }
        const std::map<std::string,int> prices={{"plant:香蒲",325},{"plant:原始土豆地雷",50},{"plant:金盏花",60},{"plant:玉米加农炮",300},{"zombie:雪橇车僵尸",300},{"zombie:黑蹦蹦僵尸",200},{"zombie:路灯花僵尸",150},{"zombie:萝卜伞僵尸",150}};
        for(const auto& [key,price]:prices){
            near(catalog.resolve(key).cost,price,key);near(rd(actual(key),V("cost")).num(),price,key+" HUD");
        }
        const std::vector<std::string> air={"zsecret:空输"};const auto base=catalog.resolve("zombie:飞贼僵尸"),airdrop=catalog.resolve("zombie:飞贼僵尸",air);
        near(base.cost,75,"base thief");near(airdrop.cost,125,"airdrop thief");near(airdrop.cooldown,base.cooldown/2,"airdrop cooldown");
        const auto hud=pm_catalog::f_actual_card(Args{V("zombie:飞贼僵尸"),V::list({V("zsecret:空输")})});
        near(rd(hud,V("cost")).num(),125,"airdrop HUD");
        std::string previous;bool adjacent=false;
        for(const auto& [key,entry]:py::items_vec(pm_catalog::CARDS)){
            if(key==V("plant:旋转菠萝"))adjacent=previous=="plant:坚果";
            previous=key.str();
            if(py::m_get(entry,V("side"))==V("plant")&&py::m_get(entry,V("category"))==V("plant")){
                auto desc=pm_catalog::f_describe(Args{key});expect(py_str(desc).find("我是僵尸")==std::string::npos,"campaign-only almanac note "+previous);
            }
        }
        expect(adjacent,"pineapple catalog order");
        const auto hand=V::list({V("plant:旋转菠萝"),V("plant:向日葵"),V("plant:坚果"),V("plant:高坚果")});
        const auto displayed=pm_hud::f_battle_deck(Args{py_dict({{V("deck"),hand}})});
        expect(displayed.idx(1)==V("plant:坚果")&&displayed.idx(2)==V("plant:旋转菠萝")&&hand.idx(0)==V("plant:旋转菠萝"),"battle slot order or deck mutation");
        return J{{"cooldowns",cooldowns},{"prices",prices},{"airdrop_price",airdrop.cost},{"pineapple_after_wallnut",true}};
    }));
    rows.push_back(scenario("postr3.secret_effects",[](){
        auto d=decks({"plant:三叶草"},{"zombie:脑光墓碑","zombie:蹦蹦僵尸","zombie:黑蹦蹦僵尸"});
        d["plant2"]={"plant:三叶草","secret:三叶草"};
        d["zombie2"]={"zombie:脑光墓碑","zombie:蹦蹦僵尸","zombie:黑蹦蹦僵尸","zsecret:蹦蹦"};
        Fixture f(d,{{"mode","duo"}});auto& m=*f.match;
        const auto card=m.catalog.resolve("plant:三叶草");near(card.cost,75,"blover price");near(card.cooldown,40,"blover cooldown");
        const auto shown=pm_catalog::f_actual_card(Args{V("plant:三叶草")});
        near(rd(shown,V("cost")).num(),75,"blover displayed price");near(rd(shown,V("cooldown")).num(),40,"blover displayed CD");
        auto normal=f.plant("三叶草",1440.);
        f.hero_at(Seat::plant2,1656.);
        const auto error=deploy(f,Seat::plant2,"plant:三叶草",1656.,936.,1);
        expect(error.empty(),"second seat deployment: "+error);
        auto boosted=m.battle.plant_roster->back();
        expect(boosted!=normal&&boosted->source.seat==Seat::plant2,"deployed clover seat");
        for(const auto& p:{normal,boosted}){
            m.battle.terrain.native_at(p->cell.y+1,p->cell.x).block.set("草");
            p->expires.set(498.);
        }
        m.plants.run();expect(!normal->dead.present()&&!boosted->dead.present(),"early wind expiry");
        m.plants.run();expect(normal->dead.present()&&!boosted->dead.present(),"blover owner or tick 500");
        boosted->expires.set(998.);m.plants.run();expect(!boosted->dead.present(),"early enhanced expiry");
        m.plants.run();expect(boosted->dead.present(),"wind survived tick 1000");
        const std::vector<std::string> book={"zsecret:蹦蹦"},rush={"zsecret:加急"},both={"zsecret:加急","zsecret:蹦蹦"};
        auto velocity=[&](const char* key,const char* seat){
            auto id=m.spawn_zombie(key,{1900.,960.},-1.,parse_seat(seat));expect(id.has_value(),"pogo spawn");
            auto z=std::get<ZombieRef>(m.battle.native_objects.get(*id).value());
            z->native.entry.set(500.);auto& targets=*m.battle.targets;
            auto it=std::find_if(targets.begin(),targets.end(),[&](const CombatTarget& t){return t.unit==z;});
            expect(it!=targets.end(),"pogo target");
            ZombieMotionFrame frame;frame.index=size_t(it-targets.begin());frame.cell=normal->cell;frame.collision=1;frame.can_bite=false;
            m.zombies.finish(frame);return z->body.motion.get().vy;
        };
        J evidence;
        for(const auto* key:{"zombie:蹦蹦僵尸","zombie:黑蹦蹦僵尸"}){
            const auto base=velocity(key,"zombie"),enhanced=velocity(key,"zombie2");
            expect(base<0.,"pogo did not take off");near(enhanced,2.*base,"takeoff");
            auto cd=m.catalog.resolve(key,book).cooldown;
            near(cd,std::string_view(key)=="zombie:蹦蹦僵尸"?21.:27.,"pogo CD");
            near(rd(pm_catalog::f_actual_card(Args{V(key),V::list({V("zsecret:蹦蹦")})}),V("cooldown")).num(),cd,"pogo shown CD");
            near(m.catalog.resolve(key,both).cooldown,.75*m.catalog.resolve(key,rush).cooldown,"pogo plus rush");
            evidence[key]={{"base_vy",base},{"secret_vy",enhanced},{"cooldown",cd}};
        }
        evidence["wind_ticks"]={500,1000};return evidence;
    }));
    rows.push_back(scenario("postr3.secret_modes_and_heads",[](){
        const auto& pools=solo77::campaign_pools();
        const std::string clover="secret:三叶草",pogo="zsecret:蹦蹦";
        const auto validate=[](const char* side,const V& deck){
            return pm_catalog::f_validate_deck(Args{V(side),deck});
        };
        expect(!validate("zombie",V::list({V("zombie:脑光墓碑"),V(pogo)})).truthy(),"pogo secret wrongly requires a carrier");
        expect(validate("plant",V::list({V("plant:向日葵"),V(clover)})).truthy(),"blover secret missing dependency");
        expect(!validate("plant",V::list({V("plant:三叶草"),V(clover)})).truthy(),"blover parent rejected");
        for(const auto& key:{clover,pogo}){
            const bool plant=key==clover;const auto& cards=plant?pools.plants:pools.zombies;
            expect(std::any_of(cards.begin(),cards.end(),[&](const auto& c){return c.key==key&&c.secret;}),"campaign pool "+key);
            for(bool coop:{false,true})expect(pm_pve::f_campaign_card_allowed(Args{V(key),V(coop)}).truthy(),"campaign blacklist");
            const auto& model=ranked_fast_heads::configured();expect(model&&model->build==py_str(rd(pm_catalog::RULES,V("build"))),"draft bundle build");
            const auto id=model->id(key);expect(model->plant.coverage.at(id)&&model->zombie.coverage.at(id),"shortlist coverage");
            const auto own=plant?"plant":"zombie",enemy=plant?"zombie":"plant";
            const V mine=V::list({V(plant?"plant:三叶草":"zombie:黑蹦蹦僵尸")});
            auto ban=ranked_fast_heads::rank(*model,enemy,"second_ban",true,V::list(),mine,V::list(),{id},false);
            expect(ban&&*ban==V(key),"ban scoring");
            const auto row=V::tuple({V(0),V(key)});
            auto advice=ranked_fast_heads::recommendation(V(own),mine,V::list(),V::list(),V::list({row}),V::list());
            expect(!advice.is_none()&&advice.idx(1)==V(key),"recommendation "+key);
        }
        for(const auto* parent:{"zombie:蹦蹦僵尸","zombie:黑蹦蹦僵尸"})
            expect(pvp76r2::precursor_in_roster(pogo,{parent}),"campaign pogo prerequisite");
        expect(!pvp76r2::precursor_in_roster(pogo,{"zombie:普通僵尸"}),"irrelevant pogo prerequisite");
        solo77::Pools defenders;defenders.plants.push_back({clover,"plant:三叶草",true,0});
        for(bool coop:{false,true}){
            solo77::Campaign campaign;campaign.start("izombie",79,defenders,coop);
            campaign.finish(defenders,"a",true,0,0);expect(campaign.plant_secrets.empty(),"defender missing parent");
            campaign.defenders.push_back("plant:三叶草");
            campaign.finish(defenders,"b",true,0,0);
            expect(campaign.plant_secrets==solo77::Keys{clover},"defender secret award");
        }
        return J{{"model_vocabulary",ranked_fast_heads::configured()->keys.size()},{"new_secrets",{clover,pogo}},{"both_heads_scored",true}};
    }));
    rows.push_back(scenario("postr3.adjudication",[](){
        J by_mode=J::object();
        for(bool duo:{false,true}){
            auto d=decks({"plant:坚果"},{"zombie:脑光墓碑"});if(duo){d["plant2"]=d.at("plant");d["zombie2"]=d.at("zombie");}
            Fixture f(d,{{"mode",duo?"duo":"duel"}});auto& m=*f.match;
            const auto seats=seats_for(m.battle.mode);
            HeroRecovery recovery(m.battle,m.resources,m.sight);
            std::string surface;
            auto setup=[&](std::string block){
                surface=block;
                for(const auto seat:seats){
                    const int col=9+seat_index(seat)*7;f.hero_at(seat,(col+.5)*f.tile(),20*f.tile());
                    for(int y=17;y<=20;++y){auto& c=m.battle.terrain.native_at(y,col);c.block.set(y==20?block:"空");c.belt.set(false);}
                    auto& h=m.battle.heroes.hero(seat);h.frame.hp.set(10.);h.water_damage_clock.set(0.);
                }
                m.sync_terrain();
            };
            auto hp=[&](int expected){for(const auto seat:seats)near(m.battle.heroes.hero(seat).frame.hp.get(),expected,"terrain pulse "+surface+" "+std::string(seat_name(seat)));};
            auto sample=[&](double now,double elapsed){m.battle.heroes.time=now;recovery.water_damage(seats,elapsed,true);};
            setup("土");sample(599.,1.);hp(10);expect(!m.snapshot_json(false).contains("adjudication_since"),"early banner");
            sample(600.,1.);sample(601.,1.);hp(10);expect(!m.snapshot_json(false).contains("adjudication_since"),"unexpected judgment banner");
            for(const auto* safe:{"草","空","石","土"}){setup(safe);sample(604.,2.);hp(10);}
            for(const auto* hazard:{"水","梯子块"}){setup(hazard);sample(604.,2.);hp(8);}
            by_mode[duo?"2v2":"1v1"]=seats.size();
        }
        return by_mode;
    }));
    rows.push_back(scenario("postr3.visuals",[](){
        auto h=battle_from_scenario({{"fixture_flat",true},{"seed",7940}});
        const V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(640)})});
        const auto app=pm_app::new_Application(Args{pgm,screen,h.bridge}),r=getattr(app,SY("renderer"));
        auto v=py_dict({{V("phase"),V("battle")},{V("battle"),py_dict({{V("time"),V(600.)},{V("deathmatch"),V(true)},{V("adjudication_since"),V(600)}})}});
        callm(screen,SY("fill"),Args{V::tuple({V(0),V(0),V(0)})});
        expect(!pm_deathmatch_presentation::f_draw_notice(Args{r,v}).truthy(),"legacy judgment banner at 600s");
        auto world=pm_world_view::new_WorldView(Args{pgm,h.bridge});auto scene=callm(h.battle,SY("snapshot"),Args{});
        const auto terrain=getattr(h.battle,SY("map")),hero=rd(rd(scene,V("players")),V("zombie"));
        const auto p=py_dict({{V("x"),V(1512)},{V("y"),V(936)}});
        const auto settings=py_dict({{V("zoom"),V(1.5)},{V("outro_camera"),V::tuple({V(1512),V(936)})},{V("placement_preview"),p},{V("selected_card"),V("zombie:石化火炬")}});
        J counts=J::array();
        for(bool water:{false,true}){
            setitem(p,V("floating"),V(water));std::vector<uint32_t> red;
            for(bool rage:{false,true}){
                setitem(hero,V("secrets"),rage?V::list({V("zsecret:暴怒")}):V::list());
                const V card=pm_hud::f_battle_card(Args{V("zombie:石化火炬"),hero,scene});
                expect(pm_rendering::f_card_art_name(Args{card})==V(rage?"石化火炬-蓝火":"石化火炬"),"torch in slot");
                callm(world,SY("render"),Args{screen,scene,callm(screen,SY("get_rect"),Args{}),V("zombie"),settings,terrain});
                auto frame=texture74::pixels(screen);
                if(!rage){red=std::move(frame);continue;}
                int changed=0;
                for(size_t i=0;i<frame.size();++i)if((red[i]>>24)>(frame[i]>>24)+15&&((frame[i]>>8)&255)>((red[i]>>8)&255)+15)++changed;
                expect(changed>5,"torch preview did not switch from red to blue");counts.push_back(changed);
            }
        }
        return J{{"red_to_blue_preview_pixels",counts},{"judgment_banner_removed",true}};
    }));
    return rows;
}

J pvp79_crowd_checks(){
    J rows=J::array();
    for(const std::string name:{"croton","dart","ash"})rows.push_back(scenario("crowd."+name,[&](){
        Fixture f(decks({"plant:巴豆","plant:樱桃炸弹","plant:回旋镖射手","secret:毒镖"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;std::vector<ZombieRef> crowd;
        for(int i=0;i<120;++i)crowd.push_back(f.zombie("普通僵尸",1590.+(i%20)*3.,-1.,960.));
        if(name!="ash")for(auto& z:crowd){
            const double hp=name=="dart"?5000.:300.;
            z->body.hp=hp;z->max_hp.set(hp);
        }
        m.queries.invalidate();
        auto begin=std::chrono::steady_clock::now();
        if(name=="croton"){
            auto p=f.plant("巴豆",1512.);
            m.battle.pvp75.bites.push_back({crowd.front(),p});m.pvp75.before_tick();p->dead.set(DeathMarker(0.));
        }else if(name=="dart"){
            auto point=m.target_dispatch.point(CombatTarget::zombie(crowd.front()));
            auto dart=std::make_shared<Entity>("豌豆",1.,Motion{point.x-1.,point.y,2.,0.});
            dart->source.content.set("毒镖射手");m.battle.heroes.tag_entity(source_ref(dart),&dart->motion.get(),dart->flight,Seat::plant);
            ContentDarts::prepare(dart);m.darts.pending->push_back(dart);m.darts.projectiles();
            expect(!dart->content_state.leg_hits.get().empty(),"dart missed initial sweep");
        }else for(auto& z:crowd){
            m.chain.damage.ash(CombatTarget::zombie(z));
            expect(z->body.ash.present(),"ordinary zombie should burn");
            z->body.ash.set(385.);
        }
        const auto elapsed=[](auto start){return std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();};
        const auto onset=elapsed(begin);
        std::vector<double> frames,encodes,draw_times;
        J states=J::array(),draw_hashes=J::array(),command_hashes=J::array();
        const auto screen=pg::new_surface(320,240,true);
        const auto replay=pm_native_animation::new_DrawReplay(Args{pg::pygame_module()});
        const auto point=V::func([](const Args& xy){
            return V::tuple({(xy.pos[0]-V(1440.))*V(.875),(xy.pos[1]-V(750.))*V(.875)});
        });
        typed72app::FrameProjection projection;
        size_t peak_poison=0,peak_particles=0;double hp_sum=0.;
        for(int step=0;step<36;++step){
            begin=std::chrono::steady_clock::now();
            m.scheduler.step();frames.push_back(elapsed(begin));
            begin=std::chrono::steady_clock::now();
            const auto frame=m.canvas.frame_json(m.canvas.frames.frame());
            encodes.push_back(elapsed(begin));
            uint64_t digest=14695981039346656037ull;
            for(unsigned char c:frame.dump())digest=(digest^c)*1099511628211ull;
            command_hashes.push_back(std::to_string(digest));
            if(name=="ash"){
                callm(screen,SY("fill"),Args{V::tuple({V(200.),V(165.),V(120.)})});
                std::vector<V> particles;
                for(const auto& command:m.canvas.frames.frame().commands)
                    if(command.transient&&command.primitive)particles.push_back(projection.command(command));
                begin=std::chrono::steady_clock::now();
                for(const auto& command:particles)
                    callm(replay,SY("_primitive"),Args{screen,command,point,V(.875)});
                draw_times.push_back(elapsed(begin));
                uint64_t hash=14695981039346656037ull;
                for(auto pixel:texture74::pixels(screen))hash=(hash^pixel)*1099511628211ull;
                draw_hashes.push_back({particles.size(),std::to_string(hash)});
            }
            size_t poisoned=0,ashes=0;hp_sum=0.;
            for(const auto& z:crowd){poisoned+=z->poison.poison.present();ashes+=z->body.ash.present();hp_sum+=z->body.hp;}
            peak_poison=std::max(peak_poison,poisoned);
            peak_particles=std::max(peak_particles,m.battle.runtime.particle_state.size());
            states.push_back({m.battle.heroes.tick,hp_sum,poisoned,ashes,m.battle.runtime.particle_state.size(),frame.at("commands").size()});
        }
        if(name!="ash")expect(peak_poison>30,"crowd poison coverage "+std::to_string(peak_poison)+" gas hits "+std::to_string(m.pvp75.gas_hits));
        else expect(peak_particles>30,"crowd ash debris");
        auto stats=[](std::vector<double> v){std::sort(v.begin(),v.end());return J{{"median_ms",v[v.size()/2]},{"p95_ms",v[size_t(.95*(v.size()-1))]},{"max_ms",v.back()}};};
        return J{{"units",crowd.size()},{"command_hashes",command_hashes},{"draw_hashes",draw_hashes},{"ash_raster",draw_times.empty()?J(nullptr):stats(draw_times)},{"trigger_ms",onset},{"step",stats(frames)},{"encode",stats(encodes)},{"steps_ms",frames},{"encoding_ms",encodes},{"states",states},{"peak_poison",peak_poison},{"peak_particles",peak_particles}};
    }));
    return rows;
}

J pvp79_r5_checks(){
    J rows=J::array();
    rows.push_back(scenario("r5.charmed_pogo",[](){
        Fixture f(decks({"plant:高坚果","secret:石果"},{"zombie:脑光墓碑","zombie:黑蹦蹦僵尸"}));auto& m=*f.match;
        auto pogo=f.zombie("黑蹦蹦僵尸",1400.);
        ZombieMotionFrame land;land.index=size_t(m.chain.zombie_index(pogo));land.collision=1;land.can_bite=false;
        auto plant=f.plant("石果子",1512.);land.cell=plant->cell;const double plant_hp=plant->hp.get();m.zombies.finish(land);
        near(plant_hp-plant->hp.get(),3.,"stonefruit stomp");
        pogo->source.charmed.set(0.);auto& heroes=m.battle.heroes;f.hero_at(Seat::zombie,2000.,960.);
        auto& target=heroes.hero(Seat::zombie).frame;target.hp.set(40.);heroes.sync_proxies();
        land.cell=player_flood_seed({2000.,960.},f.tile());m.zombies.finish(land);near(target.hp.get(),37.,"charmed stomp on zombie Dave");
        f.hero_at(Seat::zombie,2200.,960.);auto enemy=f.zombie("普通僵尸",2000.,-1.,960.);
        const double hp=enemy->body.hp;m.zombies.finish(land);near(hp-enemy->body.hp,30.,"charmed stomp on zombie");near(target.hp.get(),37.,"off-cell Dave");
        pogo->body.hand.clear();land.cell=player_flood_seed({2200.,960.},f.tile());m.zombies.finish(land);
        near(target.hp.get(),37.,"no pogo stick");
        J unit_hits=J::array();
        for(bool black:{false,true})for(bool charmed:{false,true}){
            const double x=2500.+(black?320.:0.)+(charmed?130.:0.);
            auto attacker=f.zombie(black?"黑蹦蹦僵尸":"蹦蹦僵尸",x);
            auto friend_unit=f.zombie("普通僵尸",x);auto victim=f.zombie("普通僵尸",x);
            if(charmed){attacker->source.charmed.set(0.);friend_unit->source.charmed.set(0.);}
            else victim->source.charmed.set(0.);
            land.index=size_t(m.chain.zombie_index(attacker));land.cell=player_flood_seed({x,960.},f.tile());
            const auto friend_hp=friend_unit->body.hp,old_hp=victim->body.hp;
            const auto owner=charmed?Seat::plant:Seat::zombie;
            HeroContext action(heroes,{charmed?Seat::zombie:Seat::plant,owner,CombatPhase::zombies,source_ref(attacker),{}});
            m.zombies.finish(land);
            near(friend_unit->body.hp,friend_hp,"friendly stomp");
            near(old_hp-victim->body.hp,black?30.:10.,"opposing zombie stomp");
            unit_hits.push_back({{"black",black},{"charmed",charmed},{"damage",old_hp-victim->body.hp}});
        }
        return J{{"hero",3},{"stonefruit",3},{"opposing_zombies",unit_hits}};
    }));
    rows.push_back(scenario("r5.card_values",[](){
        Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        auto card=[&](std::string key,std::vector<std::string> secrets,double cost,double cd){
            const auto actual=m.catalog.resolve(key,secrets);
            V chosen=V::list();for(const auto& s:secrets)chosen.append(V(s));
            const auto shown=pm_catalog::f_actual_card(Args{V(key),chosen});
            near(actual.cost,cost,key+" runtime cost");near(rd(shown,V("cost")).num(),cost,key+" displayed cost");
            near(actual.cooldown,cd,key+" runtime CD");near(rd(shown,V("cooldown")).num(),cd,key+" displayed CD");
        };
        card("plant:火炬树桩",{},100,28);card("plant:火炬树桩",{"secret:蓝火"},150,28);
        card("zombie:钩索僵尸",{},100,24);card("zombie:钩索僵尸",{"zsecret:船锚","zsecret:加急"},150,19.2);
        card("plant:石块",{},0,24);card("plant:草坪",{},25,28);card("plant:咖啡豆",{"secret:咖啡"},0,3);
        for(const auto& [key,secret]:std::vector<std::pair<std::string,std::string>>{{"plant:窝瓜","secret:压顶"},{"plant:毁灭菇","secret:核平"}}){
            const auto base=m.catalog.resolve(key,std::vector<std::string>{"secret:速植"});
            card(key,{secret,"secret:速植"},base.cost,base.cooldown*.75);
        }
        card("zombie:蹦蹦僵尸",{"zsecret:加急","zsecret:蹦蹦"},m.catalog.resolve("zombie:蹦蹦僵尸").cost,28*.8*.75);
        const auto old_cd=m.catalog.resolve("zombie:脑光墓碑").cooldown;
        near(m.catalog.resolve("zombie:脑光墓碑",std::vector<std::string>{"zsecret:加急"}).cooldown,old_cd,"grave unaffected by rush");
        return J{{"catalog_and_runtime",10},{"grave_exception",true}};
    }));
    rows.push_back(scenario("r5.hidden_soilless",[](){
        for(bool duo:{false,true})for(bool carried:{false,true}){
            J d=decks({"plant:坚果"},{"zombie:脑光墓碑"});if(carried)d["plant"].push_back("secret:无土栽培");
            if(duo){d["plant2"]=d["plant"];d["zombie2"]=d["zombie"];}
            Fixture f(d,{{"mode",duo?"duo":"duel"}});auto& m=*f.match;
            for(auto side:{Seat::plant,Seat::plant2}){
                if(!duo&&side==Seat::plant2)continue;
                int col=12+seat_index(side)*4;
                m.battle.terrain.native_at(18,col).block.set("空");m.battle.terrain.native_at(19,col).block.set("石");
            }
            m.sync_terrain();
            if(!carried)expect(!deploy(f,Seat::plant,"plant:坚果",12.5*f.tile(),18.5*f.tile(),1).empty(),"stone before deathmatch");
            m.room_rules.deathmatch_seconds=0.;m.scheduler.step();expect(m.room.deathmatch,"entered deathmatch");
            const auto& effective=*m.tick_state.native_secrets;
            expect(std::count(effective.begin(),effective.end(),"无土栽培")==1,"effective once");
            for(auto side:{Seat::plant,Seat::plant2}){
                if(!duo&&side==Seat::plant2)continue;
                const auto& deck=m.deployment.players[seat_index(side)].deck;
                expect(std::count(deck.begin(),deck.end(),"secret:无土栽培")==int(carried),"hidden grant changed slots");
                const int col=12+seat_index(side)*4;
                const auto err=deploy(f,side,"plant:坚果",(col+.5)*f.tile(),18.5*f.tile(),1);
                expect(err.empty(),"stone placement "+err);
            }
        }
        return J{{"modes",2},{"carried_and_absent",true}};
    }));
    rows.push_back(scenario("r5.hero_defences",[](){
        Fixture f(decks({"plant:咖啡豆","secret:咖啡","secret:转向","secret:抖M"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        auto& h=m.battle.heroes;auto& hero=h.hero(Seat::plant);auto& p=*h.players[seat_index(Seat::plant)];
        auto hostile=std::make_shared<AttackSource>();hostile->owner.set("zombie");
        auto hit=[&](double hp,double damage,double down){hero.frame.hp.set(hp);hero.frame.down.set(0.);
            HeroContext context(h,{Seat::plant,Seat::zombie,CombatPhase::content,hostile,{}});
            near(h.damage(Seat::plant,damage,HeroHit::content),damage,"incoming damage");near(hero.frame.down.get(),down,"knockdown");};
        hit(21,1,1);hit(20,1,0);
        hero.frame.hp.set(40.);hero.frame.down.set(0.);hero.frame.facing.set(1.);hero.frame.position.get()->vx=-2.;p.move=-1;
        const std::array plant_only{Seat::plant};m.hero_phase.advance(plant_only);
        near(hero.frame.facing.get(),-1.,"Dave turned left");const auto expiry=hero.turn_guard_until_tick;expect(expiry==h.tick+500,"turn expiry");
        ++h.tick;m.hero_phase.advance(plant_only);expect(hero.turn_guard_until_tick==expiry,"same facing refreshed");
        h.tick=expiry-1;hit(40,2,0);h.tick=expiry;hit(40,2,1);
        HeroRecovery recovery(m.battle,m.resources,m.sight);auto& money=m.resources.accounts[seat_index(Seat::plant)];
        for(double start:{10.,130.}){
            hero.previous_hp.set(40.);hero.frame.hp.set(39.);h.time=start;const auto old=money.balance;
            recovery.masochist(Seat::plant);near(money.balance-old,20.,"hurt sunlight");
            h.time=start+1.99;recovery.masochist(Seat::plant);near(money.balance-old,20.,"reward cooldown");
            h.time=start+2.;recovery.masochist(Seat::plant);near(money.balance-old,40.,"reward ready");
        }
        return J{{"turn_ticks",500},{"coffee_hp_boundary",20},{"sun_per_hit",20}};
    }));
    rows.push_back(scenario("r5.last_stand_and_graves",[](){
        Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zsecret:遗骸","zsecret:最后攻势"}));auto& m=*f.match;auto& h=m.battle.heroes;
        auto lock=[&](double seconds){auto z=m.spawn_remnant({1260.,960.});const auto before=z->body.hp;
            auto hit=m.battle.protection.amount(z->damage_target(),before+20.);near(before-hit,.01,"relic floor");
            near(z->protection.relic_until.get()-h.tick,seconds*250.,"relic duration");};
        lock(3.);m.battle.protection.deathmatch=true;lock(60.);m.battle.protection.deathmatch=false;
        auto source=std::make_shared<AttackSource>();source->owner.set("plant");
        h.hero(Seat::zombie).frame.hp.set(40.);
        {HeroContext scope(h,{Seat::zombie,Seat::plant,CombatPhase::content,source,{}});
         h.damage(Seat::zombie,999.,HeroHit::content);}
        auto& frame=h.hero(Seat::zombie).frame;near(frame.hp.get(),1.,"last stand floor");
        const double start=h.time;lock(60.);h.time=start+59.999;h.step_last_stand();near(frame.hp.get(),1.,"premature expiry");
        h.time=start+60.;h.step_last_stand();near(frame.hp.get(),0.,"last stand expiry");
        return J{{"normal_relic_seconds",3},{"deathmatch_and_last_stand_seconds",60}};
    }));
    rows.push_back(scenario("r5.phototherapy",[](){
        Fixture f(decks({"plant:路灯花","secret:光疗"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;auto& h=m.battle.heroes;const double tile=f.tile();
        expect(m.placement_view.player_card(Seat::plant,"plant:路灯花").allow_air.or_missing(false),"air card");
        const double x=20.5*tile,y=12.5*tile;const auto err=deploy(f,Seat::plant,"plant:路灯花",x,y,1);
        expect(err.empty(),"air placement "+err);
        auto it=std::find_if(m.battle.plant_roster->begin(),m.battle.plant_roster->end(),[](const auto& p){return p->kind=="路灯花";});
        expect(it!=m.battle.plant_roster->end(),"light source");auto lamp=*it;near(lamp->hp.get(),18.,"lantern health");
        auto a=f.zombie("普通僵尸",x,-1.,y+tile),b=f.zombie("普通僵尸",x+3.*tile,-1.,y+tile),out=f.zombie("普通僵尸",x+4.*tile,-1.,y+tile);
        auto ally=f.zombie("普通僵尸",x,-1.,y+tile);ally->source.charmed.set(true);ally->source.owner.set("plant");
        const double hp=a->body.hp,ally_hp=ally->body.hp;f.hero_at(Seat::zombie,x,y+tile);h.hero(Seat::zombie).frame.hp.set(40.);h.sync_proxies();
        const auto t=h.tick;m.content_lantern.pulses();h.tick=t+249;m.content_lantern.pulses();near(a->body.hp,hp,"early aura");
        for(int n=1;n<=2;++n){
            h.tick=t+250*n;m.content_lantern.pulses();m.content_lantern.pulses();
            near(a->body.hp,hp-2*n,"center");near(b->body.hp,hp-2*n,"edge");near(out->body.hp,hp,"outside");
            near(ally->body.hp,ally_hp,"friendly");near(h.hero(Seat::zombie).frame.hp.get(),40.-2*n,"full hero damage");
        }
        return J{{"period_ticks",250},{"damage",2},{"healthy_allies_only",true}};
    }));
    rows.push_back(scenario("r5.hybrid_and_cactus",[](){
        Fixture f(decks({"plant:仙人掌","secret:尖刺","secret:硬化","secret:豌豆杂交"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;auto& h=m.battle.heroes;
        const auto plain=m.catalog.resolve("plant:仙人掌",std::vector<std::string>{"secret:硬化"}).hp.get();
        auto cactus=f.plant("仙人掌");near(cactus->hp.get(),plain*2.,"spawn health");near(m.placement_view.player_card(Seat::plant,"plant:仙人掌").hp.get(),cactus->hp.get(),"shown health");
        for(auto kind:{"豌豆射手","寒冰射手","双发射手","机枪射手","裂荚射手","原始豌豆射手","三向射手"}){
            bool enhanced=std::string(kind)!="三向射手";
            auto target=f.zombie("普通僵尸");
            auto e=std::make_shared<Entity>("豌豆",1.,Motion{});
            e->source.plant_kind.set(kind);e->source.owner.set("plant");if(std::string(kind)=="原始豌豆射手")e->source.content.set(kind);
            const auto src=source_ref(e);HeroContext context(h,{Seat::zombie,Seat::plant,CombatPhase::entities,src,{}});
            const double base=std::string(kind)=="原始豌豆射手"?30.:10.;const auto hp=target->body.hp;
            m.content_damage.hit(size_t(m.chain.zombie_index(target)),1.,10.);near(hp-target->body.hp,base*(enhanced?1.25:1.),kind);
            h.hero(Seat::zombie).frame.hp.set(40.);
            near(h.damage(Seat::zombie,4.,HeroHit::content),enhanced?5.:4.,"hero bonus");
        }
        return J{{"precursors",6},{"cactus_hp",cactus->hp.get()}};
    }));
    return rows;
}
