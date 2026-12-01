// Exercises the shipped bindings, native bite clock and concrete attack paths.
J charm79_checks(){
    J rows=J::array();
    const J cards=J::parse(dump(pm_catalog::CARDS));
    for(const auto& config:std::vector<std::pair<std::string,std::string>>{
            {"duel","none"},{"duel","plant"},{"duo","none"},{"duo","plant"},{"duo","plant2"}}){
        const auto& mode=config.first;const auto& holder=config.second;
        const std::string seat_case=mode+"-"+holder;
        J d=decks({"plant:魅惑菇"},{"zombie:脑光墓碑"});
        if(mode=="duo"){d["plant2"]=d["plant"];d["zombie2"]=d["zombie"];}
        if(holder!="none")d[holder].push_back("secret:魅惑");
        Fixture f(d,{{"mode",mode}});auto& m=*f.match;
        expect(m.navigation.charm_secret==(holder!="none"),"plant team charm secret");
        for(const auto& [key,card]:cards.items()){
            if(key.rfind("zombie:",0)!=0||card.value("behavior","")=="grave")continue;
            rows.push_back(scenario(key+"/"+seat_case,[&](){
                const std::string name=key.substr(7);
                auto z=f.zombie(name,1512.);
                if(z->terraria){
                    auto mushroom=f.plant("魅惑菇",1920.);
                    m.target_dispatch.damage(source_ref(z),mushroom,1.,1.);
                    expect(!z->source.charmed.present(),"Terraria mushroom immunity");
                    z->body.hp=0.;
                    return J{{"route","terraria"},{"mushroom_immune",true}};
                }
                // The fixture starts at completed entry. Sample the thief after its
                // entry stun and recovery so the contact measures an available bite.
                if(z->body.kind=="飞贼僵尸"){z->body.stun.erase();z->native.garlic.set(0.);}
                const size_t index=size_t(m.chain.zombie_index(z));
                auto other=f.zombie("普通僵尸",1512.);
                const auto target=CombatTarget::zombie(other);
                const bool innate=z->body.kind=="橄榄球僵尸"||z->body.kind=="黑橄榄球僵尸"||
                                 z->body.kind=="小鬼僵尸"||z->body.kind=="飞贼僵尸";
                const bool flyer=name=="海盗鹦鹉"||name=="乌鸦";
                const bool vehicle=z->body.kind=="投篮车僵尸"||z->body.kind=="雪橇车僵尸";
                const bool passive=z->patch.no_attack.or_missing(false);
                J out={{"route",flyer?"flyer":vehicle?"vehicle":passive?"passive":"mobile"},{"innate_fast",innate}};
                for(bool charmed:{false,true}){
                    if(charmed){z->source.charmed.set(350.);other->source.charmed.erase();}
                    else{z->source.charmed.erase();other->source.charmed.set(350.);}
                    const Seat side=charmed?Seat::plant:Seat::zombie;
                    HeroContext scope(m.world,{charmed?Seat::zombie:Seat::plant,side,CombatPhase::zombies,source_ref(z),{}});
                    const double damage=m.concrete.bite_damage(z,target);
                    z->native.biting.set(80.);
                    m.mobile.advance(index);
                    out[charmed?"outgoing":"incoming"]=damage;
                    out[charmed?"charmed_clock":"normal_clock"]=80.-z->native.biting.get();
                    if(!flyer&&!vehicle){
                        // In the native contact step the charmed body initiates the
                        // exchange. A size-two opponent can deliver its return bite.
                        z->body.motion.get()={1512.,960.,0.,0.};other->body.motion.get()={1512.,960.,0.,0.};
                        z->native.biting.set(0.);other->native.biting.set(0.);
                        other->body.hp=1000.;
                        const auto actor=charmed?z:other;
                        HeroContext bite(m.world,{Seat::zombie,Seat::plant,CombatPhase::zombies,source_ref(actor),{}});
                        m.mobile.advance(size_t(m.chain.zombie_index(actor)));
                        out[charmed?"contact_out":"contact_in"]=1000.-other->body.hp;
                    }
                }
                z->body.hp=0.;other->body.hp=0.;
                return out;
            }));
        }
        rows.push_back(scenario("projectile/"+seat_case,[&](){
            auto victim=f.zombie("普通僵尸",2400.);victim->source.charmed.set(350.);
            const auto center=m.target_dispatch.point(CombatTarget::zombie(victim));
            auto shot=std::make_shared<Entity>("僵尸豌豆",-1.,Motion{center.x,center.y,-2.,0.});
            shot->source.owner.set("zombie");shot->source.projectile.set(shot->kind);shot->source.zombie_projectile=true;
            shot->pea.zombie_pea.set(true);shot->pea.previous_x.set(center.x+12.);shot->pea.previous_y.set(center.y);shot->facing=-1.;
            const double before=victim->body.hp;expect(m.peas.hit(shot),"projectile missed");
            const double loss=before-victim->body.hp;victim->body.hp=0.;return J{{"loss",loss}};
        }));
        for(bool charmed:{false,true}){
            rows.push_back(scenario("crush/"+seat_case+(charmed?"/ally":"/enemy"),[&](){
                const double x=charmed?2544.:2736.;
                auto plant=f.plant("坚果",x);
                auto cart=f.zombie("投篮车僵尸",x);
                if(charmed)cart->source.charmed.set(350.);
                const auto owner=charmed?Seat::plant:Seat::zombie;
                HeroContext scope(m.world,{charmed?Seat::zombie:Seat::plant,owner,CombatPhase::zombies,source_ref(cart),{}});
                ZombieMotionFrame land;land.index=size_t(m.chain.zombie_index(cart));land.cell=plant->cell;
                const double before=plant->hp.get();m.zombies.finish(land);cart->body.hp=0.;
                return J{{"crushed",plant->dead.present()||plant->hp.get()<=0.},{"survivor_hp_unchanged",plant->hp.get()==before}};
            }));
        }
        for(const auto& name:{"普通僵尸","黑蹦蹦僵尸"}){
            rows.push_back(scenario(std::string("mushroom/")+name+"/"+seat_case,[&](){
                Fixture pair(d,{{"mode",mode}});auto& p=*pair.match;
                auto shroom=pair.plant("魅惑菇",1512.);shroom->sleep.erase();
                auto z=pair.zombie(name,(shroom->cell.x+.5)*pair.tile(),-1.,(shroom->cell.y+1.)*pair.tile());
                z->native.biting.set(0.);
                HeroContext scope(p.world,{Seat::plant,Seat::zombie,CombatPhase::zombies,source_ref(z),{}});
                p.mobile.advance(size_t(p.chain.zombie_index(z)));
                return J{{"converted",z->source.charmed.present()&&p.world.owner(source_ref(z))==Seat::plant},
                         {"consumed",shroom->dead.present()}};
            }));
        }
        for(const std::string state:{"paper-intact","paper-broken","grave-above","grave-half","grave-below"}){
            for(bool charmed:{false,true}){
                rows.push_back(scenario("state/"+state+"/"+seat_case+(charmed?"/out":"/in"),[&](){
                    Fixture pair(d,{{"mode",mode}});auto& p=*pair.match;
                    const bool paper=state.find("paper-")==0;
                    auto z=pair.zombie(paper?"报纸僵尸":"墓碑吞噬者僵尸",1512.);
                    const size_t index=size_t(p.chain.zombie_index(z));
                    const auto target=CombatTarget::zombie(z);
                    if(paper)expect(z->body.hand=="报纸"&&z->body.hand_hp>0.,"missing original paper");
                    if(state=="paper-broken"){
                        p.chain.damage.surface(target,1.,z->body.hand_hp);
                        expect(z->body.hand.empty(),"paper not dropped by surface hit");
                        p.mobile.advance(index);
                        expect(z->body.berserk.present()&&z->native.garlic.get()>0.,"missing native newspaper roar");
                        for(int i=0;i<410&&z->native.garlic.get()>0.;++i)p.mobile.advance(index);
                        expect(z->native.garlic.get()==0.,"newspaper roar did not end");
                    }
                    const double half=z->max_hp.get()*.5;
                    if(!paper)z->body.hp=half+(state=="grave-above"?1.:state=="grave-below"?-1.:0.);
                    const double at_attack=z->body.hp;
                    auto victim=pair.zombie("普通僵尸",1512.);victim->body.hp=1000.;
                    if(charmed){z->source.charmed.set(350.);victim->body.size.set(1.);}
                    else victim->source.charmed.set(350.);
                    const Seat owner=charmed?Seat::plant:Seat::zombie;
                    HeroContext context(p.world,{charmed?Seat::zombie:Seat::plant,owner,CombatPhase::zombies,source_ref(z),{}});
                    z->native.biting.set(80.);p.mobile.advance(index);
                    const double clock=80.-z->native.biting.get();
                    z->body.motion.get()={1512.,960.,0.,0.};z->native.biting.set(0.);victim->native.biting.set(0.);
                    const auto actor=charmed?z:victim;
                    const double packet=p.concrete.bite_damage(z,CombatTarget::zombie(victim));
                    HeroContext contact(p.world,{Seat::zombie,Seat::plant,CombatPhase::zombies,source_ref(actor),{}});
                    p.mobile.advance(size_t(p.chain.zombie_index(actor)));
                    return J{{"loss",1000.-victim->body.hp},{"packet",packet},{"clock",clock},
                             {"hp_at_attack",at_attack},{"max_hp",z->max_hp.get()},{"berserk",z->body.berserk.present()}};
                }));
            }
        }
        // Contact is produced by a real mobile bite or the flying controller.
        for(const auto& name:{"普通僵尸","黑蹦蹦僵尸","海盗鹦鹉","乌鸦"}){
            const bool flying=std::string(name)=="乌鸦"||std::string(name)=="海盗鹦鹉";
            for(bool charmed:{false,true}){
                rows.push_back(scenario(std::string("contact/")+name+"/"+seat_case+(charmed?"/out":"/in"),[&](){
                    Fixture pair(d,{{"mode",mode}});auto& p=*pair.match;
                    auto z=pair.zombie(name,1512.),victim=pair.zombie("普通僵尸",1512.);
                    if(charmed)z->source.charmed.set(350.);else victim->source.charmed.set(350.);
                    z->native.biting.set(0.);victim->native.biting.set(0.);
                    victim->body.hp=1000.;
                    auto actor=flying||charmed?z:victim;
                    HeroContext scope(p.world,{actor->source.charmed.present()?Seat::zombie:Seat::plant,
                        actor->source.charmed.present()?Seat::plant:Seat::zombie,CombatPhase::zombies,source_ref(actor),{}});
                    const auto i=size_t(p.chain.zombie_index(actor));
                    if(flying){
                        // Match the feet offset of the two collision centers.
                        const auto a=p.target_dispatch.point(CombatTarget::zombie(actor)),b=p.target_dispatch.point(CombatTarget::zombie(victim));
                        actor->body.motion.get().y+=b.y-a.y;
                        p.queries.invalidate();p.controller.gate(i);p.controller.finish();
                    }else p.mobile.advance(i);
                    return J{{"loss",1000.-victim->body.hp}};
                }));
            }
        }
        for(const auto& name:{"蹦蹦僵尸","黑蹦蹦僵尸"}){
            for(bool charmed:{false,true}){
                rows.push_back(scenario(std::string("stomp/")+name+"/"+seat_case+(charmed?"/out":"/in"),[&](){
                    auto z=f.zombie(name,2064.),v=f.zombie("普通僵尸",2064.);
                    if(charmed)z->source.charmed.set(350.);else v->source.charmed.set(350.);
                    ZombieMotionFrame land;land.index=size_t(m.chain.zombie_index(z));land.collision=1;
                    land.cell=player_flood_seed({2064.,960.},f.tile());land.can_bite=false;
                    const double before=v->body.hp;
                    HeroContext scope(m.world,{charmed?Seat::zombie:Seat::plant,charmed?Seat::plant:Seat::zombie,CombatPhase::zombies,source_ref(z),{}});
                    m.zombies.finish(land);const double loss=before-v->body.hp;z->body.hp=0.;v->body.hp=0.;
                    return J{{"loss",loss}};
                }));
            }
        }
    }
    return rows;
}
