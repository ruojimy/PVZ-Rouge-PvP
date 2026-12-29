// PvP84 r3. Exercise live targets, dropped equipment, native shots and the update screen.
J pvp84r3_checks(){
    J rows=J::array();
    rows.push_back(scenario("84r3.cards",[](){
        Fixture f(decks({"plant:忧郁蘑菇","plant:大喷菇","secret:雷霆","plant:海蘑菇","secret:水兵"},
                        {"zombie:脑光墓碑","zombie:报纸僵尸","zsecret:阿姆斯特朗","zsecret:蹦蹦"}));
        auto& m=*f.match;J result=J::object();
        for(auto [key,cost]:std::map<std::string,int>{{"plant:胆小菇",15},{"plant:海蘑菇",15},{"plant:毁灭菇",125},
                {"zombie:梯子僵尸",100},{"zombie:传送带僵尸",125},{"zombie:稻草人",40},{"zombie:垃圾桶僵尸",40}}){
            near(m.catalog.resolve(key,{}).cost,cost,key);
            near(pvp83::ui_field(key,"cost"),cost,key+" UI");result[key]["cost"]=cost;
        }
        for(auto [key,cd]:std::map<std::string,int>{{"plant:黄金蓓蕾",36},{"zombie:垃圾桶僵尸",28},{"zombie:传送带僵尸",32},{"zombie:气球僵尸",32}}){
            near(m.catalog.resolve(key,{}).cooldown,cd,key);
            near(pvp83::ui_field(key,"cooldown"),cd,key+" UI");result[key]["cd"]=cd;
        }
        const std::vector<std::string> books={"secret:水兵","secret:雷霆","zsecret:阿姆斯特朗","zsecret:蹦蹦"};
        for(auto [key,price]:std::map<std::string,int>{{"plant:海蘑菇",40},{"plant:大喷菇",75}}){
            near(m.catalog.resolve(key,books).cost,price,key+" day");
            near(m.catalog.resolve(key,books,{},true).cost,price+25.,key+" night");
            near(pvp83::ui_field(key,"cost",books),price,key+" book UI");
            result[key]["with_book"]={price,price+25};
        }
        near(f.plant("忧郁蘑菇")->hp.get(),12.,"gloom HP");
        near(pvp83::ui_field("plant:忧郁蘑菇","hp"),12.,"gloom UI HP");
        near(m.catalog.resolve("zombie:报纸僵尸",books).cooldown,36.,"Armstrong cooldown");
        near(pvp83::ui_field("zombie:报纸僵尸","cooldown",books),36.,"Armstrong UI");
        for(std::string kind:{"蹦蹦僵尸","黑蹦蹦僵尸"}){
            const auto key="zombie:"+kind;
            near(m.catalog.resolve(key,books).defense.get(),10.,key);
            near(pvp83::ui_field(key,"defense",books),10.,key+" UI");
            near(f.zombie(kind)->body.defense.get(),10.,key+" body");
        }
        expect(!py::in(V("defense"),pm_catalog::f_actual_card(Args{V("zombie:机枪僵尸"),V::list()})),"base gatling has defense");
        return result;
    }));
    for(bool king:{false,true})rows.push_back(scenario(king?"84r3.armor.king":"84r3.armor.plain",[=](){
        J zombies={"zombie:脑光墓碑","zombie:铁桶僵尸","zombie:普通僵尸","zombie:梯子僵尸","zsecret:二手"};
        if(king)zombies.push_back("zsecret:僵王出品");
        Fixture f(decks({"plant:坚果"},zombies));auto& m=*f.match;
        const double factor=king?1.30:1.,bonus=king?6.:0.;
        auto z=f.zombie("铁桶僵尸",1550.);
        const auto raw=m.services.bucket_hp;
        near(z->body.armor_hp,raw*factor,"bucket initial");
        near(z->armor_max.get(),raw*factor,"bucket max");
        near(m.battle.protection.bonus(*z),bonus,"equipped");
        auto hit=[&](const ZombieRef& target,double amount){m.chain.damage.ordinary(CombatTarget::zombie(target),1.,amount);};
        hit(z,20.);near(z->body.armor_hp,raw*factor-20.+bonus*.5,"equipped mitigation");
        hit(z,z->body.armor_hp+bonus*.5+1.);
        near(m.battle.protection.bonus(*z),0.,"broken");
        expect(m.zruntime.pickups.size()==1,"bucket did not drop");
        near(m.zruntime.pickups.front().hp,raw*factor*.75,"drop from maximum");
        auto taker=f.zombie("普通僵尸",1552.);
        m.zruntime.step(1./30.);
        near(taker->body.armor_hp,raw*factor*.75,"secondhand retains 75%");
        near(m.battle.protection.bonus(*taker),bonus,"secondhand defense");
        hit(taker,taker->body.armor_hp+bonus*.5+1.);
        expect(m.zruntime.pickups.empty(),"secondhand re-dropped");
        expect(m.services.gift(CombatTarget::zombie(taker),{1552.,960.}),"magnet gift");
        near(taker->body.armor_hp,raw*factor,"new gift");
        near(taker->armor_max.get(),raw*factor,"new gift maximum");
        near(m.battle.protection.bonus(*taker),bonus,"new gift defense");
        hit(taker,taker->body.armor_hp+bonus*.5+1.);
        expect(m.zruntime.pickups.size()==1,"new piece inherited spent drop");
        near(m.zruntime.pickups.front().hp,raw*factor*.75,"gift dropped once");
        auto ladder=f.zombie("梯子僵尸",1800.);
        near(ladder->body.hand_hp,250.*factor,"ladder HP");
        near(m.battle.protection.bonus(*ladder),bonus,"ladder defense");
        m.services.gift(CombatTarget::zombie(ladder),{1800.,960.});
        near(m.battle.protection.bonus(*ladder),bonus,"dual equipment does not stack");
        ladder->body.armor_hp=0.;near(m.battle.protection.bonus(*ladder),bonus,"hand remains");
        m.chain.damage.surface(CombatTarget::zombie(ladder),1.,ladder->body.hand_hp+bonus*.5+1.);
        near(m.battle.protection.bonus(*ladder),0.,"both broken");
        auto next=f.zombie("普通僵尸",1801.);
        m.zruntime.step(1./30.);
        near(next->body.hand_hp,250.*factor*.75,"secondhand ladder");
        near(m.battle.protection.bonus(*next),bonus,"secondhand hand defense");
        return J{{"base_bucket",raw},{"factor",factor},{"secondhand",raw*factor*.75},{"bonus",bonus}};
    }));
    rows.push_back(scenario("84r3.rally.both_flags",[](){
        Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:机枪僵尸","zsecret:散弹攻击","zsecret:汇流","zsecret:僵王出品"}));
        auto& m=*f.match;auto z=f.zombie("机枪僵尸",1600.);
        const auto speed=z->native.move_speed.get();
        const auto i=seat_index(Seat::zombie);
        auto& red=m.hero_flags.shared;auto& blue=m.hero_flags.by_seat[seat_index(Seat::zombie2)];
        for(int mask=0;mask<4;++mask){
            red.reset();blue.reset();
            if(mask&1)red=Point{1600.,960.};
            if(mask&2)blue=Point{1610.,960.};
            m.zruntime.step(1./30.);
            near(z->native.move_speed.get(),speed,"rally must not accelerate");
            const double bonus=mask?3.:0.;
            near(m.battle.protection.bonus(*z),bonus,"dual rally defense");
            double hp=z->body.hp;m.chain.damage.ordinary(CombatTarget::zombie(z),1.,20.);
            near(hp-z->body.hp,20.-(16.+bonus)*.5,"gatling + rally");
            near(z->body.defense.get(),16.,"base defense restored");
            const auto balance=m.resources.accounts[i].balance;
            auto dead=f.zombie("普通僵尸",1600.);dead->body.hp=0.;
            m.zruntime.on_unit_gone(NativeObject{dead});
            near(m.resources.accounts[i].balance-balance,mask?15.:0.,"refund exactly once");
        }
        m.services.gift(CombatTarget::zombie(z),{1600.,960.});
        const double hp=z->body.armor_hp;m.chain.damage.ordinary(CombatTarget::zombie(z),1.,20.);
        near(hp-z->body.armor_hp,7.5,"16+6+3 defense");
        z->body.motion.get().x+=7.*f.tile();near(m.battle.protection.bonus(*z),6.,"left both flags");
        return J{{"overlap",3},{"refund",15},{"maximum",25}};
    }));
    for(double ice:{0.,180.,1800.})rows.push_back(scenario("84r3.explosion."+std::to_string(int(ice)),[=](){
        Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:小丑僵尸","zombie:毁灭菇僵尸"}));
        auto& m=*f.match;
        auto clown=f.zombie("小丑僵尸",1550.);clown->body.ice.set(ice);
        NativeCommand c{NativeCommandKind::detonate};c.target=sval(clown->source.id.get());
        const auto error=m.native_commands.apply(Seat::zombie,c);
        expect(error.empty()==(ice==0.),"detonation gate "+error);
        if(ice>0.){expect(clown->body.hp>0.,"rejection killed clown");clown->body.hp=-299.;}
        f.run(8);
        bool explosion=false;
        for(const auto& e:*m.battle.runtime.entities.list())if(e->kind=="小丑爆炸")explosion=true;
        expect(explosion==(ice==0.),"clown explosion");
        auto z=f.zombie("毁灭菇僵尸",1880.);z->body.hp=0.;z->body.ice.set(ice);
        const bool detonated=m.chain.patch.trigger_doom(z);
        expect(z->patch.doom_exploded.or_missing(false)&&detonated==(ice==0.),"doom explosion");
        z->body.ice.set(0.);expect(!m.chain.patch.trigger_doom(z),"late explosion");
        return J{{"ice",ice},{"clown",explosion},{"doom",detonated},{"manual",error}};
    }));
    for(std::string bird:{"乌鸦","海盗鹦鹉"})for(std::string target:{"大蒜","体香","雷霆"})
        rows.push_back(scenario("84r3.bite."+bird+"."+target,[=](){
            Fixture f(decks({"plant:大蒜","secret:体香","plant:大喷菇","secret:雷霆"},{"zombie:脑光墓碑","zombie:乌鸦","zombie:海盗船长"}));
            auto& m=*f.match;
            f.hero_at(Seat::plant,target=="体香"?1512.:560.);
            auto z=f.zombie(bird,1512.,-1.,960.);
            if(target!="体香")f.plant(target=="大蒜"?"大蒜":"大喷菇",1512.);
            z->native.biting.set(0.);
            for(int i=0;i<120&&z->body.stun.or_missing(0.)<=0.;++i)f.run(1);
            const double stun=z->body.stun.or_missing(0.);
            expect(stun>177.&&stun<=187.5,"expected 187.5 stun ticks minus elapsed, saw "+std::to_string(stun));
            return J{{"stun_ticks_after_frame",stun}};
        }));
    for(bool corrupt:{false,true})for(std::string fire:{"","fire","blue"})
        rows.push_back(scenario(std::string("84r3.dave_pea.")+(corrupt?"on.":"off.")+fire,[=](){
            J z={"zombie:脑光墓碑","zsecret:豌豆"};if(corrupt)z.push_back("zsecret:腐化");
            Fixture f(decks({"plant:坚果"},z));auto& m=*f.match;const double tile=f.tile();
            constexpr int row=18,col=32;
            for(int i=col-2;i<col+6;++i)m.battle.terrain.native_at(row,i).block.set("空");
            auto& block=m.battle.terrain.native_at(row,col).block;block.set(fire=="blue"?"石":"草");
            f.hero_at(Seat::zombie,(col+4.5)*tile,(row+2.1)*tile);
            f.hero_at(Seat::plant,(col-1.5)*tile,(row+1.5)*tile);
            m.battle.heroes.hero(Seat::zombie).frame.facing.set(-1.);
            const std::array<Seat,1> enemies{Seat::plant};
            const auto before=m.battle.runtime.entities.list()->size();
            expect(m.peas.hero_pea(Seat::zombie,enemies,m.battle.world_width.get()),"no Dave shot");
            expect(m.battle.runtime.entities.list()->size()>before,"no Dave pea entity");
            auto pea=m.battle.runtime.entities.list()->back();
            if(!fire.empty())pea->source.zombie_fire.set(fire);
            for(int i=0;i<250&&block.get()!="空";++i)f.run(1);
            expect((block.get()=="空")==corrupt,"Dave pea corrupt mismatch: "+block.get());
            return J{{"fire",fire},{"block",block.get()},{"corrupt",corrupt}};
        }));
    rows.push_back(scenario("84r3.update.screen",[](){
        auto h=battle_from_scenario({{"seed",843}});
        for(const auto& [w,height]:{std::pair{960,540},std::pair{1280,720}}){
            auto screen=callm(pg::display_module(),SY("set_mode"),Args{V::tuple({V(w),V(height)})});
            auto app=pm_app::new_Application(Args{pg::pygame_module(),screen,h.bridge});
            auto action=[&](const char* op){callm(app,SY("action"),Args{V::tuple({V("update84"),V(op)})});};
            auto state=getattr(app,SY("state"));
            setitem(state,V("tutorial_seen"),V(true));
            callm(app,SY("render"),Args{});action("open");
            expect(rd(state,V("screen"))==V("update84"),"open updates");
            for(int i=0;i<4;++i){
                callm(app,SY("render"),Args{});
                const auto renderer=getattr(app,SY("renderer"));
                const auto controls=getattr(renderer,SY("controls"));
                const auto logical=callm(getattr(renderer,SY("screen")),SY("get_size"),Args{});
                const auto lw=logical.idx(0).num(),lh=logical.idx(1).num();
                expect(controls.len()>=3,"missing update page controls");
                for(const auto& item:controls.items()){
                    const auto box=pg::rect_of(item.idx(0));
                    expect(box.x>=0&&box.y>=0&&box.x+box.w<=lw&&box.y+box.h<=lh,"control outside logical canvas");
                    auto physical=V::tuple({V(int((box.x+.5*box.w)*w/lw)),V(int((box.y+.5*box.h)*height/lh))});
                    const auto xy=callm(app,SY("logical_pos"),Args{physical});
                    const double x=xy.idx(0).num(),y=xy.idx(1).num();
                    expect(x>=box.x&&x<box.x+box.w&&y>=box.y&&y<box.y+box.h,"scaled pointer misses button");
                }
                callm(pg::image_module(),SY("save"),Args{screen,V(p8(armor_output/("update-"+std::to_string(w)+"-"+std::to_string(i)+".png")))});
                action("next");
            }
            action("previous");action("back");expect(rd(state,V("screen"))==V("home"),"update back");
        }
        return J{{"pages",4},{"sizes",2}};
    }));
    return rows;
}
