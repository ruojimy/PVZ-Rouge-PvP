// PvP83 r4. Exercise production native ticks, including the post-engine clock cap.
J magnet83_checks(){
    J rows=J::array();
    rows.push_back(scenario("magnet.bucket_real_time",[](){
        Fixture f(decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:吸金磁僵尸","zombie:普通僵尸"}));
        auto& m=*f.match;
        auto source=f.zombie("吸金磁僵尸",1512.);
        std::vector<ZombieRef> recipients;
        for(int i=0;i<5;++i)recipients.push_back(f.zombie("普通僵尸",1584.+i*36.));
        const auto start=m.battle.heroes.tick;
        J times=J::array();
        auto advance=[&](int seconds){
            while(m.battle.heroes.tick-start<seconds*250){
                // Keep five eligible heads in range. The scheduler owns all clocks.
                source->body.motion.get()={1512.,960.,0.,0.};
                for(size_t i=0;i<recipients.size();++i)
                    recipients[i]->body.motion.get()={1584.+i*36.,960.,0.,0.};
                const auto before=m.battle.heroes.tick;
                m.scheduler.step();
                expect(m.battle.heroes.tick>before,"scheduler stopped");
                if(m.services.magnet_gifts>times.size()){
                    times.push_back((m.battle.heroes.tick-start)/250.);
                    const auto& b=recipients.at(times.size()-1)->body;
                    expect(b.armor=="铁桶","wrong bucket recipient");
                    near(b.armor_hp,250.,"bucket HP");
                }
            }
        };
        advance(46);
        const auto paused=source->patch.magnet_cooldown.get();
        advance(52);
        near(source->patch.magnet_cooldown.get(),paused,"idle countdown");
        expect(times.size()==4,"expected four gifts before pause, observed "+times.dump()+" remaining="+std::to_string(paused));
        for(size_t i=0;i<4;++i)near(times.at(i).get<double>(),10.*(i+1),"gift time",.18);
        expect(source->body.armor.empty(),"self gift");
        m.chain.damage.ordinary(CombatTarget::zombie(source),1.,1.);
        advance(58);
        expect(times.size()==5,"damage did not resume gifts");
        near(times.at(4).get<double>(),57.,"resume remaining cooldown",.25);
        return J{{"gift_seconds",times},{"paused_ticks",paused}};
    }));
    for(const std::string name:{"磁力菇","吸金磁"})for(const bool secret:{false,true}){
        rows.push_back(scenario("83r4.magnet."+name+(secret?".global":".ordinary"),[&](){
            const std::string key="plant:"+name;
            J d=decks({key,"plant:坚果"},{"zombie:脑光墓碑","zombie:铁桶僵尸"});
            if(secret)d["plant"].push_back("secret:磁力");
            Fixture f(d);auto& h=f.match->world;
            auto p=f.plant(name);p->sleep.erase();p->magnet.set(0.);
            auto& cds=h.players.at(seat_index(Seat::plant))->cooldowns;
            const double before=h.time;
            cds={{key,before+16.},{"plant:坚果",before+20.}};
            f.run(4);
            near(cds.at(0).second,before+16.,"empty scan cannot refund");
            auto z=f.zombie("铁桶僵尸",1512.+12.*f.tile());
            f.run(8);
            if(!secret){
                expect(z->body.armor=="铁桶","ordinary plant out of range");
                near(p->magnet.get(),0.,"miss must not spend skill");
                z->body.motion.get().x=1512.+3.*f.tile();
                f.run(8);
            }
            expect(z->body.armor.empty(),"failed to remove bucket");
            const double expected=(name=="磁力菇"?9000.:6000.)*(secret?.5:1.);
            near(p->magnet.get(),expected,"balanced skill clock",40.);
            near(cds.at(0).second,before+(secret?8.:16.),"remaining card cooldown",.15);
            near(cds.at(1).second,before+20.,"unrelated card must not change");
            return J{{"skill",p->magnet.get()},{"card_ready",cds.at(0).second}};
        }));
    }
    for(const bool secret:{false,true}){
        rows.push_back(scenario(secret?"83r4.magnet.charmed_global":"83r4.magnet.charmed_ordinary",[&](){
            J d=decks({"plant:坚果"},{"zombie:脑光墓碑","zombie:吸金磁僵尸","zombie:铁桶僵尸"});
            if(secret)d["plant"].push_back("secret:磁力");
            Fixture f(d);auto& m=*f.match;
            auto u=f.zombie("吸金磁僵尸",1512.);
            u->source.charmed.set(350.);u->patch.magnet_cooldown.set(0.);
            auto z=f.zombie("铁桶僵尸",1512.+12.*f.tile());
            auto& cds=m.world.players.at(seat_index(Seat::zombie))->cooldowns;
            cds={{"zombie:吸金磁僵尸",40.}};
            f.run(8);
            if(!secret){
                expect(z->body.armor=="铁桶","ordinary charmed unit out of range");
                const Point origin{1512.,960.};
                z->body.motion.get()={origin.x+6.*f.tile(),origin.y-4.*f.tile(),0.,0.};
                expect(!m.services.absorb_target(u,origin,9.),"diagonal outside diamond");
                z->body.motion.get().y=origin.y-3.*f.tile();
                expect(bool(m.services.absorb_target(u,origin,9.)),"nine-tile boundary inclusive");
                z->body.motion.get()={1512.+3.*f.tile(),960.,0.,0.};
                u->patch.magnet_cooldown.set(0.);
                f.run(8);
            }
            expect(z->body.armor.empty(),"charmed magnet failed to remove bucket");
            near(u->patch.magnet_cooldown.get(),secret?250.:500.,"charmed skill clock",40.);
            near(cds.at(0).second,40.,"enemy cooldown unchanged");
            return J{{"skill",u->patch.magnet_cooldown.get()}};
        }));
    }
    rows.push_back(scenario("83r4.magnet.duo_seat_and_imp",[](){
        J d=decks({"plant:坚果","secret:磁力"},{"zombie:脑光墓碑","zombie:巨人僵尸"});
        d["plant2"]={"plant:吸金磁"};d["zombie2"]=d["zombie"];
        Fixture f(d,{{"mode","duo"}});auto& h=f.match->world;
        auto p=f.plant("吸金磁");p->source.seat=Seat::plant2;p->magnet.set(0.);
        auto z=f.zombie("巨人僵尸",1512.+12.*f.tile());
        z->native.throw_imp.erase();z->poison.imp_armor.set("铁桶");z->poison.imp_armor_hp.set(200.);
        auto& a=h.players.at(seat_index(Seat::plant))->cooldowns;
        auto& b=h.players.at(seat_index(Seat::plant2))->cooldowns;
        const double before=h.time;
        a=b={{"plant:吸金磁",before+16.}};
        f.run(8);
        near(z->poison.imp_armor_hp.get(),0.,"carried imp bucket");
        near(a.at(0).second,before+16.,"teammate cooldown unchanged");
        near(b.at(0).second,before+8.,"planter cooldown",.15);
        return J{{"owner_ready",b.at(0).second}};
    }));
    return rows;
}
