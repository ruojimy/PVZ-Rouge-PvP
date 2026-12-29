J timeout81_checks(){
    J rows=J::array();
    rows.push_back(scenario("81.host_deadline",[](){
        auto bridge=pm_native_bridge::C_NativeBridge::m_from_marshaled(Args{});
        auto rules=py::copy(pm_catalog::RULES);
        pm_pvp61_ranked::f_apply_options(Args{rules,V(true),V(false)});
        auto room=pm_room::new_Room(Args{bridge,rules});
        callm(room,SY("set_mode"),Args{V("duo")});
        const std::array<const char*,4> seats={"plant","zombie","plant2","zombie2"};
        const std::array<const char*,4> peers={"host","peer-1","peer-2","peer-3"};
        for(size_t i=0;i<seats.size();++i){
            setitem(getattr(room,SY("members")),V(peers[i]),V(seats[i]));
            setitem(getattr(room,SY("connected")),V(peers[i]),V(true));
        }
        callm(room,SY("_start_bans"),Args{});
        int picks=0;
        try {
            for(int n=0;n<140;++n){
                const auto act=callm(room,SY("_draft_action"),Args{});
                if(!act.truthy())break;
                const auto before=getattr(room,SY("draft_index"));
                const auto deadline=getattr(room,SY("deadline"));
                setattr(room,SY("clock"),deadline);
                callm(room,SY("update"),Args{V(.01)});
                expect(getattr(room,SY("draft_index")).num()>before.num(),"room deadline did not advance");
                if(rd(act,V("kind"))==V("pick"))++picks;
            }
        }catch(const std::system_error& e){
            pvz::print_last_cpp_throw(stderr);
            throw std::runtime_error("host deadline native error "+std::to_string(e.code().value()));
        }
        expect(picks==28,"four seats must finish seven picks each");
        return J{{"automatic_picks",picks}};
    }));
    return rows;
}

J pvp81_checks(){
    J rows=J::array();
    rows.push_back(scenario("81.catalog_and_lantern",[](){
        for(bool reinforced:{false,true}){
            J zombies={"zombie:钢门普通僵尸","zombie:脑光墓碑"};
            if(reinforced)zombies.push_back("zsecret:僵王出品");
            Fixture f(decks({"plant:路灯花","secret:光疗"},zombies));
            auto& m=*f.match;
            near(m.catalog.resolve("zombie:海盗船长",{}).cooldown,32.,"captain");
            const auto info=pm_catalog::f_actual_card(Args{V("zombie:伴舞僵尸"),V::list()});
            expect(py_str(rd(info,V("description"))).find("移速 60")==std::string::npos,"stale dancer text");
            auto lamp=f.plant("路灯花");
            near(lamp->max_hp.get(),m.catalog.resolve("plant:路灯花",{}).hp.get(),"base HP");
            auto z=f.zombie("钢门普通僵尸",1512.);
            const double hand=z->body.hand_hp,hp=z->body.hp;
            expect(hand>0.,"door fixture");
            m.content_lantern.burn(lamp);
            near(z->body.hp,hp-(reinforced?0.:2.),"body after pulse");
            near(z->body.hand_hp,hand-(reinforced?.5:0.),"door after pulse with defense floor");
        }
        return J{{"captain_seconds",32},{"ordinary_door_body_damage",2},{"reinforced_door_damage",.5}};
    }));
    rows.push_back(scenario("81.flight_rest",[](){
        J results=J::array();
        for(const std::string host:{"芦笋战机","旋转菠萝"})for(int mask=0;mask<4;++mask){
            J plants={"plant:"+host,"plant:金盏花"},zombies={"zombie:普通僵尸","zombie:脑光墓碑"};
            if(mask&2)zombies.push_back("zsecret:威压");
            Fixture f(decks(plants,zombies));auto& m=*f.match;
            auto flyer=f.plant(host);const double tile=f.tile();
            if(mask&1)f.plant("金盏花",1512.+tile);
            f.hero_at(Seat::zombie,(flyer->cell.x+.5)*tile,(flyer->cell.y+1.5)*tile);
            const double factor=((mask&1)?.8:1.)*((mask&2)?1.15:1.);
            flyer->flying.mode.set("rest");flyer->flying.rest.set(100.);
            m.garden.configure_locked_secrets();
            m.garden.before_plants(m.path_rules.producers);
            near(flyer->aura_factor.get(),factor,"aura factor");
            m.flying.advance(flyer);
            near(flyer->flying.rest.get(),100.-1./factor,host);
            results.push_back({{"host",host},{"marigold",bool(mask&1)},{"pressure",bool(mask&2)},{"interval_factor",factor}});
        }
        return J{{"cases",results}};
    }));
    rows.push_back(scenario("81.defender_ceiling",[](){
        J runs=J::array();
        for(bool coop:{false,true})for(int stage:{1,19}){
            J cards=decks(J::array(),{"zombie:脑光墓碑","zombie:普通僵尸"});
            if(coop){cards["plant2"]=J::array();cards["zombie2"]=cards["zombie"];}
            J rules={{"pvp77_mode","izombie"},{"pvp78_coop_campaign",coop},{"pvp77_stage",stage},
                     {"pvp77_defenders",{"plant:向日葵","plant:金盏花","plant:豌豆射手","plant:南瓜头"}}};
            Fixture f(cards,{{"mode",coop?"duo":"duel"},{"rules",rules},{"fixture_flat",false},{"map","大楼"}});
            auto& m=*f.match;auto& s=m.battle.solo;
            expect(s.board_ready&&!s.objectives.empty(),"missing opening objectives");
            auto& roster=*m.battle.plant_roster;
            auto legal=[&](){for(const auto& p:roster)expect(p->cell.y>=4,"generated plant in first four rows");};
            legal();
            const auto opening=roster.size();
            s.refill=3;s.refill_step=1;s.refill_wait=0;
            s.refill_cells={{1,5},{2,6},{3,7}};
            advance_solo_board(m);legal();
            expect(roster.size()==opening&&s.refill==0,"forbidden refill survived");
            runs.push_back({{"coop",coop},{"stage",stage},{"opening",opening},{"denied_refill",3}});
        }
        return J{{"maps",runs}};
    }));
    rows.push_back(scenario("81.room_names",[](){
        auto game=battle_from_scenario({{"seed",81}});
        auto screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(1024),V(768)})});
        auto app=pm_app::new_Application(Args{pg::pygame_module(),screen,game.bridge});
        J samples=J::array();std::set<std::string> streams;
        for(int i=0;i<8;++i){
            auto room=pm_lobby_room::new_AIRoom(Args{app});
            auto rng=getattr(room,SY("rng"));auto used=V::list();J names=J::array();
            for(int j=0;j<3;++j){
                auto name=pm_lobby_room::f_ai_name(Args{rng,used});
                expect(!py::in(name,used),"duplicate name");py::m_append(used,name);names.push_back(py_str(name));
            }
            streams.insert(names.dump());samples.push_back(names);
        }
        expect(streams.size()>1,"all eight new rooms replayed the same names");
        return J{{"rooms",samples}};
    }));
    rows.push_back(scenario("81.duo_whole_sky",[](){
        J results=J::array();
        for(bool automatic:{false,true})for(Seat picker:{Seat::plant,Seat::plant2}){
            J d=decks({"plant:向日葵"},{"zombie:普通僵尸","zombie:脑光墓碑"});d["plant2"]={"plant:豌豆射手","plant:向日葵"};d["zombie2"]=d["zombie"];
            if(automatic)d["plant"].push_back("secret:阳光");
            Fixture f(d,{{"mode","duo"}});auto& m=*f.match;
            auto& heroes=m.battle.heroes;heroes.time=automatic?121.:10.;
            const Seat mate=picker==Seat::plant?Seat::plant2:Seat::plant;
            heroes.players[seat_index(picker)]->position={1480.,900.};heroes.players[seat_index(mate)]->position={500.,900.};
            const auto before=m.resources.accounts[seat_index(picker)].balance, other=m.resources.accounts[seat_index(mate)].balance;
            const auto id=m.resources.create(Seat::plant,25.,{1480.,870.},"sky");
            m.room.ai_subsidy_seats={Seat::plant2};
            m.resources.find(id)->shared.set(true);m.resources.settle(20.);
            near(m.resources.accounts[seat_index(picker)].balance,before+25.,"picker");
            near(m.resources.accounts[seat_index(mate)].balance,other,"teammate");
            expect(!m.resources.find(id),"drop remains");
            auto manual=m.resources.create(Seat::plant,25.,{800.,400.},"sky");
            m.resources.find(manual)->shared.set(true);
            m.resources.collect(manual,picker);m.resources.collect(manual,mate);
            near(m.resources.accounts[seat_index(picker)].balance,before+50.,"manual whole drop");
            near(m.resources.accounts[seat_index(mate)].balance,other,"duplicate pickup");
            results.push_back({{"recipient",seat_name(picker)},{"book",automatic},{"credit",25}});
        }
        return J{{"cases",results}};
    }));
    return rows;
}
