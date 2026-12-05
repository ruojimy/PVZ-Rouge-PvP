// PvP82 targeted regression (12-05 rule round). Included by pvp76r3_audit.cpp.
#include "sim/typed/plant_lookup.h"
#include "sim/typed/command_codec.h"
#include <set>
#include "ui/hand/texture_pack.h"

namespace pvp82 {
}
V as_room_command(const V& room,const Args& a){return pvz::as<pm_room::C_Room>(room)->m_command(a);}
namespace pvp82 {
std::vector<std::string> converted_kinds(MatchProbe& m){
    std::vector<std::string> out;
    for(const auto& entry:m.battle.native_objects.entries())if(const auto* z=std::get_if<ZombieRef>(&entry.object))
        if((*z)->secret.converted.present()&&!(*z)->secret.converted.is_null()&&(*z)->secret.converted.get())out.push_back((*z)->body.kind);
    return out;
}
double hit(MatchProbe& m,const ZombieRef& z,double amount){
    double hp=1e6;return m.battle.protection.amount({hp,z->body.hand,z->source,z->protection},amount);
}
NativeCommand seal(std::optional<std::pair<double,double>> at,double w,double h){
    NativeCommand c{NativeCommandKind::seal_view};c.w=dval(w);c.h=dval(h);
    if(at){c.x=dval(at->first);c.y=dval(at->second);}
    return c;
}
}

J pvp82_checks(){
    J rows=J::array();
    // 第 5/6 项：只有被僵尸打倒、且有专属植物僵尸的卡才转化；火爆辣椒等自毁仍转化。
    rows.push_back(scenario("82.plant_zombie_conversion",[](){
        struct Case{std::string card;std::string how;std::string expect;};
        const std::vector<Case> cases{
            {"豌豆射手","knocked","豌豆僵尸"},{"豌豆射手","shovel",""},{"坚果","knocked","坚果僵尸"},
            {"回旋镖射手","knocked",""},{"弹簧草","knocked",""},
            {"冰冻生菜","knocked",""},{"幽灵辣椒","knocked",""},{"水盆","knocked",""},{"巴豆","knocked",""},{"激光豆","knocked",""},
            {"火爆辣椒","self","辣椒僵尸"},{"寒冰辣椒","self",""},{"寒冰辣椒","knocked",""},
            {"毁灭菇","self","毁灭菇僵尸"},{"坚果","self",""}};
        J results=J::array();
        for(const auto& c:cases){
            J plants={"plant:"+c.card};if(c.card=="毒镖射手")plants.push_back("secret:毒镖");
            Fixture f(decks(plants,{"zombie:普通僵尸","zombie:脑光墓碑","zsecret:植物僵尸"}));auto& m=*f.match;
            auto p=f.plant(c.card,1512.);
            if(c.how=="knocked"){p->hp.set(0.);p->dead.set(DeathMarker(0.));}
            else if(c.how=="shovel"){p->dead.set(DeathMarker(0.));p->shovel_dead.set(DeathMarker(0.));}
            else{p->sleep.erase();p->dead.set(DeathMarker(0.));}
            f.run(4);
            const auto kinds=pvp82::converted_kinds(m);
            if(c.expect.empty())expect(kinds.empty(),c.card+" "+c.how+" must not convert (got "+(kinds.empty()?"":kinds[0])+")");
            else expect(kinds.size()==1&&kinds[0]==c.expect,c.card+" "+c.how+" must convert to "+c.expect);
            results.push_back({{"card",c.card},{"death",c.how},{"converted",kinds.empty()?J(nullptr):J(kinds[0])}});
        }
        return J{{"cases",results}};
    }));
    // 第 10 项：忧郁菇对僵尸戴夫单次 2 伤害。
    rows.push_back(scenario("82.gloom_hero_damage",[](){
        Fixture f(decks({"plant:忧郁蘑菇"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        auto p=f.plant("忧郁蘑菇");auto& a=m.world.hero(Seat::zombie).frame;a.hp.set(40.);a.down.set(0.);
        {HeroContext scope(m.world,{Seat::zombie,Seat::plant,CombatPhase::plants,source_ref(p),{}});
         m.chain.damage.ordinary(CombatTarget::player(Seat::zombie),1.,20.);}
        near(m.world.hero(Seat::zombie).frame.hp.get(),38.,"gloom hit on Zombie Dave");
        return J{{"gloom_hero_damage",2}};
    }));
    // 第 11 项：遗骸让墓碑生产者的开局免伤延续到 80 秒以后。
    rows.push_back(scenario("82.relic_producer_protection",[](){
        J out=J::object();
        for(bool relic:{false,true}){
            Fixture f(decks({"plant:豌豆射手"},{"zombie:脑光墓碑",relic?"zsecret:遗骸":"zsecret:加急"}));auto& m=*f.match;
            auto g=f.zombie("脑光墓碑",1512.);g->body.hp=5000.;
            expect(g->protection.grave,"grave fixture");
            const double early=pvp82::hit(m,g,100.);
            m.battle.heroes.tick=m.battle.protection.until+2500;
            const double late=pvp82::hit(m,g,100.);
            const double factor=m.battle.protection.producer_factor;
            near(early,100.*factor,"opening producer protection");
            near(late,relic?100.*factor:100.,relic?"relic keeps producer protection":"protection ends at 80 s");
            out[relic?"relic":"control"]={{"opening",early},{"after_80s",late}};
        }
        return out;
    }));
    // 第 12/13 项：散弹机枪僵尸、萝卜伞僵尸移速 +50%。
    rows.push_back(scenario("82.secret_speed",[](){
        J out=J::object();
        for(const auto& [unit,secret]:std::vector<std::pair<std::string,std::string>>{{"机枪僵尸","zsecret:散弹攻击"},{"萝卜伞僵尸","zsecret:萝卜伞"}}){
            double speeds[2]={0.,0.},hps[2]={0.,0.};
            for(int with=0;with<2;++with){
                J zombies={"zombie:"+unit,"zombie:脑光墓碑"};if(with)zombies.push_back(secret);else zombies.push_back("zsecret:加急");
                Fixture f(decks({"plant:豌豆射手"},zombies));
                auto z=f.zombie(unit);speeds[with]=z->native.move_speed.or_missing(0.);hps[with]=z->body.hp;
            }
            expect(speeds[0]>0.,"base speed "+unit);
            near(speeds[1]/speeds[0],1.5,unit+" speed with "+secret);
            near(hps[1]/hps[0],2.,unit+" hp with "+secret);
            out[unit]={{"speed_ratio",speeds[1]/speeds[0]},{"hp_ratio",hps[1]/hps[0]}};
        }
        return out;
    }));
    // 第 9 项：解除封印视野窗口内的己方僵尸与墓碑免伤 15%。
    rows.push_back(scenario("82.seal_view_window",[](){
        Fixture f(decks({"plant:豌豆射手"},{"zombie:普通僵尸","zombie:脑光墓碑","zsecret:解除封印"}));auto& m=*f.match;
        const double tile=f.tile(),w=20.*tile,h=12.5*tile;
        auto near_z=f.zombie("普通僵尸",1512.),far_z=f.zombie("普通僵尸",1512.+30.*tile);
        auto grave=f.zombie("脑光墓碑",1512.+tile);grave->body.hp=5000.;
        // No window reported yet: the default (follow Dave, 20 x 12.5 tiles) applies.
        f.hero_at(Seat::zombie,1512.+30.*tile);m.zruntime.step(.004);
        expect(far_z->protection.seal_view&&!near_z->protection.seal_view,"default window follows Dave");
        // Centre the window on the first zombie.
        auto error=m.native_commands.apply(Seat::zombie,pvp82::seal({{1512.,960.}},w,h));
        expect(error.empty(),"seal_view rejected: "+error);
        m.zruntime.step(.004);
        expect(near_z->protection.seal_view&&grave->protection.seal_view&&!far_z->protection.seal_view,"fixed window membership");
        near(pvp82::hit(m,near_z,100.),85.,"zombie inside window");
        near(pvp82::hit(m,far_z,100.),100.,"zombie outside window");
        near(pvp82::hit(m,grave,100.),100.*m.battle.protection.producer_factor*.85,"grave inside window stacks with opening protection");
        // Cancel: back to following Dave (now beside the far zombie).
        error=m.native_commands.apply(Seat::zombie,pvp82::seal(std::nullopt,w,h));expect(error.empty(),"follow rejected: "+error);
        m.zruntime.step(.004);
        expect(far_z->protection.seal_view&&!near_z->protection.seal_view,"follow window membership");
        // Wrapped window across the map seam.
        const double width=m.battle.world_width.get();
        auto seam_z=f.zombie("普通僵尸",tile*2.);
        error=m.native_commands.apply(Seat::zombie,pvp82::seal({{width-tile*2.,960.}},w,h));expect(error.empty(),"seam rejected");
        m.zruntime.step(.004);
        expect(seam_z->protection.seal_view,"window wraps across the map seam");
        // Without the secret the command is refused.
        Fixture plain(decks({"plant:豌豆射手"},{"zombie:普通僵尸","zombie:脑光墓碑"}));
        expect(!plain.match->native_commands.apply(Seat::zombie,pvp82::seal({{1512.,960.}},w,h)).empty(),"seal_view without secret");
        // Codec round trip keeps the window size.
        const auto attempt=decode_command(J{{"type","seal_view"},{"seq",3},{"x",10.},{"y",20.},{"w",960.},{"h",600.}});
        const auto* c=std::get_if<NativeCommand>(&attempt.payload);
        expect(c&&c->kind==NativeCommandKind::seal_view&&c->w.valid()&&c->w.value==960.&&c->h.value==600.,"seal_view decode");
        const auto encoded=encode_generated_command(3,attempt.payload);
        expect(encoded.at("type")=="seal_view"&&encoded.at("w")==960.&&encoded.at("h")==600.,"seal_view encode");
        return J{{"inside",85},{"outside",100},{"follow_window",true},{"seam_wrap",true}};
    }));
    // 第 7 项：密植时南瓜头 / 藤蔓 / 抓人草根部优先承伤，与种植顺序无关。
    rows.push_back(scenario("82.dense_shell_priority",[](){
        J out=J::array();
        for(const std::string shell:{"南瓜头","阳光藤蔓"})for(bool shell_first:{false,true}){
            Fixture f(decks({"plant:豌豆射手","plant:"+shell,"secret:密植"},{"zombie:普通僵尸","zombie:豌豆僵尸","zombie:脑光墓碑"}));auto& m=*f.match;
            expect(m.battle.dense_planting,"dense planting secret");
            PlantRef body,cover;
            if(shell_first){cover=f.plant(shell,1512.);body=f.plant("豌豆射手",1512.);}
            else{body=f.plant("豌豆射手",1512.);cover=f.plant(shell,1512.);}
            expect(body->cell==cover->cell,"same cell");
            {HeroContext scope(m.world,{Seat::plant,Seat::zombie,CombatPhase::zombies,{},{}});
             const auto i=lookup_pvp_plant(m.battle,body->cell,false);
             expect(i&&m.battle.plant_roster->at(*i)==cover,shell+" must be the bite target");}
            const auto shells=live_shell_cells(m.battle);
            expect(shell_covered(shells,*body)&&!shell_covered(shells,*cover),"fume cover");
            // A ranged pea zombie four tiles away shoots into the cell.
            const double tile=f.tile();
            f.hero_at(Seat::plant,1512.-20.*tile);f.hero_at(Seat::zombie,1512.+20.*tile);
            body->hp.set(1e6);cover->hp.set(1e6);
            auto shooter=f.zombie("豌豆僵尸",1512.+4.*tile);shooter->body.hp=1e6;
            const double body_before=body->hp.get(),cover_before=cover->hp.get();
            f.run(2500);
            expect(cover->hp.get()<cover_before,shell+" took no pea damage");
            near(body->hp.get(),body_before,"peashooter behind "+shell);
            out.push_back({{"shell",shell},{"shell_planted_first",shell_first},{"shell_damage",cover_before-cover->hp.get()}});
        }
        return J{{"cases",out}};
    }));
    // 第 1 项：拾取音效带上拾取席位，客户端只播放自己的。
    rows.push_back(scenario("82.pickup_audio_seat",[](){
        Fixture f(decks({"plant:向日葵"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        m.audio_event(J{{"event","income"},{"side","zombie"},{"x",100.},{"y",200.}});
        m.audio_event(J{{"event","income"},{"side","plant"},{"x",100.},{"y",200.}});
        const auto snap=m.audio_snapshot();std::set<std::string> seats;
        for(const auto& e:snap.at("events"))if(e.value("name",std::string{})=="捡阳光"){expect(e.contains("seat"),"pickup without seat");seats.insert(e.at("seat").get<std::string>());}
        expect(seats==std::set<std::string>{"plant","zombie"},"both seats keep their own pickup sound");
        return J{{"seats",J(std::vector<std::string>(seats.begin(),seats.end()))}};
    }));
    // 第 8 项：小地图按地图比例适配，面积不变。
    rows.push_back(scenario("82.minimap_aspect",[](){
        J out=J::array();
        for(const auto& [cols,rows_]:std::vector<std::pair<int,int>>{{72,24},{96,32},{144,24},{48,48},{24,48}}){
            auto terrain=py_dict({{V("width"),V(cols*48.)},{V("height"),V(rows_*48.)}});
            const auto r=pm_world_view::C_WorldView::m_minimap_rect(Args{V::tuple({V(500.),V(121.),V(168.),V(62.)}),terrain,V("right")});
            const double x=r.idx(0).num(),y=r.idx(1).num(),w=r.idx(2).num(),h=r.idx(3).num();
            near(w/h,double(cols)/rows_,"minimap aspect "+std::to_string(cols)+"x"+std::to_string(rows_),.05);
            near(x+w,668.,"right anchor");near(y,121.,"top anchor");
            expect(w<=168.*1.6+1&&h<=62.*2.+1,"minimap stays compact");
            out.push_back({{"map",std::to_string(cols)+"x"+std::to_string(rows_)},{"rect",{x,y,w,h}}});
        }
        return J{{"cases",out}};
    }));
    // 第 9 项（客户端）：真实 Application 渲染、方向键平移、点击小地图、取消键归位。
    rows.push_back(scenario("82.seal_camera_app",[](){
        const J d=decks({"plant:豌豆射手","plant:向日葵"},{"zombie:脑光墓碑","zombie:普通僵尸","zsecret:解除封印"});
        auto h=battle_from_scenario({{"seed",8209},{"durable_heroes",true},{"decks",d}});
        V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(1280),V(720)})});
        V app=pm_app::new_Application(Args{pgm,screen,h.bridge});callm(app,SY("create"),Args{V(true)});V room=getattr(app,SY("room"));
        setattr(room,SY("rules"),getattr(h.battle,SY("rules")));setattr(room,SY("replay_enabled"),V(false));
        V dk=V::dict();for(const auto& item:py::items_vec(getattr(h.battle,SY("players"))))setitem(dk,item.first,py::list_it(rd(item.second,V("deck"))));
        setattr(room,SY("decks"),dk);callm(room,SY("_start_battle"),Args{});V battle=getattr(room,SY("battle"));typed72app::start_battle_session(battle);
        setattr(room,SY("phase"),V("battle"));setattr(room,SY("recording"),V::none());setattr(room,SY("match_id"),V("pvp82-seal"));setattr(room,SY("match_number"),V(1));
        setattr(room,SY("loaded"),py_dict({{V("plant"),V(true)},{V("zombie"),V(true)}}));
        setitem(getattr(room,SY("members")),V("host"),V("zombie"));
        setattr(app,SY("mode"),V("host"));setattr(app,SY("peer_id"),V("host"));setattr(app,SY("game_audio"),V::none());
        V state=getattr(app,SY("state"));setitem(state,V("screen"),V("room"));setitem(state,V("active_side"),V("zombie"));setitem(state,V("focused"),V(true));
        J sent=J::array();
        setattr(room,SY("command"),V::func([room,&sent](const Args& a){
            V result=as_room_command(room,a);V p=a.pos.at(1);
            if(py::m_get(p,V("type"))==V("input")&&py::m_get(py::m_get(p,V("input")),V("type"))==V("seal_view"))
                sent.push_back({{"input",J::parse(py_str(py::stdlib_call(SV("json.dumps"),Args{py::m_get(p,V("input"))})))},{"error",py_str(result)}});
            return result;}));
        callm(app,SY("refresh"),Args{});
        const auto camera=[&](){callm(app,SY("render"),Args{});return getattr(getattr(app,SY("renderer")),SY("camera"));};
        const auto center_x=[&](const V& c){return c.idx(0).num()+getattr(c.idx(3),SY("w")).num()/c.idx(2).num()/2.;};
        V cam=camera();expect(!cam.is_none(),"no battle camera");
        callm(app,SY("update_seal_camera"),Args{V(.2)});
        expect(py::m_get(state,V("seal_side"))==V("zombie"),"seal side not detected");
        expect(sent.size()==1&&!sent[0]["input"].contains("x")&&sent[0]["error"]=="","follow window not reported: "+sent.dump());
        const double width=rd(py::m_get(py::m_get(getattr(app,SY("view")),V("battle")),V("map")),V("width")).num();
        const double start=center_x(cam);
        // Hold the zombie-right binding for one second of updates.
        const V key=rd(py::m_get(state,V("bindings")),V("zombie_right"));callm(getattr(app,SY("held_keys")),SY("add"),Args{key});
        for(int i=0;i<10;++i)callm(app,SY("update_seal_camera"),Args{V(.1)});
        callm(getattr(app,SY("held_keys")),SY("discard"),Args{key});
        cam=camera();const double panned=std::fmod(center_x(cam)-start+width*1.5,width)-width*.5;
        expect(panned>48.*10.,"arrow pan too small "+std::to_string(panned));
        // Click a quarter of the way across the minimap.
        const V fit=getattr(getattr(app,SY("renderer")),SY("minimap_fit"));expect(!fit.is_none(),"no seal minimap");
        const double fx=fit.idx(0).num(),fy=fit.idx(1).num(),fw=fit.idx(2).num(),fh=fit.idx(3).num();
        callm(app,SY("pointer_down"),Args{V::tuple({V(fx+fw*.25),V(fy+fh*.5)}),V(1)});
        cam=camera();near(std::fmod(center_x(cam)+width,width),width*.25,"minimap click centre",48.);
        for(int i=0;i<3;++i)callm(app,SY("update_seal_camera"),Args{V(.2)});
        expect(sent.back()["input"].contains("x")&&std::abs(sent.back()["input"]["x"].get<double>()-width*.25)<48.,"clicked window not reported: "+sent.back().dump());
        // The plant camera never reads the zombie's free camera.
        const V world=getattr(getattr(app,SY("renderer")),SY("world"));
        const V view_battle=py::m_get(getattr(app,SY("view")),V("battle"));
        const V plant_cam=callm(world,SY("camera_for"),Args{screen,view_battle,callm(getattr(app,SY("pg")),SY("Rect"),Args{V(0),V(0),V(1280),V(720)}),V("plant"),state,py::m_get(view_battle,V("map"))});
        const double plant_x=rd(rd(py::m_get(view_battle,V("players")),V("plant")),V("x")).num();
        near(std::fmod(center_x(plant_cam)+width,width),std::fmod(plant_x+width,width),"plant camera follows plant Dave",1.);
        // Cancel returns to the zombie Dave.
        callm(app,SY("action"),Args{V::tuple({V("cancel_action")})});
        expect(py::m_get(state,V("seal_camera")).is_none(),"cancel kept the free camera");
        cam=camera();const double zombie_x=rd(rd(py::m_get(view_battle,V("players")),V("zombie")),V("x")).num();
        near(std::fmod(center_x(cam)+width,width),std::fmod(zombie_x+width,width),"camera back on zombie Dave",2.);
        for(int i=0;i<3;++i)callm(app,SY("update_seal_camera"),Args{V(.2)});
        expect(!sent.back()["input"].contains("x"),"cancel not reported");
        callm(app,SY("close_room"),Args{});callm(h.battle,SY("close"),Args{});
        return J{{"commands",sent.size()},{"arrow_pan_pixels",panned},{"minimap_click",true},{"cancel_recentres",true},{"plant_camera_independent",true}};
    }));
    // 删除或切换材质包后，世界视图缓存的背景墙、着色方块和地图预览一并失效（折夜背景残留）。
    rows.push_back(scenario("82.texture_switch_clears_world_tiles",[](){
        auto h=battle_from_scenario({{"seed",8211}});
        V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(540)})});
        V app=pm_app::new_Application(Args{pgm,screen,h.bridge});V renderer=getattr(app,SY("renderer"));
        V world=pm_world_view::new_WorldView(Args{pgm,h.bridge});setattr(renderer,SY("world"),world);
        const std::vector<const char*> caches{"_background_tiles","_tinted_tiles","_preview_cache","_distant"};
        for(const char* name:caches)setitem(getattr(world,Sym(name)),V("stale"),V(1));
        texture74::sync_renderer(renderer);  // first sight only stamps the revision
        setattr(renderer,SY("_texture74_revision"),V(-1.));  // a pack was deleted or switched
        texture74::sync_renderer(renderer);
        for(const char* name:caches)expect(getattr(world,Sym(name)).len()==0,std::string("world cache kept old art: ")+name);
        callm(h.battle,SY("close"),Args{});
        return J{{"cleared",J(std::vector<std::string>(caches.begin(),caches.end()))}};
    }));
    // 单人闯关：关闭游戏再进入应读回已保存的天数（玩家反馈存档丢失）。
    rows.push_back(scenario("82.adventure_save_reload",[](){
        auto h=battle_from_scenario({{"seed",8212}});
        V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(540)})});
        auto open=[&](){V app=pm_app::new_Application(Args{pgm,screen,h.bridge});
            callm(app,SY("action"),Args{V::tuple({V("solo77"),V("adventure"),V("")})});return app;};
        V app=open();
        const std::string path=py_str(callm(app,SY("campaign_path"),Args{}));
        expect(path.find("adventure_v78.json")!=std::string::npos,"adventure save path "+path);
        // A saved campaign on day 5 with coins, as a previous session leaves it.
        V c=getattr(app,SY("personal_campaign"));setattr(c,SY("day"),V(int64_t(5)));setattr(c,SY("coins"),V(int64_t(37)));setattr(c,SY("best_day"),V(int64_t(4)));
        callm(app,SY("save_campaign"),Args{});
        const J file=J::parse(py_str(callm(py::stdlib_call(SV("pathlib.Path"),Args{V(path)}),SY("read_text"),Args({},{{SY("encoding"),V("utf-8")}}))));
        expect(file.at("day")==5,"saved file day "+file.dump());
        V again=open();V d=getattr(again,SY("personal_campaign"));
        const double day=getattr(d,SY("day")).num(),coins=getattr(d,SY("coins")).num();
        expect(day==5.&&coins==37.,"adventure reload lost progress: day "+std::to_string(day)+" coins "+std::to_string(coins));
        callm(h.battle,SY("close"),Args{});
        return J{{"saved_day",5},{"reloaded_day",day},{"reloaded_coins",coins}};
    }));
    // 单人闯关真实流程：开局 → 胜利结算 → 领奖 → 关闭 → 重开。
    rows.push_back(scenario("82.adventure_day_flow",[](){
        auto h=battle_from_scenario({{"seed",8213}});
        V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(540)})});
        J trace=J::array();
        auto file_day=[&](const std::string& path){return J::parse(py_str(callm(py::stdlib_call(SV("pathlib.Path"),Args{V(path)}),SY("read_text"),Args({},{{SY("encoding"),V("utf-8")}}))));};
        V app=pm_app::new_Application(Args{pgm,screen,h.bridge});
        callm(app,SY("action"),Args{V::tuple({V("solo77"),V("adventure"),V("")})});
        const std::string path=py_str(callm(app,SY("campaign_path"),Args{}));
        const double start_day=getattr(getattr(app,SY("personal_campaign")),SY("day")).num();
        callm(app,SY("start_pve_day"),Args{});
        V room=getattr(app,SY("room"));expect(room.truthy(),"no adventure room");
        const V pve=getattr(room,SY("pve"));
        trace.push_back({{"step","started"},{"pve_day",py_str(py::m_get(pve,V("day")))},{"pvp77_mode",py_str(py::m_get(pve,V("pvp77_mode")))},{"flag",py::m_get(getattr(app,SY("state")),V("pvp78_adventure")).truthy()}});
        setattr(room,SY("phase"),V("result"));  // Room._capture_battle_result: the day is over
        try{callm(app,SY("pve_result"),Args{py_dict({{V("pve_day"),py::m_get(pve,V("day"))},{V("winner"),V("plant")},{V("coins"),V(5)},{V("fallen"),V(0)},{V("tick"),V(100)}})});}
        catch(const std::exception& e){trace.push_back({{"step","result_error"},{"error",e.what()}});}
        J f=file_day(path);V c=getattr(app,SY("personal_campaign"));
        trace.push_back({{"step","won"},{"file_day",f["day"]},{"file_rewards",f["rewards"]},{"coins",f["coins"]}});
        const V rewards=getattr(c,SY("rewards"));
        if(rewards.len())callm(app,SY("action"),Args{V::tuple({V("pve_reward"),rewards.idx(0)})});
        f=file_day(path);trace.push_back({{"step","reward"},{"file_day",f["day"]},{"message",py_str(py::m_get(getattr(app,SY("state")),V("message")))}});
        callm(app,SY("close_room"),Args{});
        V again=pm_app::new_Application(Args{pgm,screen,h.bridge});
        callm(again,SY("action"),Args{V::tuple({V("solo77"),V("adventure"),V("")})});
        const double day=getattr(getattr(again,SY("personal_campaign")),SY("day")).num();
        trace.push_back({{"step","reopened"},{"day",day}});
        std::cerr<<trace.dump()<<std::endl;
        expect(day==start_day+1,"adventure day lost: "+trace.dump());
        callm(h.battle,SY("close"),Args{});
        return J{{"trace",trace}};
    }));
    if(std::getenv("PVP82_R22_DIAG"))rows.push_back(scenario("82.r22_diag",[](){
        const auto hand=decks({"plant:向日葵","plant:坚果"},{"zombie:脑光墓碑","zombie:普通僵尸"});
        auto h=battle_from_scenario({{"seed",799},{"fixture_flat",true},{"decks",hand}});
        auto session=typed72app::Session::create(typed72app::export_cold(h.battle,799),"性能固定场景");
        session->fixture_player("zombie",{{"resource",0.}});
        const auto a=session->spawn("plant:向日葵","plant",984.,936.,1.,false);
        const auto b=session->spawn("plant:向日葵","plant",1848.,936.,1.,false);
        std::vector<std::string> army;
        for(double x:{888.,936.,1920.,1968.}){auto unit=session->spawn("zombie:普通僵尸","zombie",x,936.,-1.,false);army.push_back(*unit);session->fixture_place_zombie(*unit,x,960.,-1.);}
        session->sync_public();int seq=0;J out=J::array();
        for(int i=0;i<18;++i){
            session->ai_observe(Seat::zombie);session->ai_plan(Seat::zombie,false);
            J sent=J::array();
            const auto& log=session->ai_control(Seat::zombie,"r22",[&](const std::string& k,const typed72app::ai::Args& args){
                J command={{"type",k},{"seq",++seq}};
                for(const auto& [key,v]:args)std::visit([&](const auto& val){using T=std::decay_t<decltype(val)>;if constexpr(!std::is_same_v<T,std::monostate>)command[key]=val;},v);
                const auto error=session->command("zombie",command);command["error"]=error;sent.push_back(command);return error;});
            J lj=J::object();for(const auto& [k,v]:log)lj[k]=v;
            const auto view=session->ai_control_view(Seat::zombie);
            J units=J::array();for(const auto& u:view.units)if(u.side==Seat::zombie)units.push_back({{"x",u.x},{"group",u.rally_group?*u.rally_group:std::string("-")}});
            out.push_back({{"i",i},{"time",view.time},{"dual",view.dual_rally},{"sent",sent},{"log",lj},{"units",units}});
            session->step();
        }
        std::cerr<<out.dump()<<std::endl;return J{{"frames",out.size()}};
    }));
    // r2：解除封印僵尸戴夫初始生命 -16，与坚固脑光墓碑(+8)、石更！(+20)叠加。
    rows.push_back(scenario("82.seal_hero_hp",[](){
        J out=J::array();
        for(int mask=0;mask<8;++mask){
            J zombies={"zombie:普通僵尸","zombie:脑光墓碑"};
            if(mask&1)zombies.push_back("zsecret:解除封印");
            if(mask&2)zombies.push_back("zombie:坚固脑光墓碑");
            if(mask&4)zombies.push_back("zsecret:石更！");
            Fixture f(decks({"plant:豌豆射手"},zombies),J{{"durable_heroes",false}});
            const double hp=f.match->world.hero(Seat::zombie).frame.hp.get(),base=f.match->world.hero(Seat::plant).frame.hp.get();
            const double want=base-((mask&1)?16.:0.)+((mask&2)?8.:0.)+((mask&4)?20.:0.);
            near(hp,want,"zombie Dave hp mask "+std::to_string(mask));
            V deck=V::list();for(const auto& k:zombies)deck.append(V(k.get<std::string>()));
            const double rule=rd(pm_catalog::RULES,V("hero_hp")).num();
            near(pm_balance::f_hero_hp(Args{pm_catalog::RULES,V("zombie"),deck}).num(),want-base+rule,"V hero_hp mask "+std::to_string(mask));
            out.push_back({{"seal",bool(mask&1)},{"sturdy",bool(mask&2)},{"stone",bool(mask&4)},{"hp",hp}});
        }
        for(const char* key:{"zsecret:解除封印","zombie:坚固脑光墓碑","zsecret:石更！"}){
            const auto text=py_str(pm_catalog::f_describe(Args({V(key)},{{SY("detailed"),V(true)}})));
            for(const char* total:{"（48）","（24）","（52）","（60）","（68）","（32）"})expect(text.find(total)==std::string::npos,std::string("total written in ")+key);
        }
        return J{{"cases",out}};
    }));
    // r2：合作抽奖/合作我是僵尸打开备战即取消准备。
    rows.push_back(scenario("82.coop_variant_unready",[](){
        J out=J::array();
        for(const std::string variant:{"lottery","izombie"}){
            auto h=battle_from_scenario({{"seed",8214}});
            auto screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(1024),V(640)})});
            auto app=pm_app::new_Application(Args{pg::pygame_module(),screen,h.bridge});
            callm(app,SY("create_offline_host"),Args{});auto room=getattr(app,SY("room"));
            expect(!callm(room,SY("set_mode"),Args{V("coop")}).truthy(),"coop mode");
            setitem(getattr(app,SY("state")),V("coop78_variant"),V(variant));solo77::init_coop(app);
            const auto seat=callm(room,SY("side_for"),Args{V("host")});
            const auto c=rd(rd(getattr(room,SY("pve")),V("campaign78_seats")),seat);
            setitem(getattr(room,SY("confirmed")),seat,V(true));callm(app,SY("refresh"),Args{});
            const auto err=solo77::coop_command(room,V("host"),py_dict({{V("type"),V("campaign78")},{V("operation"),V("unready")},{V("stage"),rd(c,V("stage"))},{V("match"),rd(c,V("last_result"))},{V("key"),V("")}}));
            expect(!err.truthy(),"unready rejected "+py_str(err));
            expect(!py::m_get(getattr(room,SY("confirmed")),seat).truthy(),"seat still ready after opening prep ("+variant+")");
            // Through the UI: ready again, then press 选卡 · 商店.
            setitem(getattr(room,SY("confirmed")),seat,V(true));callm(app,SY("refresh"),Args{});
            callm(app,SY("action"),Args{V::tuple({V("pve_open")})});
            expect(!py::m_get(getattr(room,SY("confirmed")),seat).truthy(),"pve_open kept ready ("+variant+")");
            out.push_back(variant);callm(app,SY("close_room"),Args{});callm(h.battle,SY("close"),Args{});
        }
        return J{{"variants",out}};
    }));
    // r2：单人闯关与合作难度写入设置，重启后保留。
    rows.push_back(scenario("82.difficulty_persist",[](){
        auto h=battle_from_scenario({{"seed",8215}});
        V pgm=pg::pygame_module(),screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(960),V(540)})});
        V app=pm_app::new_Application(Args{pgm,screen,h.bridge});
        callm(app,SY("action"),Args{V::tuple({V("solo77"),V("adventure"),V("")})});
        callm(app,SY("action"),Args{V::tuple({V("solo77"),V("difficulty"),V("4")})});
        callm(app,SY("close_room"),Args{});
        V again=pm_app::new_Application(Args{pgm,screen,h.bridge});
        const auto level=py::m_get(getattr(again,SY("state")),V("adventure78_level"));
        expect(level==V(4),"adventure difficulty not kept: "+py_str(level));
        callm(again,SY("action"),Args{V::tuple({V("solo77"),V("adventure"),V("")})});
        expect(py::m_get(getattr(again,SY("state")),V("pvp78_health"))==V(4),"reopened adventure lost the difficulty");
        callm(h.battle,SY("close"),Args{});
        return J{{"adventure78_level",4}};
    }));
    // r2：图鉴精简版覆盖全部可选卡牌，默认显示一句功能加一句趣味。
    rows.push_back(scenario("82.almanac_brief",[](){
        int count=0;size_t longest=0;
        for(const auto& [key,card]:py::items_vec(pm_catalog::CARDS)){
            if(py::m_get(card,V("behavior"))==V("terraria")||!py::m_get(card,V("selectable"),V(true)).truthy())continue;
            expect(py::in(key,pm_almanac_text::BRIEF),"no brief text for "+py_str(key));
            const auto text=py_str(pm_catalog::f_describe(Args({key},{{SY("detailed"),V(false)}})));
            const auto detail=py_str(pm_catalog::f_describe(Args({key},{{SY("detailed"),V(true)}})));
            expect(text.find(py_str(rd(pm_almanac_text::BRIEF,key)))!=std::string::npos,"brief view not used for "+py_str(key));
            longest=std::max(longest,text.size());++count;
            (void)detail;
        }
        return J{{"cards",count},{"longest_bytes",longest}};
    }));
    // seal_view 输入写入回放并可确定性重放。
    rows.push_back(scenario("82.seal_replay",[](){
        const J d=decks({"plant:豌豆射手","plant:向日葵"},{"zombie:脑光墓碑","zombie:普通僵尸","zsecret:解除封印"});
        auto h=battle_from_scenario({{"seed",8210},{"decks",d}});
        const V battle=typed72app::wrap_battle(h.battle);typed72app::start_battle_session(battle);
        auto dk=V::dict();for(const auto& [seat,player]:py::items_vec(getattr(battle,SY("players"))))setitem(dk,seat,rd(player,V("deck")));
        const auto original_map=pm_maps::f_build_snapshot(Args({h.bridge,V("家院"),V(8210)},{{SY("weather"),V("clear")}}));
        const auto rec=pm_replay::new_Recording(Args{battle,V(8210),dk,V::list(),callm(original_map,SY("to_dict"),Args{})});
        int seq=0;
        auto send=[&](V input){setitem(input,V("seq"),V(++seq));const auto error=callm(battle,SY("command_input"),Args{V("zombie"),input});
            expect(!error.truthy(),"seal input rejected "+error.str());callm(battle,SY("step"),Args{V(30)});};
        send(py_dict({{V("type"),V("seal_view")},{V("x"),V(900.)},{V("y"),V(500.)},{V("w"),V(960.)},{V("h"),V(600.)}}));
        send(py_dict({{V("type"),V("seal_view")},{V("w"),V(1100.)},{V("h"),V(640.)}}));
        const auto path=V(p8(armor_output/"seal-view-replay.json"));
        callm(rec,SY("export"),Args{path});
        const auto data=pm_replay::f_read_recording(Args{path});int seals=0;
        for(const auto& op:rd(data,V("operations")).items()){const auto cmd=rally79::get(op,"payload");if(rally79::get(cmd,"type")==V("seal_view"))++seals;}
        expect(seals==2,"recording lost seal_view inputs: "+std::to_string(seals));
        const auto replay=pm_replay::new_Playback(Args{data,h.bridge,pg::pygame_module()});
        callm(replay,SY("seek"),Args{getattr(battle,SY("tick"))});
        for(int i=0;i<32&&!getattr(replay,SY("target")).is_none();++i)callm(replay,SY("update"),Args({V(0)},{{SY("max_steps"),V(60)},{SY("budget"),V(1.)}}));
        expect(getattr(replay,SY("verified")).truthy(),"seal replay end hash: "+getattr(replay,SY("error")).str());
        callm(replay,SY("close"),Args{});callm(battle,SY("close"),Args{});
        return J{{"recorded_seal_inputs",seals},{"verified",true}};
    }));
    return rows;
}
