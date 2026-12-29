// PvP84 r2. Exercise the live match runtime as well as both card views.
J pvp84r2_checks(){
    J rows=J::array();
    rows.push_back(scenario("84r2.cards",[](){
        Fixture f(decks({"plant:地刺王","plant:旋转菠萝","plant:裂荚射手"},{"zombie:脑光墓碑","zombie:撑杆跳僵尸"}));
        auto& c=f.match->catalog;
        for(const auto& [key,cd]:std::map<std::string,int>{{"plant:裂荚射手",24},{"plant:旋转菠萝",48},
            {"zombie:克苏鲁之仆",48},{"zombie:撑杆跳僵尸",12},{"zombie:墓碑吞噬者僵尸",28}}){
            near(c.resolve(key,{}).cooldown,cd,key);
            near(pvp83::ui_field(key,"cooldown"),cd,key+" UI");
        }
        const std::vector<std::string> rush{"zsecret:加急"};
        near(c.resolve("zombie:克苏鲁之仆",rush).cooldown,38.4,"servant rush");
        near(pvp83::ui_field("zombie:克苏鲁之仆","cooldown",rush),38.4,"servant rush UI");
        near(c.resolve("zombie:撑杆跳僵尸",{}).cost,40.,"pole");
        near(pvp83::ui_field("zombie:撑杆跳僵尸","cost"),40.,"pole UI");
        near(c.resolve("plant:地刺王",{}).hp.get(),12.,"spikerock");
        near(pvp83::ui_field("plant:地刺王","hp"),12.,"spikerock UI");
        near(f.plant("地刺王")->hp.get(),12.,"spikerock spawn");
        for(int flags=0;flags<4;++flags){
            std::vector<std::string> secrets;
            if(flags&1)secrets.push_back("zsecret:大运！小子");
            if(flags&2)secrets.push_back("zsecret:坤坤");
            const double want=(flags&2?250.:200.)+(flags&1?50.:0.);
            near(c.resolve("zombie:投篮车僵尸",secrets).cost,want,"basket");
            near(pvp83::ui_field("zombie:投篮车僵尸","cost",secrets),want,"basket UI");
        }
        return J{{"spikerock",12},{"pole",40},{"cooldowns",5},{"basket",J::array({200,250,250,300})}};
    }));
    for(bool secret:{false,true}){
        rows.push_back(scenario(secret?"84r2.gatling.scatter":"84r2.gatling.basic",[=](){
            J z={"zombie:脑光墓碑","zombie:机枪僵尸"};std::vector<std::string> secrets;
            if(secret){z.push_back("zsecret:散弹攻击");secrets.push_back("zsecret:散弹攻击");}
            Fixture f(decks({"plant:向日葵"},z));auto& m=*f.match;
            const double defense=secret?16.:0.;
            auto unit=f.zombie("机枪僵尸");
            near(m.catalog.resolve("zombie:机枪僵尸",secrets).defense.or_missing(0.),defense,"defense catalog");
            if(secret)near(pvp83::ui_field("zombie:机枪僵尸","defense",secrets),defense,"defense UI");
            near(unit->body.defense.or_missing(0.),defense,"defense actual");
            const auto hp=unit->body.hp;
            near(hp,secret?200.:100.,"gatling hp");
            m.chain.damage.ordinary(CombatTarget::zombie(unit),1.,20.);
            near(hp-unit->body.hp,20.-defense*.5,"defense mitigation");
            return J{{"defense",defense},{"hp",hp},{"loss",hp-unit->body.hp}};
        }));
        rows.push_back(scenario(secret?"84r2.dancer.wild":"84r2.dancer.normal",[=](){
            J z={"zombie:脑光墓碑","zombie:舞王僵尸"};if(secret)z.push_back("zsecret:狂野舞步");
            Fixture f(decks({"plant:向日葵"},z));auto& m=*f.match;
            auto u=f.zombie("舞王僵尸");auto& tick=m.battle.heroes.tick;auto& dance=m.zombies56;
            auto& state=u->content56;const auto birth=tick;
            auto cycle=[&](){dance.gate(u);dance.finish(u);};
            tick=birth+7499;state.dance_clock.set(999.);cycle();
            auto kids=dance.children(u,secret);expect(kids.size()==4,"must summon before deadline");
            for(int i=0;i<3;++i)kids[i]->body.hp=0.;
            state.dancing.set(true);state.dance_clock.set(999.);
            tick=birth+7500;cycle();
            expect(!state.dancing.get()&&dance.children(u,secret).size()==1,"stop at 30s and keep living dancer");
            dance.deferred_dancer(scripted_spawn_origin(u),-4.,secret);
            expect(dance.children(u,secret).size()==1,"late queued summon");
            tick+=250;m.chain.damage.ordinary(CombatTarget::zombie(u),1.,0.);cycle();
            expect(!state.dancing.get(),"zero damage restarted dance");
            m.chain.damage.ordinary(CombatTarget::zombie(u),1.,1.);cycle();
            expect(state.dancing.get() && u->protection.reaper_hurt.get()==tick,"real damage did not restart dance");
            state.dance_clock.set(999.);cycle();
            expect(dance.children(u,secret).size()==4,"failed to refill after damage");
            tick+=7500;for(auto kid:dance.children(u,secret))kid->body.hp=0.;
            cycle();expect(!state.dancing.get(),"second idle period");
            return J{{"wild",secret},{"idle_ticks",7500},{"after_hit",4}};
        }));
        for(std::string kind:{"水","梯子块","传送带"}){
            rows.push_back(scenario("84r2.hazard."+kind+(secret?".resist":".normal"),[=](){
                J z={"zombie:脑光墓碑","zombie:普通僵尸"};if(secret)z.push_back("zsecret:远离诱惑");
                Fixture f(decks({"plant:三叶草"},z));auto& m=*f.match;auto& w=m.battle;
                const auto tile=f.tile();auto& cell=w.terrain.native_at(19,33);
                cell.block.set(kind=="传送带"?"空气":kind);cell.belt.set(kind=="传送带");m.sync_terrain();
                m.sight.water.at(19).at(33)=kind=="水";
                const std::array<Seat,2> seats{Seat::plant,Seat::zombie};
                auto& zombie=w.heroes.hero(Seat::zombie).frame;
                auto& plant=w.heroes.hero(Seat::plant).frame;
                for(auto seat:seats){f.hero_at(seat,33.5*tile,19.9*tile);w.heroes.hero(seat).frame.hp.set(40.);}
                const auto scale=secret?.5:1.;
                m.recovery.water_damage(seats,.999,true);
                near(zombie.hp.get(),40.,"early hazard");
                m.recovery.water_damage(seats,.001,true);
                near(zombie.hp.get(),40.-scale,"deathmatch");
                near(plant.hp.get(),39.,"plant must not receive reduction");
                m.recovery.water_damage(seats,2.,true);
                near(zombie.hp.get(),40.-3.*scale,"hazard clock");
                m.recovery.water_damage(seats,1.,false);
                near(zombie.hp.get(),40.-3.*scale,"outside deathmatch");
                auto clover=f.plant("三叶草",31.5*tile);clover->sleep.erase();
                auto wind=[&](){m.wind.before_plants();m.wind.after_plants();};
                for(int i=0;i<99;++i)wind();
                near(zombie.hp.get(),40.-3.*scale,"early clover");
                wind();
                near(zombie.hp.get(),40.-8.*scale,"clover on terrain");
                expect(zombie.position.get()->vx>0.,"clover push lost");
                near(plant.hp.get(),37.,"plant clover");
                return J{{"deathmatch",scale},{"clover",5.*scale},{"push",true}};
            }));
        }
    }
    rows.push_back(scenario("84r2.hazard.team",[](){
        J d=decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:普通僵尸","zsecret:远离诱惑"});
        d["plant2"]={"plant:向日葵"};d["zombie2"]={"zombie:脑光墓碑","zombie:普通僵尸"};
        Fixture f(d,J{{"mode","duo"}});auto& m=*f.match;
        const std::array<Seat,4> seats{Seat::plant,Seat::zombie,Seat::plant2,Seat::zombie2};
        auto& cell=m.battle.terrain.native_at(19,33);
        cell.block.set("梯子块");m.sync_terrain();
        for(auto seat:seats){f.hero_at(seat,33.5*f.tile(),19.9*f.tile());m.battle.heroes.hero(seat).frame.hp.set(40.);}
        m.recovery.water_damage(seats,1.,true);
        for(auto seat:seats)near(m.battle.heroes.hero(seat).frame.hp.get(),team_of(seat)==Seat::zombie?39.5:39.,"team hazard");
        return J{{"zombie2",39.5},{"plant2",39.}};
    }));
    return rows;
}
