// PvP84. Drive the same catalog, room commands, timers and widgets used by a match.
J pvp84_checks(){
    J rows=magnet83_checks();
    rows.push_back(scenario("84.catalog",[](){
        Fixture f(decks({"plant:小喷菇","secret:小喷","plant:大喷菇","secret:雷霆"},{"zombie:脑光墓碑"}));
        const auto& c=f.match->catalog;
        for(const auto& [k,value]:std::map<std::string,int>{{"plant:石块",15},{"plant:阳光藤蔓",25},
            {"zombie:潜水僵尸",15},{"zombie:黑路障僵尸",100},{"zombie:黑铁桶僵尸",150},{"zombie:毁灭菇僵尸",150}}){
            near(c.resolve(k,{}).cost,value,k);
            near(pvp83::ui_field(k,"cost"),value,k+" UI");
        }
        for(const auto& [k,value]:std::map<std::string,int>{{"plant:缠绕海草",12},{"zombie:潜水僵尸",8},
            {"zombie:海豚僵尸",8},{"zombie:黑撑杆僵尸",36}}){
            near(c.resolve(k,{}).cooldown,value,k);
            near(pvp83::ui_field(k,"cooldown"),value,k+" UI");
        }
        for(std::string k:{"plant:睡莲","plant:原始土豆地雷","plant:火炬树桩"}){
            near(c.resolve(k,{}).hp.get(),12.,k);
            near(pvp83::ui_field(k,"hp"),12.,k+" UI");
        }
        std::vector<std::string> secrets={"secret:小喷","secret:雷霆"};
        near(c.resolve("plant:大喷菇",secrets).hp.get(),12.,"thunder");
        near(pvp83::ui_field("plant:大喷菇","hp",secrets),12.,"thunder UI");
        near(c.resolve("plant:小喷菇",secrets).cost,0.,"puff day");
        near(c.resolve("plant:小喷菇",secrets,{},true).cost,25.,"puff night");
        near(pvp83::ui_field("plant:小喷菇","cost",secrets),0.,"puff UI");
        auto thunder=f.plant("大喷菇");
        near(thunder->hp.get(),12.,"spawned thunder");
        return J{{"thunder",thunder->kind},{"day",0},{"night",25}};
    }));
    rows.push_back(scenario("84.puff",[](){
        Fixture f(decks({"plant:小喷菇","secret:小喷"},{"zombie:脑光墓碑","zombie:普通僵尸"}));
        auto& m=*f.match;
        auto p=f.plant("小喷菇");p->sleep.erase();
        near(p->small_puff.get(),15.,"initial");
        p->small_puff.set(0.);
        const auto start=m.battle.heroes.tick;
        p->last_fired.set(double(start));
        f.run(500);near(p->small_puff.get(),0.,"wait");
        f.run(1000);near(p->small_puff.get(),7.5,"half");
        auto target=f.zombie("普通僵尸",1656.);
        p->shoot_cd.set(0.);
        f.run(1);
        expect(p->last_fired.get()>start+1500,"active shot did not reset timer");
        const auto partial=p->small_puff.get();
        near(partial,6.5075,"one mid-charge shot");
        target->body.hp=0.;
        // Scheduler advances a whole room frame at a time. Use actual native
        // elapsed ticks rather than assuming the last room frame ended mid-step.
        f.run(480);near(p->small_puff.get(),partial,"paused between bursts");
        f.run(1100);
        const auto active=m.battle.heroes.tick-p->last_fired.get()-500.;
        near(p->small_puff.get(),partial+active*15./2000.,"remaining time");
        f.run(70);near(p->small_puff.get(),15.,"full");
        return J{{"partial",partial},{"full",p->small_puff.get()}};
    }));
    rows.push_back(scenario("84.balloon",[](){
        Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑"}));
        auto& m=*f.match;
        auto& g=m.battle.heroes.hero(Seat::plant).frame;
        const NativeCommand cancel{NativeCommandKind::balloon_cancel};
        const auto wire=encode_generated_command(1,cancel);
        const auto parsed=std::get<NativeCommand>(decode_command(wire).payload);
        expect(parsed.kind==cancel.kind,"balloon command roundtrip");
        g.balloon.set(0.);m.native_commands.apply(Seat::plant,parsed);
        near(g.balloon.get(),0.,"unused balloon");
        g.hp.set(10.);g.down.set(12.);g.recovery.set(0.);g.balloon.set(10.);g.position.get()->vy=-2.;
        expect(m.native_commands.apply(Seat::plant,parsed).empty(),"cancel");
        near(g.balloon.get(),-1.,"spent");near(g.down.get(),12.,"down");near(g.position.get()->vy,0.,"rise");
        f.run(2);near(g.balloon.get(),-1.,"no refire");
        return J{{"command",wire}};
    }));
    rows.push_back(scenario("84.graves",[](){
        const V old=py_dict({{V("id"),V("old")},{V("x"),V(99)},{V("y"),V(125)}});
        const V fresh=py_dict({{V("id"),V("new")},{V("x"),V(7)},{V("y"),V(125)}});
        auto hits=pvp84::nearest(V::list({old,fresh}),V(6),V(105),V(100));
        V state=py_dict({{V("grave"),V("old")}});
        expect(pvp84::grave(state,hits)=="new","nearest across seam");
        expect(pvp84::grave(state,V::list())=="old","selection enabled");
        setitem(state,V("sticky_grave"),V(false));
        expect(pvp84::grave(state,V::list()).is_none()&&pvp84::grave(state,hits)=="new","selection disabled");
        expect(pvp84::dim(py_dict({{V("resource"),V(24)}}),rd(pm_catalog::CARDS,V("plant:阳光藤蔓"))),"dim");
        return J{{"grave","new"}};
    }));
    rows.push_back(scenario("84.ui",[](){
        auto h=battle_from_scenario({{"seed",84}});
        V screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(640)})});
        V app=pm_app::new_Application(Args{pg::pygame_module(),screen,h.bridge});
        V state=getattr(app,SY("state")),r=getattr(app,SY("renderer"));
        auto draw=[&](const char* name){
            callm(app,SY("render"),Args{});
            callm(pg::image_module(),SY("save"),Args{screen,V(p8(armor_output/(std::string(name)+".png")))});
        };
        auto action=[&](V cmd){callm(app,SY("action"),Args{cmd});};
        setitem(state,V("screen"),V("home"));setitem(state,V("tutorial_seen"),V(true));
        setitem(state,V("sticky_grave"),V(true));setitem(state,V("hand_card"),V(false));setitem(state,V("touch_mode"),V(false));
        draw("home");action(V::tuple({V("pvp84"),V("versus")}));draw("vs");
        action(V::tuple({V("menu"),V("settings")}));draw("settings");
        auto pointer=[&](int x,int y){return V::tuple({V(x),V(y)});};
        V touch=getattr(app,SY("touch"));
        setitem(state,V("touch_mode"),V(true));
        for(bool held:{true,false}){
            callm(app,SY("render"),Args{});
            auto option=pointer(460,316);
            callm(touch,SY("_down"),Args{V(77),option});
            callm(touch,SY("_up"),Args{V(77),option});
            expect(rd(state,V("hand_card")).truthy()==held,"touch settings preview toggle");
        }
        setitem(state,V("touch_mode"),V(false));
        callm(app,SY("pointer_down"),Args{pointer(260,410),V(1)});
        callm(app,SY("pointer_motion"),Args{pointer(360,410)});
        callm(app,SY("pointer_up"),Args{pointer(370,410),V(1)});
        near(rd(state,V("zoom")).num(),1.5,"zoom slider");
        action(V::tuple({V("pvp84"),V("sticky_grave")}));
        expect(!rd(state,V("sticky_grave")).truthy(),"toggle");
        action(V::tuple({V("menu"),V("back")}));
        callm(app,SY("create"),Args{V(true)});draw("config");
        V decks84=py_dict({{V("plant"),V::list()},{V("zombie"),V::list()}});
        auto draft=py_dict({{V("decks"),decks84},{V("phase"),V("picking")},{V("current_side"),V("plant")},
            {V("draft_stage"),V("picking")},{V("deadline"),V(13)}});
        callm(r,SY("bp"),Args{draft,state});
        rd(decks84,V("plant")).append(V("plant:豌豆射手"));
        callm(r,SY("bp"),Args{draft,state});
        expect(rd(state,V("bp84_flights")).len()==1,"confirmed pick flight");
        std::this_thread::sleep_for(std::chrono::milliseconds(110));
        callm(r,SY("bp"),Args{draft,state});
        callm(pg::image_module(),SY("save"),Args{getattr(r,SY("screen")),V(p8(armor_output/"bp.png"))});
        std::this_thread::sleep_for(std::chrono::milliseconds(270));
        callm(r,SY("bp"),Args{draft,state});
        expect(!rd(state,V("bp84_flights")).truthy(),"flight did not finish");
        action(V::tuple({V("test74"),V("start")}));
        action(V::tuple({V("test74"),V("open"),V("cards")}));draw("cards");
        expect(rd(state,V("screen"))=="test74","test mode");
        action(V::tuple({V("test74"),V("close")}));
        setitem(state,V("touch_mode"),V(true));setitem(state,V("touch_size"),V(1));
        auto oldLayout=py_dict({{V("hand_card"),V::tuple({V(.4),V(.5),V(1)})},
                                {V("jump"),V::tuple({V(.8),V(.8),V(1)})}});
        auto layout=pm_touch::f_layout_overrides(Args{oldLayout});
        expect(!py::in(V("hand_card"),layout)&&py::in(V("jump"),layout),"legacy layout keeps other controls");
        for(bool mirror:{true,false}){
            setitem(state,V("touch_mirror"),V(mirror));
            expect(!py::in(V("hand_card"),pm_touch::f_visible_slots(Args{state,V(true)})),"no preview slot in editor");
            expect(!py::in(V("hand_card"),pm_touch::f_placed_slots(Args{V(960),V(640),state})),"no hidden preview slot");
            for(bool held:{false,true}){
                setitem(state,V("hand_card"),V(held));
                auto buttons=callm(touch,SY("layout"),Args{});
                expect(buttons.truthy(),"touch layout must be active");
                for(size_t i=0;i<buttons.len();++i)
                    expect(buttons.idx(i).idx(2)!=V::tuple({V("hand_card")}),"unexpected touch preview action");
                expect(callm(touch,SY("_hit"),Args{pointer(mirror?210:750,584)}).is_none(),"old preview button blocks play");
            }
            setitem(state,V("selected_card"),V("plant:阳光藤蔓"));
            setitem(state,V("placement_preview"),py_dict({{V("x"),V(100)},{V("y"),V(100)},{V("error"),V("")}}));
            setitem(state,V("pointer_pos"),pointer(460,365));
            draw(mirror?"touch-left":"touch-right");
        }
        setitem(state,V("ui_scale"),V(.8));setitem(state,V("zoom"),V(.65));callm(app,SY("apply_scale"),Args{});
        callm(app,SY("render"),Args{});
        auto start=pointer(480,380),end=pointer(510,416);
        callm(touch,SY("_down"),Args{V(91),start});
        callm(touch,SY("_motion"),Args{V(91),end});
        expect(callm(touch,SY("hover_pos"),Args{})==end,"drag hover");
        callm(app,SY("preview"),Args{});
        expect(rd(state,V("pointer_pos"))==end&&rd(state,V("placement_preview")).truthy(),"touch preview");
        draw("touch-scaled");
        callm(touch,SY("_up"),Args{V(91),pointer(1150,750)});
        expect(callm(touch,SY("hover_pos"),Args{}).is_none(),"finger released");
        setitem(state,V("active_side"),V("zombie"));setitem(state,V("selected_card"),V("zombie:普通僵尸"));
        setitem(state,V("grave"),V("old"));setitem(state,V("sticky_grave"),V(false));
        auto world=callm(r,SY("world_point"),Args{end});
        auto grave=[&](const char* id,double offset){
            return py_dict({{V("x"),world.idx(0)+V(offset)},{V("y"),world.idx(1)+V(20)},
                {V("side"),V("zombie")},{V("behavior"),V("grave")},{V("id"),V(id)},{V("hp"),V(30)}});
        };
        auto battle=rd(getattr(app,SY("view")),V("battle"));
        auto units=rd(battle,V("units"));setitem(battle,V("units"),V::list({grave("old",-32.),grave("new",18.)}));
        auto room=getattr(app,SY("room")),original=getattr(room,SY("command"));
        auto sent=V::list();
        setattr(room,SY("command"),V::func([sent](const Args& a)mutable{
            const auto input=py::m_get(a.pos.at(1),V("input"));
            if(input.truthy()&&rd(input,V("type"))=="deploy")sent.append(py::m_get(input,V("grave")));
            return V("");
        }));
        callm(touch,SY("_down"),Args{V(92),start});
        callm(touch,SY("_motion"),Args{V(92),end});
        callm(touch,SY("_up"),Args{V(92),end});
        setattr(room,SY("command"),original);setitem(battle,V("units"),units);
        expect(sent.len()==1&&sent.idx(0)=="new","touch did not deploy at the indicated grave");
        callm(app,SY("close"),Args{});callm(h.battle,SY("close"),Args{});
        return J{{"zoom",1.5}};
    }));
    return rows;
}
