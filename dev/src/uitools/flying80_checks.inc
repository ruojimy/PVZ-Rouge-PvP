// Exercise the same placement, command and simulation paths as a match.
J flying80_checks(){
    const ColdCatalog catalog;
    const auto base=battle_from_scenario({{"fixture_flat",true},{"seed",76301}});
    const auto terrain=getattr(base.battle,SY("map")),rules=getattr(base.battle,SY("rules"));
    J result=J::array();
    std::vector<std::string> shells={"plant:南瓜头"},secrets;
    for(const auto& card:catalog.data().cards){
        if(card.behavior=="vine" && card.selectable)shells.push_back(card.id);
        if(card.id.starts_with("secret:"))secrets.push_back(card.id);
    }
    std::vector<std::pair<std::string,std::string>> forms;
    for(const auto& card:catalog.data().cards){
        if(!card.selectable || !card.id.starts_with("plant:"))continue;
        if(catalog.actual(card.id,{}).allow_air.or_missing(false))forms.emplace_back(card.id,"");
        else for(const auto& secret:secrets){
            const std::array book={secret};
            if(catalog.actual(card.id,book).allow_air.or_missing(false))forms.emplace_back(card.id,secret);
        }
    }
    for(const auto& [host,book]:forms)for(bool dense:{false,true})for(bool copy:{false,true}){
        const auto id=host+"/"+book+"/"+(dense?"dense":"single")+"/"+(copy?"copy":"direct");
        result.push_back(scenario(id,[&](){
            J deck=shells;deck.push_back(host);deck.push_back("plant:模仿者");
            if(!book.empty())deck.push_back(book);
            if(dense)deck.push_back("secret:密植");
            Fixture f(decks(deck,{"zombie:飞贼僵尸","zombie:脑光墓碑"}),{{"clear_cooldowns",true},{"rules",{{"plant_slots",20}}}});
            auto& m=*f.match;
            for(auto seat:{Seat::plant,Seat::zombie}){
                m.fixture_player(seat,{{"resource",10000}});
                m.room.players[seat_index(seat)].test_zero_cooldown=true;
            }
            const bool ephemeral=host=="plant:幽灵辣椒" || host=="plant:三叶草";
            const bool stealable=!ephemeral && book!="secret:水兵";
            auto site=[&](int col){return Point{(col+.5)*f.tile(),10.5*f.tile()};};
            auto put=[&](const std::string& key,Point pos,bool imitate=false){
                return m.cold_deployment.deploy(Seat::plant,key,pos,{},imitate?std::optional(host):std::nullopt,1.);
            };
            auto plant_host=[&](Point at){
                const auto error=put(copy?"plant:模仿者":host,at,copy);
                expect(error.empty(),"host: "+error);
            };
            auto live=[&](int col,bool shell)->PlantRef{
                for(const auto& p:*m.battle.plant_roster){
                    if(p->cell==Cell{10,col} && pvp_shell(*p)==shell && p->hp.or_missing(0.)>0. && !p->dead.present()
                        && p->source.content.or_missing("")!="抓人草触手")return p;
                }
                return {};
            };
            auto balance=[&](Seat seat){return m.resources.accounts[seat_index(seat)].balance;};
            auto preview=[&](){
                m.publish(true);
                auto snapshot=py::json_loads(V(m.snapshot_json(false,true).dump()));
                typed72app::ValueSnapshotSink sink;
                typed72app::project_metadata(m,sink);
                const auto field=V("native_placement_state");
                expect(rd(snapshot,field)==rd(sink.result(),field),"streamed placement differs from wire snapshot");
                setitem(snapshot,field,rd(sink.result(),field));
                return pm_preview::new_PreviewBattle(Args({snapshot,terrain,rules},{{SY("bridge"),base.bridge}}));
            };
            auto predict=[&](const V& view,const std::string& side,const std::string& key,Point p){
                return callm(view,SY("placement"),Args{V(side),V(key),V(p.x),V(p.y)});
            };
            auto raise=[&](int col){
                auto unit=live(col,false);expect(bool(unit),"no live teleport target");
                NativeCommand cmd{NativeCommandKind::teleport};cmd.target=sval(unit->source.id.get());
                m.room.players[seat_index(Seat::plant)].teleport_ready_at=0.;
                const auto err=m.native_commands.apply(Seat::plant,cmd);expect(err.empty(),"air teleport: "+err);
                const auto& p=*m.battle.heroes.hero(Seat::plant).frame.position.get();
                near(p.x,site(col).x,"teleport x");near(p.y,11*f.tile(),"teleport y");
            };
            auto thief=[&](int col){
                return m.cold_deployment.placement(Seat::zombie,"zombie:飞贼僵尸",site(col),{},{});
            };
            auto shovel=[&](int col,bool inner){
                const auto p=site(col);NativeCommand cmd{NativeCommandKind::shovel};
                cmd.x=dval(p.x);cmd.y=dval(p.y);cmd.right.state=InputFieldState::value;cmd.right.value=inner;
                const auto err=m.native_commands.apply(Seat::plant,cmd);expect(err.empty(),"shovel: "+err);
            };
            plant_host(site(8));
            raise(8);
            expect(thief(8).plan.has_value()==stealable,"thief on uncovered host");
            auto remote=predict(preview(),"zombie","zombie:飞贼僵尸",site(8));
            expect(!remote.idx(0).truthy()==stealable,"peer thief preview: "+py_str(remote.idx(0)));
            const auto spent=balance(Seat::plant);
            const int limit=dense?3:1;
            for(int n=1;n<limit;++n)plant_host(site(8));
            const auto balance_at_limit=balance(Seat::plant);
            expect(!put(copy?"plant:模仿者":host,site(8),copy).empty(),"body limit bypassed");
            near(balance(Seat::plant),balance_at_limit,"failed placement charged");
            near(spent-balance_at_limit,(limit-1)*m.placement_view.player_card(Seat::plant,copy?"plant:模仿者":host).cost,"stack charge");
            J layers=J::array();int col=13;
            for(const auto& shell:shells){
                plant_host(site(col));
                const auto before=balance(Seat::plant);
                auto remote_shell=predict(preview(),"plant",shell,site(col));
                expect(!remote_shell.idx(0).truthy()==!ephemeral,shell+" peer shell preview: "+py_str(remote_shell.idx(0)));
                const auto err=put(shell,site(col));
                expect(err.empty()==!ephemeral,shell+" shell placement: "+err);
                if(!ephemeral){
                    near(before-balance(Seat::plant),m.placement_view.player_card(Seat::plant,shell).cost,"shell cost");
                    for(const auto& other:shells){
                        const auto plan=m.cold_deployment.placement(Seat::plant,other,site(col),{},{});
                        expect(!plan.plan && (plan.error.find("保护壳")!=std::string::npos || plan.error.find("南瓜头或藤蔓")!=std::string::npos),shell+" double layer "+other+" "+plan.error);
                    }
                    const auto with_shell=preview();
                    auto again=predict(with_shell,"plant",shell,site(col));
                    expect(again.idx(0).truthy(),shell+" peer accepted second shell");
                    const auto selected=predict(with_shell,"zombie","zombie:飞贼僵尸",site(col));
                    expect(!selected.idx(0).truthy() && py_str(rd(selected.idx(1),V("thief_target")))==live(col,true)->source.id.get(),"peer thief selected wrong layer");
                    const auto locked=thief(col);
                    expect(locked.plan && locked.plan->thief_target==live(col,true)->source.id.get(),"thief should target outer layer");
                }else near(balance(Seat::plant),before,"rejected shell charged");
                layers.push_back({{"card",shell},{"accepted",err.empty()}});
                col+=4;
            }
            if(book=="secret:水兵"){
                // A legal shell can be removed after the thief starts descending.
                // The protected body under it must never become the replacement victim.
                const int col=38;
                plant_host(site(col));
                const auto shell_error=put("plant:南瓜头",site(col));expect(shell_error.empty(),shell_error);
                const auto drop=m.cold_deployment.deploy(Seat::zombie,"zombie:飞贼僵尸",site(col),{},{},-1.);
                expect(drop.empty(),"thief must be allowed to target the pumpkin: "+drop);
                shovel(col,false);
            }
            f.run(350);
            auto body=live(8,false);expect(bool(body),"host vanished");
            if(copy)expect(body->kind!="模仿者","copy did not transform");
            raise(8);
            expect(thief(8).plan.has_value()==stealable,"thief after copy or tick");
            col=13;
            for(const auto& shell:shells){
                expect(bool(live(col,false)),shell+" host vanished after ticks");
                expect(bool(live(col,true))==!ephemeral,shell+" shell lifetime");
                if(!ephemeral){
                    if(col==13){shovel(col,true);f.run(12);expect(!live(col,false)&&!live(col,true),"orphan shell survived");}
                    else {
                        shovel(col,false);f.run(12);expect(!live(col,true)&&live(col,false),"removing shell damaged host");
                    }
                }
                col+=4;
            }
            // Resolve the real card command even for rejected targets, and follow a successful thief into combat.
            f.hero_at(Seat::plant,3000.);
            m.publish(true);
            const auto before=balance(Seat::zombie);
            const auto steal=m.cold_deployment.deploy(Seat::zombie,"zombie:飞贼僵尸",site(8),{},{},-1.);
            expect(steal.empty()==stealable,"thief command: "+steal);
            near(before-balance(Seat::zombie),stealable?m.placement_view.player_card(Seat::zombie,"zombie:飞贼僵尸").cost:0.,"thief charge");
            if(stealable){
                std::vector<std::pair<PlantRef,double>> victims;
                for(const auto& p:*m.battle.plant_roster)if(p->cell==Cell{10,8})victims.emplace_back(p,p->hp.get());
                bool hit=false;
                for(int tick=0;tick<1600 && !hit;tick+=8){
                    f.run(8);
                    hit=std::any_of(victims.begin(),victims.end(),[](const auto& v){
                        return v.first->dead.present() || v.first->hp.get()<v.second;
                    });
                }
                expect(hit,"thief never hit its target");
            }
            if(book=="secret:水兵"){
                const auto protected_plant=live(38,false);expect(bool(protected_plant),"sailor host gone");
                const double hp=protected_plant->hp.get();f.run(1000);
                expect(live(38,false)==protected_plant,"sailor host stolen after shell removal");
                near(protected_plant->hp.get(),hp,"thief retargeted an exposed sailor host");
            }
            return J{{"host",host},{"book",book},{"dense",dense},{"copy",copy},{"body_limit",limit},{"teleport",true},{"peer_preview",true},
                     {"thief",stealable},{"ticks_before_shovel",350},{"layers",layers}};
        }));
    }
    return result;
}
