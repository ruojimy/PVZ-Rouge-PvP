J pvp83r4_checks(){
    J rows=magnet83_checks();
    const auto modes=pvp83r4_modes_checks();
    for(const auto& test:modes)rows.push_back(test);
    rows.push_back(scenario("83r4.balance",[](){
        Fixture f(decks({"plant:金盏花","plant:磁力菇"},{"zombie:脑光墓碑"}));auto& c=f.match->catalog;
        near(c.resolve("plant:金盏花",{}).cooldown,16.,"marigold");
        near(c.resolve("plant:磁力菇",{}).cost,15.,"magnet");
        near(c.resolve("plant:磁力菇",{},{},true).cost,40.,"night");
        near(pvp83::ui_field("plant:金盏花","cooldown"),16.,"UI marigold");
        near(pvp83::ui_field("plant:磁力菇","cost"),15.,"UI magnet");
        return J{{"night",40},{"day",15},{"marigold",16}};
    }));
    rows.push_back(scenario("83r4.terrain",[](){
        const auto base=battle_from_scenario({{"fixture_flat",true},{"seed",76301}});
        const auto terrain=getattr(base.battle,SY("map")),rules=getattr(base.battle,SY("rules"));
        J results=J::array();const J peas={"plant:仙人掌","plant:冰冻生菜","plant:寒冰辣椒","plant:寒冰射手","plant:冰瓜投手","plant:寒冰菇","plant:土豆地雷","plant:坚果","plant:火爆辣椒"};
        for(std::string ground:{"沙","雪","石头"}){
            J deck=peas;deck.push_back("plant:模仿者");deck.push_back("plant:三向射手");
            
            Fixture f(decks(deck,{"zombie:脑光墓碑"}),{{"clear_cooldowns",true},{"rules",{{"plant_slots",12}}}});
            auto& m=*f.match;m.fixture_player(Seat::plant,{{"resource",9000}});
            int col=12;
            for(const auto& entry:deck){
                const auto key=entry.get<std::string>();
                if(key=="plant:模仿者"||key.starts_with("secret:"))continue;
                auto& floor=m.battle.terrain.native_at(20,col).block;floor.set(ground);
                const Point site{(col+.5)*f.tile(),19.5*f.tile()};++col;
                const bool wanted=(ground=="沙"&&key=="plant:仙人掌")||(ground=="雪"&&(key=="plant:冰冻生菜"||key=="plant:寒冰辣椒"||key=="plant:寒冰射手"||key=="plant:冰瓜投手"||key=="plant:寒冰菇"));
                auto valid=[&](const std::string& slot,std::optional<std::string> copy){
                    return m.cold_deployment.placement(Seat::plant,slot,site,{},copy).plan.has_value();
                };
                auto tile_data=rd(rd(rd(terrain,V("tiles")),V(20)),V(col-1));
                setitem(tile_data,V("kind"),V(ground));setitem(rd(tile_data,V("native")),V("方块"),V(ground));
                const auto preview=pm_preview::new_PreviewBattle(Args({py::json_loads(V(m.snapshot_json(false,true).dump())),terrain,rules},{{SY("bridge"),base.bridge}}));
                const auto check_preview=[&](const std::string& slot,const V& copy){
                    const auto r=callm(preview,SY("placement"),Args{V("plant"),V(slot),V(site.x),V(site.y),V::none(),copy});
                    expect(!r.idx(0).truthy()==wanted,key+" peer "+slot+": "+py_str(r.idx(0)));
                };
                check_preview(key,V::none());check_preview("plant:模仿者",V(key));
                expect(valid(key,{})==wanted,key+" direct");
                expect(valid("plant:模仿者",key)==wanted,key+" copy");
                if(wanted){
                    floor.set("空");expect(!valid(key,{}),"hybrid floating "+key);floor.set(ground);
                    const auto err=m.cold_deployment.deploy(Seat::plant,key,site,{},{},1.);expect(err.empty(),key+err);
                    expect(!valid("plant:模仿者",key),"occupied cell "+key);
                }
                results.push_back({{"plant",key},{"ground",ground},{"legal",wanted}});
            }
        }return J{{"cases",results}};
    }));
    return rows;
}
