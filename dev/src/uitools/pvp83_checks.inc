// PvP83 targeted regression (12-18 balance + Corrupt & X-Ray secrets). Included by pvp76r3_audit.cpp.
#include "ui/gen/pm_rendering.h"

namespace pvp83 {
double ui_field(const std::string& key,const std::string& field,std::vector<std::string> secrets={}){
    V list=V::list();for(const auto& s:secrets)list.append(V(s));
    return rd(pm_catalog::f_actual_card(Args{V(key),list}),V(field)).num();
}
std::string cannon_cmd(Fixture& f,double x,double y){
    NativeCommand c{NativeCommandKind::cannon};c.x=dval(x);c.y=dval(y);
    return f.match->native_commands.apply(Seat::plant,c);
}
std::optional<Point> fire_and_track_blast(Fixture& f,const PlantRef& cannon,double tx,double ty,int max_ticks=3500){
    auto& m=*f.match;const double tile=f.tile();
    cannon->cannon_cd.set(0.);cannon->cannon_animation.set(0.);
    const double cx=(cannon->cell.x+.5)*tile,cy=(cannon->cell.y+.5)*tile;
    expect(cannon_cmd(f,cx,cy).empty(),"select cannon failed");
    expect(cannon_cmd(f,tx,ty).empty(),"fire cannon failed");
    std::set<uint64_t> seen;
    for(const auto& e:*m.battle.runtime.entities.list())if(e->kind=="爆炸印")seen.insert(e->identity.value);
    for(int t=0;t<max_ticks;++t){
        f.run(1);
        for(const auto& e:*m.battle.runtime.entities.list()){
            if(e->kind=="爆炸印"&&!seen.count(e->identity.value)){
                const auto& p=e->motion.get();
                return Point{p.x+tile,p.y+tile*2.};
            }
        }
    }
    return std::nullopt;
}
}

J pvp83_checks(){
    J rows=J::array();
    // 1) 14 项平衡改动：内核 ColdCatalog 与界面 pm_catalog 一致，草坪描述与斩首雪人冷却同步。
    rows.push_back(scenario("83.catalog_balance",[](){
        Fixture f(decks({"plant:忧郁蘑菇","plant:芦笋战机","plant:石块","plant:草坪"},{"zombie:脑光墓碑"}));auto& m=*f.match;
        const std::vector<std::tuple<std::string,std::optional<double>,std::optional<double>>> expected{
            {"plant:忧郁蘑菇",150.,28.},
            {"plant:芦笋战机",225.,std::nullopt},
            {"plant:石块",0.,24.},
            {"plant:草坪",25.,40.},
            {"zombie:脑光墓碑",std::nullopt,12.},
            {"zombie:水上脑光墓碑",std::nullopt,8.},
            {"zombie:双生脑光墓碑",std::nullopt,24.},
            {"zombie:水上双生脑光墓碑",std::nullopt,16.},
            {"zombie:成长脑光墓碑",std::nullopt,12.},
            {"zombie:水上成长脑光墓碑",std::nullopt,8.},
            {"zombie:气球僵尸",0.,std::nullopt},
            {"zombie:矿工僵尸",60.,std::nullopt},
            {"zombie:雪人僵尸",std::nullopt,48.},
            {"zombie:铁桶僵尸",std::nullopt,32.},
            {"zombie:鸭子铁桶僵尸",std::nullopt,16.},
            {"zombie:垃圾桶僵尸",std::nullopt,20.},
            {"zombie:铁桶钢门僵尸",std::nullopt,36.},
        };
        J out=J::object();
        for(const auto& [key,cost,cd]:expected){
            const auto c=m.catalog.resolve(key,{});
            J row=J::object();
            if(cost){
                near(c.cost,*cost,key+" cost");
                near(pvp83::ui_field(key,"cost"),*cost,key+" UI cost");
                row["cost"]=c.cost;
            }
            if(cd){
                near(c.cooldown,*cd,key+" cooldown");
                near(pvp83::ui_field(key,"cooldown"),*cd,key+" UI cooldown");
                row["cooldown"]=c.cooldown;
            }
            out[key]=row;
        }
        const std::vector<std::string> head{"zsecret:斩首行动"};
        near(m.catalog.resolve("zombie:雪人僵尸",head).cooldown,36.,"斩首行动 snowman cd");
        near(pvp83::ui_field("zombie:雪人僵尸","cooldown",head),36.,"斩首行动 snowman UI cd");
        const auto lawn_desc=py_str(rd(pm_catalog::f_actual_card(Args{V("plant:草坪"),V::list()}),V("description")));
        expect(lawn_desc.find("40秒冷却")!=std::string::npos&&lawn_desc.find("28秒冷却")==std::string::npos,"lawn description: "+lawn_desc);
        return out;
    }));
    // 2) 两张新秘籍元数据、前体规则、禁卡联动、选卡词表、图鉴与图标像素验证。
    rows.push_back(scenario("83.secrets_metadata_and_icons",[](){
        Fixture f(decks({"plant:玉米加农炮","secret:透视"},{"zombie:脑光墓碑","zsecret:腐化"}));auto& m=*f.match;
        const auto& corrupt=m.catalog.at("zsecret:腐化");
        const auto& xray=m.catalog.at("secret:透视");
        expect(corrupt.side=="zombie"&&corrupt.category=="secret"&&corrupt.asset=="腐化草坪","corrupt card meta");
        expect(!corrupt.dependency.present()||corrupt.dependency.is_null()||corrupt.dependency.get().empty(),"corrupt must not lock precursor");
        expect(xray.side=="plant"&&xray.category=="secret"&&xray.asset=="轰炸","xray card meta");
        expect(xray.dependency.present()&&xray.dependency.get()=="plant:玉米加农炮","xray precursor lock");
        const auto validate=[](const char* side,const V& deck){return pm_catalog::f_validate_deck(Args{V(side),deck});};
        expect(!validate("zombie",V::list({V("zombie:脑光墓碑"),V("zsecret:腐化")})).truthy(),"corrupt should not require precursor");
        expect(validate("plant",V::list({V("plant:向日葵"),V("secret:透视")})).truthy(),"xray must require cob cannon");
        expect(!validate("plant",V::list({V("plant:玉米加农炮"),V("secret:透视")})).truthy(),"xray with cob cannon rejected");
        const std::vector<std::string> ban_cob{"plant:玉米加农炮"},ban_peas{"zombie:豌豆僵尸","zombie:机枪僵尸"};
        expect(!m.catalog.allowed("secret:透视",ban_cob),"banning cob cannon must block xray");
        expect(m.catalog.allowed("zsecret:腐化",ban_peas),"banning pea zombies must not block corrupt");
        for(const std::string key:{"zsecret:腐化","secret:透视"}){
            const auto card=rd(pm_catalog::CARDS,V(key));
            expect(!py_str(pm_almanac_text::f_brief(Args{card})).empty(),"empty brief "+key);
            expect(!py_str(pm_catalog::f_describe(Args({V(key)},{{SY("detailed"),V(true)}}))).empty(),"empty detailed "+key);
        }
        const auto& model=ranked_fast_heads::configured();
        expect(bool(model),"missing draft head model");
        for(const std::string key:{"zsecret:腐化","secret:透视"}){
            const auto id=model->id(key);
            expect(model->plant.coverage.at(id)&&model->zombie.coverage.at(id),"draft coverage "+key);
        }
        const auto& policy=seat_policy::installed();
        const auto& pkeys=policy.at("draft").at("keys");
        auto in_keys=[&](const std::string& k){return std::find(pkeys.begin(),pkeys.end(),k)!=pkeys.end();};
        expect(in_keys("zsecret:腐化")&&in_keys("secret:透视"),"seat policy draft keys missing PvP83 secrets");
        const auto& pools=solo77::campaign_pools();
        expect(std::any_of(pools.plants.begin(),pools.plants.end(),[](const auto& c){return c.key=="secret:透视"&&c.secret;}),"campaign pool xray");
        expect(std::any_of(pools.zombies.begin(),pools.zombies.end(),[](const auto& c){return c.key=="zsecret:腐化"&&c.secret;}),"campaign pool corrupt");
        expect(pvp76r2::precursor_in_roster("zsecret:腐化",{"zombie:豌豆僵尸"}),"campaign corrupt precursor pea");
        expect(pvp76r2::precursor_in_roster("zsecret:腐化",{"zombie:机枪僵尸"}),"campaign corrupt precursor gatling");
        // Verify real icon rendering: 腐化草坪 (brown-tinted 草) and 轰炸 (red cannon fire icon).
        V pg=pg::pygame_module();
        V screen=callm(pg::display_module(),Sym("set_mode"),Args{V::tuple({V(320),V(240)})});
        auto h=battle_from_scenario({{"seed",8302}});
        auto assets=callm(h.bridge,SY("combat_payload"),Args{}).idx(2);
        V renderer=pm_rendering::new_Renderer(Args{pg,screen,h.bridge,assets});
        V grass=callm(renderer,SY("artwork"),Args{SV("草")});
        V corrupt_icon=callm(renderer,SY("artwork"),Args{SV("腐化草坪")});
        V bomb_icon=callm(renderer,SY("artwork"),Args{SV("轰炸")});
        callm(h.battle,SY("close"),Args{});
        expect(!grass.is_none()&&!corrupt_icon.is_none()&&!bomb_icon.is_none(),"missing icon artwork");
        const auto gp=texture74::pixels(grass),cp=texture74::pixels(corrupt_icon),bp=texture74::pixels(bomb_icon);
        expect(!gp.empty()&&gp.size()==cp.size()&&!bp.empty(),"icon pixel buffer mismatch");
        expect(gp!=cp,"corrupt icon must differ from green grass");
        int tinted_pixels=0;
        for(size_t i=0;i<gp.size();++i){
            const uint32_t a=gp[i]&0xffu;if(!a)continue;
            const uint32_t gr=(gp[i]>>24)&0xffu,gg=(gp[i]>>16)&0xffu,gb=(gp[i]>>8)&0xffu;
            const uint32_t cr=(cp[i]>>24)&0xffu,cg=(cp[i]>>16)&0xffu,cb=(cp[i]>>8)&0xffu;
            if(gg>0&&cg<gg&&cr<=gr&&cb<=gb)++tinted_pixels;
        }
        expect(tinted_pixels>0,"corrupt grass icon did not apply brown RGB multiply tint");
        return J{{"corrupt_pixels",cp.size()},{"tinted_pixels",tinted_pixels},{"bomb_pixels",bp.size()},{"draft_vocab",model->keys.size()}};
    }));
    // 3) 腐化秘籍：普通/红火/蓝火僵尸豌豆破坏自然与卡牌草坪/石块；无秘籍、非草石块、魅惑/反弹豌豆不破坏。
    rows.push_back(scenario("83.corrupt_secret_blocks",[](){
        auto fire_pea=[](Fixture& f,Point origin,double angle,const std::string& fire_state,bool friendly=false){
            auto& m=*f.match;
            const auto before=m.battle.runtime.entities.list()->size();
            expect(m.peas.raw_spawn(origin,angle,friendly),"spawn pea failed");
            auto& list=*m.battle.runtime.entities.list();
            expect(list.size()>before,"pea entity missing");
            auto e=list.back();
            if(!fire_state.empty())e->source.zombie_fire.set(fire_state);
            return e;
        };
        J evidence=J::array();
        // (a) With zsecret:腐化, normal / red fire / blue fire zombie peas destroy natural 草 and 石 blocks (above and below water_surface)
        //     and plants standing on top lose support and die.
        for(const std::string block:{"草","石"})for(const std::string fire:{"","fire","blue"}){
            Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:豌豆僵尸","zsecret:腐化"}));auto& m=*f.match;
            const double tile=f.tile();
            const int row=18,col=35;
            auto& cell=m.battle.terrain.native_at(row,col);
            cell.block.set(block);cell.block_color.set(std::vector<int64_t>{195,155,115});
            m.battle.terrain.native_at(row-1,col).block.set("空");
            // Ensure path from col+2 to col is empty.
            m.battle.terrain.native_at(row,col+1).block.set("空");
            m.battle.terrain.native_at(row,col+2).block.set("空");
            auto top_plant=f.plant("坚果",(col+.5)*tile,1.,row*tile);
            top_plant->cell={row-1,col};
            m.battle.terrain.native_at(row-1,col).plant.set(true);
            const auto rev_before=m.published.terrain.revision;
            fire_pea(f,{(col+2.2)*tile,(row+.5)*tile},180.,fire,false);
            f.run(220);
            expect(m.battle.terrain.native_at(row,col).block.get()=="空","corrupt "+block+" fire="+fire+" not destroyed");
            expect(!m.battle.terrain.native_at(row,col).block_color.present(),"block_color not cleared");
            expect(m.published.terrain.revision>rev_before,"public terrain revision did not advance");
            expect(top_plant->dead.present()||top_plant->hp.or_missing(0.)<=0.,"plant on destroyed "+block+" survived");
            evidence.push_back({{"kind","natural_"+block},{"fire",fire.empty()?"normal":fire},{"destroyed",true}});
        }
        // (b) Card-placed 草坪 and 石块 via deploy() are also destroyed by corrupt zombie peas (including below water_surface).
        {
            Fixture f(decks({"plant:草坪","plant:石块"},{"zombie:脑光墓碑","zombie:豌豆僵尸","zsecret:腐化"}));auto& m=*f.match;
            const double tile=f.tile();
            const int row=18,col_lawn=34,col_stone=38;
            // Provide adjacent solid anchors so both 草坪 and 石块 deployments are legal.
            f.hero_at(Seat::plant,(col_lawn+1.)*tile,20.*tile);
            m.battle.terrain.native_at(row,col_lawn).block.set("空");
            m.battle.terrain.native_at(row,col_lawn-1).block.set("土");
            m.battle.terrain.native_at(row,col_lawn+1).block.set("空");
            m.battle.terrain.native_at(row,col_stone).block.set("空");
            m.battle.terrain.native_at(row,col_stone-1).block.set("土");
            m.battle.terrain.native_at(row,col_stone+1).block.set("空");
            const auto err_lawn=deploy(f,Seat::plant,"plant:草坪",(col_lawn+.5)*tile,(row+.5)*tile,1);
            expect(err_lawn.empty(),"deploy lawn failed: "+err_lawn);
            f.hero_at(Seat::plant,(col_stone-1.)*tile,20.*tile);
            const auto err_stone=deploy(f,Seat::plant,"plant:石块",(col_stone+.5)*tile,(row+.5)*tile,1);
            expect(err_stone.empty(),"deploy stone failed: "+err_stone);
            expect(m.battle.terrain.native_at(row,col_lawn).block.get()=="草","deployed lawn block missing");
            expect(m.battle.terrain.native_at(row,col_stone).block.get()=="石","deployed stone block missing");
            fire_pea(f,{(col_lawn+1.8)*tile,(row+.5)*tile},180.,"fire",false);
            fire_pea(f,{(col_stone+1.8)*tile,(row+.5)*tile},180.,"blue",false);
            // Also test a natural stone block at or below water_surface (above bottom bedrock row).
            const int deep_row=std::min(m.battle.terrain.rows()-2,int(m.battle.terrain.water_surface));
            const int deep_col=42;
            m.battle.terrain.native_at(deep_row,deep_col).block.set("石");
            m.battle.terrain.native_at(deep_row,deep_col+1).block.set("空");
            m.battle.terrain.native_at(deep_row,deep_col+2).block.set("空");
            fire_pea(f,{(deep_col+1.8)*tile,(deep_row+.5)*tile},180.,"",false);
            f.run(220);
            expect(m.battle.terrain.native_at(row,col_lawn).block.get()=="空","deployed lawn not corrupted");
            expect(m.battle.terrain.native_at(row,col_stone).block.get()=="空","deployed stone not corrupted");
            expect(m.battle.terrain.native_at(deep_row,deep_col).block.get()=="空","below-waterline stone not corrupted");
            evidence.push_back({{"kind","deployed_and_deep"},{"destroyed",true}});
        }
        // (c) Real Torch ignition (火炬树桩 & 蓝火) + Zombie Dave with zsecret:豌豆.
        {
            Fixture f(decks({"plant:火炬树桩","secret:蓝火"},{"zombie:脑光墓碑","zsecret:豌豆","zsecret:腐化"}));auto& m=*f.match;
            const double tile=f.tile();
            const int row=18,col=32;
            m.battle.terrain.native_at(row,col).block.set("草");
            for(int c=col+1;c<=col+5;++c)m.battle.terrain.native_at(row,c).block.set("空");
            m.battle.terrain.native_at(row+1,col+2).block.set("土");
            auto torch=f.plant("火炬树桩",(col+2.5)*tile,1.,(row+1.)*tile);
            torch->cell={row,col+2};m.battle.terrain.native_at(row,col+2).plant.set(true);
            auto pea=fire_pea(f,{(col+4.2)*tile,(row+.5)*tile},180.,"",false);
            bool saw_blue=false;
            for(int t=0;t<350;++t){
                f.run(1);
                if(pea->source.zombie_fire.or_missing("")=="blue")saw_blue=true;
                if(m.battle.terrain.native_at(row,col).block.get()=="空")break;
            }
            expect(saw_blue,"zombie pea did not ignite to blue fire through blue torch");
            expect(m.battle.terrain.native_at(row,col).block.get()=="空","blue-ignited zombie pea did not corrupt grass");
            evidence.push_back({{"kind","real_blue_torch_corrupt"},{"saw_blue",saw_blue}});
        }
        // (d) Negative checks: without zsecret:腐化; non-grass/stone blocks (土/木板/基岩); charmed pea; reflected pea (旋转菠萝).
        {
            Fixture f(decks({"plant:旋转菠萝"},{"zombie:脑光墓碑","zombie:豌豆僵尸"}));auto& m=*f.match;
            const double tile=f.tile();const int row=18,col=35;
            m.battle.terrain.native_at(row,col).block.set("草");
            m.battle.terrain.native_at(row,col+1).block.set("空");
            fire_pea(f,{(col+1.8)*tile,(row+.5)*tile},180.,"fire",false);
            f.run(200);
            expect(m.battle.terrain.native_at(row,col).block.get()=="草","control without corrupt broke grass");
        }
        {
            Fixture f(decks({"plant:旋转菠萝"},{"zombie:脑光墓碑","zombie:豌豆僵尸","zsecret:腐化"}));auto& m=*f.match;
            const double tile=f.tile();const int row=18;
            for(const auto& [col,block]:std::vector<std::pair<int,std::string>>{{30,"土"},{34,"木板"},{38,"基岩"}}){
                m.battle.terrain.native_at(row,col).block.set(block);
                m.battle.terrain.native_at(row,col+1).block.set("空");
                fire_pea(f,{(col+1.8)*tile,(row+.5)*tile},180.,"blue",false);
            }
            // Charmed friendly pea hitting 草 must NOT destroy it.
            const int charm_col=42;
            m.battle.terrain.native_at(row,charm_col).block.set("草");
            m.battle.terrain.native_at(row,charm_col+1).block.set("空");
            fire_pea(f,{(charm_col+1.8)*tile,(row+.5)*tile},180.,"",true);
            // Reflected zombie pea via 旋转菠萝 flying back into 石 must NOT destroy it.
            const int refl_col=48;
            m.battle.terrain.native_at(row,refl_col).block.set("石");
            for(int c=refl_col-3;c<refl_col;++c)m.battle.terrain.native_at(row,c).block.set("空");
            auto pine=f.plant("旋转菠萝",(refl_col-2.5)*tile,1.,(row+.5)*tile);
            pine->cell={row,refl_col-2};
            fire_pea(f,{(refl_col-1.5)*tile,(row+.5)*tile},180.,"",false);
            f.run(260);
            expect(m.battle.terrain.native_at(row,30).block.get()=="土","土 corrupted");
            expect(m.battle.terrain.native_at(row,34).block.get()=="木板","木板 corrupted");
            expect(m.battle.terrain.native_at(row,38).block.get()=="基岩","基岩 corrupted");
            expect(m.battle.terrain.native_at(row,charm_col).block.get()=="草","charmed pea corrupted grass");
            expect(m.battle.terrain.native_at(row,refl_col).block.get()=="石","reflected pea corrupted stone");
            evidence.push_back({{"kind","negatives_preserved"},{"ok",true}});
        }
        return J{{"cases",evidence}};
    }));
    // 4) 透视秘籍：玉米加农炮穿透发射顶板、落点上方方块/水域及途中敌方单位，只在指定落点爆炸。
    rows.push_back(scenario("83.xray_cannon_pierce",[](){
        // (a) Control without secret:透视 explodes early on overhead stone roof above the target.
        Point control_blast{};
        {
            Fixture f(decks({"plant:玉米加农炮"},{"zombie:脑光墓碑","zombie:普通僵尸"}));auto& m=*f.match;
            const double tile=f.tile();
            const int cannon_col=30,target_col=40,roof_row=12,target_row=18;
            auto cannon=f.plant("玉米加农炮",(cannon_col+.5)*tile,1.,20.*tile);
            for(int c=target_col-1;c<=target_col+1;++c)m.battle.terrain.native_at(roof_row,c).block.set("石");
            const double tx=(target_col+.5)*tile,ty=(target_row+.5)*tile;
            const auto blast=pvp83::fire_and_track_blast(f,cannon,tx,ty);
            expect(blast.has_value(),"control cob did not explode");
            control_blast=*blast;
            expect(control_blast.y<(roof_row+1.5)*tile,"control cob should detonate on overhead roof, got y="+std::to_string(control_blast.y));
        }
        // (b) With secret:透视: ceiling over cannon + roof over target + intermediate airborne zombie above target
        //     -> shell passes through all of them and explodes strictly at {tx, ty}.
        Point xray_blast{};
        {
            Fixture f(decks({"plant:玉米加农炮","secret:透视"},{"zombie:脑光墓碑","zombie:普通僵尸","zombie:气球僵尸"}));auto& m=*f.match;
            const double tile=f.tile();
            const int cannon_col=30,target_col=40,roof_row=11,target_row=19;
            auto cannon=f.plant("玉米加农炮",(cannon_col+.5)*tile,1.,20.*tile);
            // Solid roof right above the cannon AND right above the target.
            for(int c=cannon_col-1;c<=cannon_col+1;++c)m.battle.terrain.native_at(16,c).block.set("石");
            for(int c=target_col-1;c<=target_col+1;++c)m.battle.terrain.native_at(roof_row,c).block.set("石");
            const double tx=(target_col+.35)*tile,ty=(target_row+.25)*tile;
            // Intermediate airborne enemy directly in shell path, well outside the 2.5*tile blast radius at ty.
            auto blocker=f.zombie("气球僵尸",tx,-1.,(roof_row+2.5)*tile);
            blocker->body.hp=500.;
            // Ground target inside blast radius at {tx, ty}.
            auto victim=f.zombie("普通僵尸",tx,-1.,ty);
            victim->native.move_speed.set(.001);victim->body.butter.set(100000.);
            const auto blast=pvp83::fire_and_track_blast(f,cannon,tx,ty);
            expect(blast.has_value(),"xray cob did not explode");
            xray_blast=*blast;
            near(xray_blast.x,tx,"xray blast x",1e-3);
            near(xray_blast.y,ty,"xray blast y",1e-3);
            expect(m.battle.terrain.native_at(roof_row,target_col).block.get()=="石","roof should remain intact");
            expect(blocker->body.hp>0.&&!blocker->body.ash.present(),"intermediate enemy triggered or died early");
            expect(victim->body.ash.present()||victim->body.hp<=0.,"target enemy at blast point survived");
        }
        // (c) With secret:透视: mid-air click explodes strictly in mid-air and kills an airborne Balloon Zombie.
        Point air_blast{};
        {
            Fixture f(decks({"plant:玉米加农炮","secret:透视"},{"zombie:脑光墓碑","zombie:气球僵尸"}));auto& m=*f.match;
            const double tile=f.tile();
            auto cannon=f.plant("玉米加农炮",30.5*tile,1.,20.*tile);
            const double tx=42.2*tile,ty=10.5*tile;
            auto balloon=f.zombie("气球僵尸",tx,-1.,ty);
            balloon->body.butter.set(100000.);
            cannon->cannon_cd.set(0.);cannon->cannon_animation.set(0.);
            expect(pvp83::cannon_cmd(f,(cannon->cell.x+.5)*tile,(cannon->cell.y+.5)*tile).empty(),"select air cannon");
            expect(pvp83::cannon_cmd(f,tx,ty).empty(),"fire air cannon");
            std::optional<Point> blast;
            for(int t=0;t<3500&&!blast;++t){
                // Keep balloon hovering at the aimed mid-air spot (empty air above and below).
                balloon->body.motion.get()={tx,ty,0.,0.};
                f.run(1);
                for(const auto& e:*m.battle.runtime.entities.list())
                    if(e->kind=="爆炸印"){const auto& p=e->motion.get();blast=Point{p.x+tile,p.y+tile*2.};break;}
            }
            expect(blast.has_value(),"air xray cob did not explode");
            air_blast=*blast;
            near(air_blast.x,tx,"air xray blast x",1e-3);
            near(air_blast.y,ty,"air xray blast y",1e-3);
            expect(balloon->body.ash.present()||balloon->body.hp<=0.,"mid-air balloon survived xray blast");
        }
        // (d) With secret:透视: underwater target passes through water without slowing/early detonation;
        //     Imitater cob cannon also pierces cleanly.
        Point water_blast{};
        {
            Fixture f(decks({"plant:玉米加农炮","secret:透视"},{"zombie:脑光墓碑"}));auto& m=*f.match;
            const double tile=f.tile();
            auto cannon=f.plant("玉米加农炮",30.5*tile,1.,20.*tile);
            cannon->monochrome.set(DeathMarker(0.));
            for(int r=14;r<=21;++r)m.battle.terrain.native_at(r,44).block.set("水");
            const double tx=44.5*tile,ty=21.2*tile;
            const auto blast=pvp83::fire_and_track_blast(f,cannon,tx,ty);
            expect(blast.has_value(),"underwater imitater xray cob did not explode");
            water_blast=*blast;
            near(water_blast.x,tx,"water xray blast x",1e-3);
            near(water_blast.y,ty,"water xray blast y",1e-3);
        }
        return J{{"control_y",control_blast.y},{"xray",{xray_blast.x,xray_blast.y}},{"air",{air_blast.x,air_blast.y}},{"water",{water_blast.x,water_blast.y}}};
    }));
    return rows;
}
