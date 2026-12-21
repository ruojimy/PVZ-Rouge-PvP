// PvP83 r2 targeted regression (2026-12-21). Included by pvp76r3_audit.cpp.

J pvp83r2_checks(){
    J rows=J::array();

    // 1) 8 card balance values, secret surcharges/cooldowns/HP, hook metal flag, and almanac texts.
    rows.push_back(scenario("83r2.catalog_and_texts",[](){
        Fixture f(decks({"plant:旋转芜菁","plant:弹簧草","plant:甜薯","plant:冰冻生菜","plant:三向射手"},{"zombie:脑光墓碑","zombie:矿工僵尸","zombie:黑蹦蹦僵尸","zombie:史莱姆僵尸","zombie:钩索僵尸"}));
        auto& m=*f.match;
        const std::vector<std::tuple<std::string,std::optional<double>,std::optional<double>>> expected{
            {"plant:旋转芜菁",90.,std::nullopt},
            {"plant:弹簧草",60.,std::nullopt},
            {"plant:甜薯",std::nullopt,60.},
            {"plant:冰冻生菜",std::nullopt,20.},
            {"plant:三向射手",std::nullopt,28.},
            {"zombie:黑蹦蹦僵尸",175.,std::nullopt},
            {"zombie:矿工僵尸",40.,28.},
            {"zombie:投篮车僵尸",200.,std::nullopt},
            {"zombie:史莱姆僵尸",std::nullopt,32.},
        };
        for(const auto& [key,cost,cd]:expected){
            const auto c=m.catalog.resolve(key,{});
            if(cost){
                near(c.cost,*cost,key+" cost");
                near(pvp83::ui_field(key,"cost"),*cost,key+" UI cost");
            }
            if(cd){
                near(c.cooldown,*cd,key+" cd");
                near(pvp83::ui_field(key,"cooldown"),*cd,key+" UI cd");
            }
        }
        // 多向红火: +75 sun on all three precursors.
        const std::vector<std::string> multi{"secret:三向蓝火"};
        for(const auto* key:{"plant:裂荚射手","plant:三向射手","plant:豌豆迫击炮"}){
            const double base=m.catalog.resolve(key,{}).cost;
            near(m.catalog.resolve(key,multi).cost,base+75.,std::string(key)+" multi_blue +75");
            near(pvp83::ui_field(key,"cost",multi),base+75.,std::string(key)+" UI multi_blue +75");
        }
        // 立棍: -25% cd on both pole vaulters; 狂野舞步: -25% cd on Dancing Zombie.
        const std::vector<std::string> pole{"zsecret:立棍！小子"},dance{"zsecret:狂野舞步"},ath{"zsecret:体育生"};
        for(const auto* key:{"zombie:撑杆跳僵尸","zombie:黑撑杆僵尸"}){
            const double base=m.catalog.resolve(key,{}).cooldown;
            near(m.catalog.resolve(key,pole).cooldown,base*.75,std::string(key)+" pole cd -25%");
            near(pvp83::ui_field(key,"cooldown",pole),base*.75,std::string(key)+" UI pole cd -25%");
        }
        {
            const double base=m.catalog.resolve("zombie:舞王僵尸",{}).cooldown;
            near(m.catalog.resolve("zombie:舞王僵尸",dance).cooldown,base*.75,"dancing cd -25%");
            near(pvp83::ui_field("zombie:舞王僵尸","cooldown",dance),base*.75,"dancing UI cd -25%");
        }
        // 体育生: +50% HP on all 4 precursors in catalog & UI.
        for(const auto* key:{"zombie:撑杆跳僵尸","zombie:橄榄球僵尸","zombie:黑撑杆僵尸","zombie:黑橄榄僵尸"}){
            const double base=m.catalog.resolve(key,{}).hp.get();
            near(m.catalog.resolve(key,ath).hp.get(),base*1.5,std::string(key)+" athlete HP +50%");
            near(pvp83::ui_field(key,"hp",ath),base*1.5,std::string(key)+" UI athlete HP +50%");
        }
        // 投篮车僵尸: 200 base, +50 with 大运！小子 (250), 300 with 坤坤, 350 with 坤坤 + 大运！小子.
        const std::vector<std::string> sprint{"zsecret:大运！小子"},kunkun{"zsecret:坤坤"},both{"zsecret:坤坤","zsecret:大运！小子"};
        near(m.catalog.resolve("zombie:投篮车僵尸",sprint).cost,250.,"catapult + 大运 = 250");
        near(pvp83::ui_field("zombie:投篮车僵尸","cost",sprint),250.,"catapult + 大运 UI = 250");
        near(m.catalog.resolve("zombie:投篮车僵尸",kunkun).cost,300.,"catapult + 坤坤 = 300");
        near(pvp83::ui_field("zombie:投篮车僵尸","cost",kunkun),300.,"catapult + 坤坤 UI = 300");
        near(m.catalog.resolve("zombie:投篮车僵尸",both).cost,350.,"catapult + 坤坤 + 大运 = 350");
        near(pvp83::ui_field("zombie:投篮车僵尸","cost",both),350.,"catapult + 坤坤 + 大运 UI = 350");
        expect(m.catalog.at("zombie:钩索僵尸").metal.or_missing(false),"hook zombie metal flag");
        // Almanac wording sanity checks.
        auto desc=[](const char* id){return py_str(rd(pm_catalog::f_actual_card(Args{V(id),V::list()}),V("description")));};
        auto brief=[](const char* id){return py_str(pm_almanac_text::f_brief(Args{pm_catalog::f_actual_card(Args{V(id),V::list()})}));};
        expect(desc("secret:补光").find("铲除")!=std::string::npos,"补光 desc");
        expect(desc("secret:三向蓝火").find("75")!=std::string::npos,"三向蓝火 desc");
        expect(desc("secret:豌豆杂交").find("25%")==std::string::npos&&brief("secret:豌豆杂交").find("伤害提升")==std::string::npos,"豌豆杂交 desc");
        expect(desc("zsecret:二手").find("60秒")!=std::string::npos,"二手 desc");
        expect(desc("zsecret:体育生").find("50%")!=std::string::npos,"体育生 desc");
        expect(desc("zsecret:狂暴").find("25%")!=std::string::npos&&desc("zsecret:狂暴").find("移速")!=std::string::npos,"狂暴 desc");
        expect(desc("zsecret:立棍！小子").find("25%")!=std::string::npos,"立棍 desc");
        expect(desc("zsecret:狂野舞步").find("25%")!=std::string::npos,"狂野舞步 desc");
        expect(desc("zsecret:豌豆").find("二段跳")==std::string::npos&&brief("zsecret:豌豆").find("二段跳")==std::string::npos,"豌豆 desc");
        expect(desc("zsecret:威压").find("豌豆")==std::string::npos,"威压 desc");
        expect(desc("zombie:钩索僵尸").find("钩子")!=std::string::npos&&desc("zsecret:船锚").find("钩子")!=std::string::npos,"hook desc");
        expect(desc("zsecret:坤坤").find("300")!=std::string::npos,"坤坤 desc");
        return J{{"balance_cards",9},{"multi_blue_surcharge",75},{"athlete_factor",1.5}};
    }));

    // 2) 补光秘籍: shoveling a plant (normal or basin) NEVER triggers supplement sun; zombie kill DOES.
    rows.push_back(scenario("83r2.supplement_no_shovel",[](){
        Fixture f(decks({"plant:坚果","plant:水盆","secret:补光"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;const double tile=f.tile();
        auto p1=f.plant("坚果",1512.);
        auto p2=f.plant("坚果",1512.+tile);
        auto b1=f.plant("水盆",1512.+tile*2.);
        m.sync_public();
        auto shovel_at=[&](double x,double y,bool right=false){
            NativeCommand c{NativeCommandKind::shovel};c.x=dval(x);c.y=dval(y);c.right.state=InputFieldState::value;c.right.value=right;
            return m.native_commands.apply(Seat::plant,c);
        };
        auto count_supplements=[&](){
            int n=0;
            for(const auto& rec:m.resources.records())if(rec.source=="native_producer")++n;
            return n;
        };
        const int before_drops=count_supplements();
        // Shovel normal plant p1 and basin b1 -> zero supplement sun.
        expect(shovel_at((p1->cell.x+.5)*tile,(p1->cell.y+.5)*tile).empty(),"shovel nut");
        expect(shovel_at((b1->cell.x+.5)*tile,(b1->cell.y+.5)*tile).empty(),"shovel basin");
        f.run(2);
        const int shoveled_supplements=count_supplements()-before_drops;
        expect(shoveled_supplements==0,"shoveling triggered 补光");
        // Kill p2 naturally (hp=0, dead set without shovel) -> supplement sun DOES emit.
        p2->hp.set(0.);p2->dead.set(DeathMarker(0.));
        f.run(2);
        const int killed_supplements=count_supplements()-before_drops;
        expect(killed_supplements==1,"zombie-killed plant did not trigger 补光: "+std::to_string(killed_supplements));
        return J{{"shoveled_supplements",shoveled_supplements},{"killed_supplements",killed_supplements}};
    }));

    // 3) 豌豆杂交: +25% damage removed; aiming & soil-free remain.
    rows.push_back(scenario("83r2.pea_hybrid_no_damage_bonus",[](){
        Fixture f(decks({"plant:豌豆射手","plant:裂荚射手","secret:豌豆杂交"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;auto& h=m.battle.heroes;
        for(const char* kind:{"豌豆射手","寒冰射手","双发射手","机枪射手","裂荚射手","原始豌豆射手"}){
            auto target=f.zombie("普通僵尸");
            auto e=std::make_shared<Entity>("豌豆",1.,Motion{});
            e->source.plant_kind.set(kind);e->source.owner.set("plant");
            if(std::string(kind)=="原始豌豆射手")e->source.content.set(kind);
            const auto src=source_ref(e);HeroContext ctx(h,{Seat::zombie,Seat::plant,CombatPhase::entities,src,{}});
            const double hp=target->body.hp,base=std::string(kind)=="原始豌豆射手"?30.:10.;
            m.content_damage.hit(size_t(m.chain.zombie_index(target)),1.,10.);
            near(hp-target->body.hp,base,std::string(kind)+" zombie damage");
            h.hero(Seat::zombie).frame.hp.set(40.);
            near(h.damage(Seat::zombie,4.,HeroHit::content),4.,std::string(kind)+" hero damage");
        }
        return J{{"multiplier",1.0}};
    }));

    // 4) 二手防具: dropped armor persists for 60s.
    rows.push_back(scenario("83r2.secondhand_60s",[](){
        Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:铁桶僵尸","zsecret:二手"}));
        auto& m=*f.match;
        auto z=f.zombie("铁桶僵尸",1700.);
        const double t0=m.battle.heroes.time;
        m.zruntime.on_armor_break(z,ArmorSlot::head,"铁桶",z->body.armor_hp);
        expect(m.zruntime.pickups.size()==1,"pickup created");
        near(m.zruntime.pickups.front().until-t0,60.,"pickup lifetime 60s");
        m.battle.heroes.time=t0+59.5;
        m.zruntime.step(1./30.);
        expect(m.zruntime.pickups.size()==1,"pickup vanished before 60s");
        m.battle.heroes.time=t0+60.5;
        m.zruntime.step(1./30.);
        expect(m.zruntime.pickups.empty(),"pickup lingered past 60s");
        return J{{"pickup_seconds",60.}};
    }));

    // 5) 体育生 (+50% HP & +50% speed) + 狂暴 (+25% speed in deathmatch) + strictly additive speed stacking.
    rows.push_back(scenario("83r2.athlete_berserk_additive_speed",[](){
        Fixture base_f(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        Fixture buff_f(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:普通僵尸","zsecret:体育生","zsecret:狂暴","zsecret:汇流"}));
        auto& bm=*base_f.match;auto& fm=*buff_f.match;
        const auto speed_factor=[](const ZombieRef& z){
            double sum=1.;for(const auto& [k,v]:z->patch.speed_factors)sum+=v;return sum;
        };
        for(const char* name:{"撑杆跳僵尸","橄榄球僵尸","黑撑杆僵尸","黑橄榄僵尸"}){
            auto zb=base_f.zombie(name);auto zf=buff_f.zombie(name);
            near(zf->body.hp,zb->body.hp*1.5,std::string(name)+" HP +50%");
            near(speed_factor(zf),1.5,std::string(name)+" athlete speed +50%");
        }
        auto pole=buff_f.zombie("撑杆跳僵尸",1600.);
        auto norm=buff_f.zombie("普通僵尸",1620.);
        const double pole_v_before=pole->native.move_speed.get(),norm_v_before=norm->native.move_speed.get();
        // Before deathmatch: 狂暴 adds 0 speed.
        fm.zruntime.step(1./30.);
        near(speed_factor(pole),1.5,"pre-dm pole factor");
        near(speed_factor(norm),1.0,"pre-dm norm factor");
        // Enter deathmatch: 狂暴 adds +0.25 ADDITIVELY -> pole 1.5 -> 1.75, norm 1.0 -> 1.25.
        fm.battle.protection.deathmatch=true;
        fm.zruntime.step(1./30.);
        near(speed_factor(pole),1.75,"dm pole additive 1.5+0.25=1.75");
        near(pole->native.move_speed.get(),pole_v_before*(1.75/1.5),"dm pole move_speed exact additive");
        near(speed_factor(norm),1.25,"dm norm 1.0+0.25=1.25");
        near(norm->native.move_speed.get(),norm_v_before*1.25,"dm norm move_speed exact");
        // Add 汇流 rally point right on them -> +0.25 ADDITIVELY -> pole 2.0, norm 1.5!
        fm.hero_flags.shared=Point{1600.,960.};
        fm.zruntime.step(1./30.);
        near(speed_factor(pole),2.0,"dm+rally pole additive 1.5+0.25+0.25=2.0");
        near(pole->native.move_speed.get(),pole_v_before*(2.0/1.5),"dm+rally pole move_speed");
        near(speed_factor(norm),1.5,"dm+rally norm additive 1.0+0.25+0.25=1.5");
        // Charmed zombie loses berserk speed boost.
        norm->source.charmed.set(200.);
        fm.zruntime.step(1./30.);
        near(speed_factor(norm),1.0,"charmed loses berserk+rally speed");
        return J{{"athlete_factor",1.5},{"athlete_plus_berserk",1.75},{"athlete_plus_berserk_plus_rally",2.0}};
    }));

    // 6) 豌豆秘籍 no longer forbids double jump (2 jumps alone, 3 jumps with 威压).
    rows.push_back(scenario("83r2.pea_secret_double_jump",[](){
        auto count_jumps=[](J zdeck,int want_public_cap){
            Fixture f(decks({"plant:向日葵"},std::move(zdeck)));auto& m=*f.match;
            expect(m.jump_cap(Seat::zombie)==want_public_cap,"public jump_cap mismatch");
            auto& h=m.battle.heroes.hero(Seat::zombie).frame;
            auto& p=*m.world.players[seat_index(Seat::zombie)];
            f.hero_at(Seat::zombie,1600.,700.);
            h.jump.set(0.);h.double_jump.set(0.);h.down.set(0.);
            const Seat seat=Seat::zombie;
            const std::span<const Seat> one(&seat,1);
            int jumped=0;
            for(int attempt=0;attempt<4;++attempt){
                f.hero_at(Seat::zombie,1600.,400.);
                while(h.double_jump.get()>0.){p.jump_held=false;p.jump_presses=0;m.hero_phase.advance(one);}
                p.jump_held=true;p.jump_presses=1;
                m.hero_phase.advance(one);
                if(h.jump.get()>double(jumped))jumped=int(h.jump.get());
                p.jump_held=false;p.jump_presses=0;
                m.hero_phase.advance(one);
            }
            return jumped;
        };
        const int pea_only=count_jumps({"zombie:脑光墓碑","zsecret:豌豆"},0);
        const int pea_pressure=count_jumps({"zombie:脑光墓碑","zsecret:豌豆","zsecret:威压"},3);
        expect(pea_only==2,"zsecret:豌豆 alone jump cap expected 2, got "+std::to_string(pea_only));
        expect(pea_pressure==3,"zsecret:豌豆+威压 jump cap expected 3, got "+std::to_string(pea_pressure));
        return J{{"pea_only_jumps",pea_only},{"pea_plus_pressure_jumps",pea_pressure}};
    }));

    // 7) 钩索僵尸 metal handheld "钩子": art, Magnet-shroom & Gold Magnet steal, skill disabled even with 船锚.
    rows.push_back(scenario("83r2.hook_metal_and_magnet",[](){
        // Verify atlas + face assets exist and render non-empty RGBA pixels.
        {
            V pg=pg::pygame_module();
            V screen=callm(pg::display_module(),Sym("set_mode"),Args{V::tuple({V(320),V(240)})});
            auto h=battle_from_scenario({{"seed",8320}});
            auto assets=callm(h.bridge,SY("combat_payload"),Args{}).idx(2);
            V renderer=pm_rendering::new_Renderer(Args{pg,screen,h.bridge,assets});
            for(const char* name:{"钩子","钩子-吸附"}){
                V art=callm(renderer,SY("artwork"),Args{V(name)});
                expect(!art.is_none(),std::string("renderer artwork missing: ")+name);
                const auto px=texture74::pixels(art);
                expect(!px.empty()&&std::any_of(px.begin(),px.end(),[](uint32_t c){return (c&0xffu)>0;}),std::string("empty pixels: ")+name);
                expect(std::filesystem::exists(u8p(std::string("图片/")+name+".png"))||std::filesystem::exists(u8p(std::string("build/Release/图片/")+name+".png")),std::string("native face missing: ")+name);
            }
            callm(h.battle,SY("close"),Args{});
        }
        // Control: Hook Zombie with intact hook fires normally and renders handheld "钩子".
        {
            Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:钩索僵尸"}));auto& m=*f.match;
            auto target=f.plant("坚果",1512.);
            auto hz=f.zombie("钩索僵尸",1512.+6.*f.tile(),-1.);hz->native.move_speed.set(.001);
            expect(hz->body.hand=="钩子"&&hz->body.hand_hp==0.,"hook zombie missing handheld metal hook");
            m.begin_frame(m.battle.heroes.tick);m.set_drawing(true);m.driver.run(true);
            const auto frame=m.canvas.frame_json(m.canvas.frames.frame()).dump();
            expect(frame.find("钩子")!=std::string::npos,"handheld hook not drawn");
            f.run(1600);
            expect(!m.battle.content_projectiles.shots.empty()||target->hp.get()<target->max_hp.get(),"hook zombie with hook failed to fire");
        }
        // Magnet-shroom & Gold Magnet steal hook -> skill lost BOTH with and without 船锚!
        J cases=J::array();
        for(const char* magnet_plant:{"磁力菇","吸金磁"})for(bool anchor:{false,true}){
            J zdeck={"zombie:脑光墓碑","zombie:钩索僵尸"};if(anchor)zdeck.push_back("zsecret:船锚");
            Fixture f(decks({std::string("plant:")+magnet_plant,"plant:坚果"},std::move(zdeck)));auto& m=*f.match;
            auto nut=f.plant("坚果",1512.);
            auto mag=f.plant(magnet_plant,1512.+3.*f.tile());mag->sleep.erase();mag->magnet.set(0.);
            auto hz=f.zombie("钩索僵尸",1512.+5.*f.tile(),-1.);hz->native.move_speed.set(.001);
            expect(hz->body.hand=="钩子","hook spawned without hook");
            f.run(20);
            expect(hz->body.hand.empty(),std::string(magnet_plant)+" failed to steal hook");
            bool attracted_ok=false;
            for(const auto& e:*m.battle.runtime.entities.list())
                if(e->kind=="钩子"&&e->service.attract.present()&&e->art_name.or_missing("")=="钩子-吸附")attracted_ok=true;
            expect(attracted_ok,std::string(magnet_plant)+" missing attracted 钩子-吸附 entity");
            // Advance well past 1500-tick hook cadence -> must NEVER fire hook!
            const double nut_hp=nut->hp.get();
            m.battle.content_projectiles.shots.clear();
            f.run(2200);
            expect(m.battle.content_projectiles.shots.empty()&&nut->hp.get()==nut_hp,
                   std::string("hook fired after steal (")+magnet_plant+(anchor?", anchor)":", plain)"));
            cases.push_back({{"magnet",magnet_plant},{"anchor",anchor},{"stolen",true},{"attracted_art","钩子-吸附"},{"fired_after_steal",false}});
        }
        return J{{"cases",cases}};
    }));

    // 8) Solo & Co-op I, Zombie: isolate 气球僵尸 & 海陆空, enforce 2s deploy interval on ALL zombies (strictly isolated).
    rows.push_back(scenario("83r2.izombie_isolation_and_2s_interval",[](){
        const auto& pools=solo77::campaign_pools();
        const auto in_pool=[&](const std::string& key){
            return std::any_of(pools.zombies.begin(),pools.zombies.end(),[&](const auto& c){return c.key==key;});
        };
        expect(!in_pool("zombie:气球僵尸"),"balloon leaked into IZ pool");
        expect(!in_pool("zsecret:海陆空"),"trinity leaked into IZ pool");
        // Regular co-op and lottery stay untouched.
        expect(pvp76r2::coop_secret_allowed("zsecret:海陆空"),"regular coop lost 海陆空");
        expect(std::find(pools.random_zombies.begin(),pools.random_zombies.end(),"zombie:气球僵尸")!=pools.random_zombies.end(),"lottery lost balloon");
        // Test both solo IZ and co-op IZ deploy interval & kernel guards.
        for(bool coop:{false,true}){
            J d=decks(J::array(),{"zombie:普通僵尸","zombie:路障僵尸","zombie:矿工僵尸","zombie:气球僵尸","zsecret:海陆空"});
            if(coop){d["plant2"]=J::array();d["zombie2"]={"zombie:普通僵尸","zombie:路障僵尸"};}
            J rules={{"pvp77_mode","izombie"},{"pvp78_coop_campaign",coop},{"pvp77_start_brain",1000},{"pvp78_start_brain2",1000}};
            Fixture f(d,J{{"mode",coop?"duo":"pve"},{"rules",rules}});
            auto& m=*f.match;auto& w=m.battle;const double tile=f.tile();
            const auto g=w.solo.graves.front();
            auto deploy=[&](Seat s,const char* card){
                NativeCommand cmd{NativeCommandKind::deploy};cmd.card=sval(card);
                cmd.x=dval((g.x+.5)*tile);cmd.y=dval((g.y+.5)*tile);
                cmd.facing.state=InputFieldState::value;cmd.facing.value=-1;
                return m.native_commands.apply(s,cmd);
            };
            // Balloon rejected by kernel in IZ, and 海陆空 does not activate in IZ.
            expect(!deploy(Seat::zombie,"zombie:气球僵尸").empty(),"kernel allowed balloon in IZ");
            auto diver=f.zombie("潜水僵尸");
            expect(std::none_of(diver->patch.speed_factors.begin(),diver->patch.speed_factors.end(),[](const auto& p){return p.first=="海陆空";}),"海陆空 activated in IZ");
            // First deploy succeeds, then ALL zombie cards for that seat have a 2s interval.
            expect(deploy(Seat::zombie,"zombie:普通僵尸").empty(),"opening IZ deploy failed");
            expect(deploy(Seat::zombie,"zombie:普通僵尸")=="正在冷却","same card not on 2s IZ interval");
            expect(deploy(Seat::zombie,"zombie:路障僵尸")=="正在冷却","other card not on 2s IZ interval");
            expect(deploy(Seat::zombie,"zombie:矿工僵尸")=="正在冷却","third card not on 2s IZ interval");
            // In co-op IZ, teammate seat2 is independent and can still deploy immediately, then gets its own 2s interval.
            if(coop){
                expect(deploy(Seat::zombie2,"zombie:路障僵尸").empty(),"coop IZ seat2 blocked by seat1");
                expect(deploy(Seat::zombie2,"zombie:普通僵尸")=="正在冷却","coop IZ seat2 not on 2s interval");
            }
            // At +1.9s still cooling; at +2.01s ready again!
            w.heroes.time+=1.9;
            expect(deploy(Seat::zombie,"zombie:路障僵尸")=="正在冷却","IZ interval ended before 2s");
            w.heroes.time+=0.11;
            expect(deploy(Seat::zombie,"zombie:路障僵尸").empty(),"IZ interval did not clear after 2s");
        }
        // Strict isolation: regular PvP duel is unaffected!
        {
            Fixture duel(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:普通僵尸","zombie:路障僵尸"}));
            auto& m=*duel.match;const auto zi=seat_index(Seat::zombie);
            m.resources.accounts[zi].balance=1000.;m.battle.heroes.players[zi]->cooldowns.clear();
            auto grave=duel.zombie("脑光墓碑",1600.);m.sync_public();
            const std::string gid=grave->source.id.get();
            auto deploy=[&](const char* card){
                NativeCommand cmd{NativeCommandKind::deploy};cmd.card=sval(card);cmd.grave=sval(gid);
                cmd.x=dval(1600.);cmd.y=dval(960.);cmd.facing.state=InputFieldState::value;cmd.facing.value=-1;
                return m.native_commands.apply(Seat::zombie,cmd);
            };
            expect(deploy("zombie:普通僵尸").empty(),"duel deploy 1");
            // In duel, 普通僵尸 has 12s cd and 路障僵尸 stays 0s (immediately deployable)!
            expect(deploy("zombie:路障僵尸").empty(),"duel second card wrongly locked by IZ interval");
        }
        return J{{"iz_pool_isolated",true},{"iz_interval_seconds",2.0},{"duel_isolated",true}};
    }));

    // 9) 投篮车僵尸: MUST NOT lock at 1 HP without zsecret:坤坤 (even when other zombie secrets are carried);
    //    WITH zsecret:坤坤, still locks at 1 HP until basketballs finish.
    rows.push_back(scenario("83r2.catapult_no_lock_without_kunkun",[](){
        // Case A: Zombie carries another secret (zsecret:加急), NO 坤坤 -> fatal hit kills catapult immediately.
        {
            Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:投篮车僵尸","zsecret:加急"}));
            auto& m=*f.match;
            auto cart=f.zombie("投篮车僵尸",1600.);
            expect(cart->protection.basketball.or_missing(0.)>0.,"cart starts with basketballs");
            const double dmg=m.battle.protection.amount({cart->body.hp,cart->body.hand,cart->source,cart->protection},cart->body.hp+500.);
            expect(dmg>=cart->body.hp,"catapult wrongly locked without 坤坤: dmg="+std::to_string(dmg)+" hp="+std::to_string(cart->body.hp));
            expect(!cart->protection.locked.or_missing(false),"catapult locked flag set without 坤坤");
        }
        // Case B: Zombie carries zsecret:坤坤 -> fatal hit locks at 1 HP until basketballs reach 0.
        {
            Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑","zombie:投篮车僵尸","zsecret:坤坤"}));
            auto& m=*f.match;
            auto cart=f.zombie("投篮车僵尸",1600.);
            const double hp=cart->body.hp;
            const double dmg=m.battle.protection.amount({cart->body.hp,cart->body.hand,cart->source,cart->protection},hp+500.);
            near(hp-dmg,1.,"坤坤 failed to lock catapult at 1 HP");
            expect(cart->protection.locked.or_missing(false),"坤坤 locked flag missing");
            cart->body.hp=1.;
            cart->protection.basketball.set(0.);
            m.zruntime.step(1./30.);
            expect(cart->protection.lock_done&&!cart->protection.locked.present(),"坤坤 lock did not clear after basketballs");
            const double lethal=m.battle.protection.amount({cart->body.hp,cart->body.hand,cart->source,cart->protection},50.);
            expect(lethal>=1.,"catapult stayed locked after lock_done");
        }
        return J{{"without_kunkun_locked",false},{"with_kunkun_locked",true}};
    }));

    // 10) Dual rally flags & non-following units (ordinary Snowman blue/command, Headhunt Snowman, Bungee, 2v2 team KunKun).
    rows.push_back(scenario("83r2.dual_rally_non_following_units",[](){
        // (a) Ordinary Snowman respects per-unit blue flag and command override in dual_rally.
        {
            Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:雪人僵尸","zombie:飞贼僵尸","zombie:稻草人"}));
            auto& m=*f.match;m.commands.shared=PathMode::attack_plants;int seq=200;
            const auto send=[&](J cmd){cmd["seq"]=++seq;return m.inputs.apply(Seat::zombie,decode_command(cmd));};
            auto nut=f.plant("坚果",1512.);(void)nut;
            auto yeti=f.zombie("雪人僵尸",1600.);
            auto bungee=f.zombie("飞贼僵尸",1650.);
            auto scarecrow=f.zombie("稻草人",1700.);
            expect(RallyPoints::can_group(m.battle,yeti),"ordinary snowman should be groupable");
            expect(!RallyPoints::can_group(m.battle,bungee),"bungee must not be groupable");
            expect(!RallyPoints::can_group(m.battle,scarecrow),"scarecrow must not be groupable");
            // Blue flag only + yeti assigned to blue -> gate() treats yeti as ordered (no nearest-plant override)!
            expect(send({{"type","rally"},{"color","blue"},{"x",1900},{"y",930}}).empty(),"place blue flag");
            expect(send({{"type","rally_group"},{"color","blue"},{"units",{yeti->source.id.get()}}}).empty(),"group yeti blue");
            m.september.gate(yeti);
            expect(!yeti->content.yeti_tracking.present(),"ordinary snowman on blue flag must not override to nearest plant");
            m.september.finish(yeti);
            expect(m.rally_destination(yeti).has_value(),"ordinary snowman on blue flag missing destination");
            // Red flag placed + yeti switched to command -> gate() chases nearest plant (not ordered by red flag)!
            expect(send({{"type","rally"},{"color","red"},{"x",900},{"y",930}}).empty(),"place red flag");
            expect(send({{"type","rally_group"},{"color","command"},{"units",{yeti->source.id.get()}}}).empty(),"group yeti command");
            m.september.gate(yeti);
            expect(yeti->content.yeti_tracking.present(),"command snowman must chase nearest plant even with red flag active");
            m.september.finish(yeti);
            expect(!m.rally_destination(yeti).has_value(),"command snowman must not have rally destination");
            expect(!m.rally_destination(bungee).has_value()&&!m.rally_destination(scarecrow).has_value(),"non-following units must have no rally destination");
        }
        // (b) Headhunt Snowman (斩首行动): never groupable and never stops at a rally flag.
        {
            Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:雪人僵尸","zsecret:斩首行动"}));
            auto& m=*f.match;int seq=300;
            const auto send=[&](J cmd){cmd["seq"]=++seq;return m.inputs.apply(Seat::zombie,decode_command(cmd));};
            auto head=f.zombie("雪人僵尸",1600.);
            expect(head->content.headhunt.or_missing(false),"headhunt flag missing");
            expect(!RallyPoints::can_group(m.battle,head),"headhunt snowman must not be groupable");
            expect(send({{"type","rally"},{"color","red"},{"x",1600},{"y",930}}).empty(),"red flag on headhunt");
            expect(!m.rally_destination(head).has_value(),"headhunt snowman got rally destination");
            expect(!m.snapshot_json(false)["rally_groups"].contains(head->source.id.get()),"headhunt snowman leaked into rally_groups");
        }
        // (c) 2v2 team-shared 坤坤: zombie carries 坤坤, zombie2 deploys catapult -> still ignores rally & follow!
        {
            J d=decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:投篮车僵尸","zsecret:坤坤"});
            d["plant2"]={"plant:坚果"};
            d["zombie2"]={"zombie:脑光墓碑","zombie:普通僵尸"};
            Fixture f(d,J{{"mode","duo"}});auto& m=*f.match;
            auto cart=f.zombie("投篮车僵尸",1600.);cart->source.seat=Seat::zombie2;
            m.hero_flags.by_seat[seat_index(Seat::zombie2)]=Point{1600.,930.};
            expect(!RallyPoints::can_group(m.battle,cart),"2v2 teammate 坤坤 catapult must not be groupable");
            expect(!m.rally_destination(cart).has_value(),"2v2 teammate 坤坤 catapult got rally destination");
        }
        return J{{"ordinary_snowman_dual_rally",true},{"headhunt_excluded",true},{"bungee_excluded",true},{"duo_team_kunkun_excluded",true}};
    }));

    return rows;
}
