// PvP83 r4. Exercise production pools with only one candidate at a time,
// so every alternative precursor is tested independently of the draw seed.
J pvp83r4_modes_checks(){
    J rows=J::array();
    rows.push_back(scenario("83r4.six_campaign_plant_families",[](){
        const auto& all=solo77::campaign_pools();
        int families=0,sources=0;
        for(const auto& card:all.plants){
            if(card.family.empty())continue;
            ++families;
            expect(card.dependency.empty(),"unexpected hard lock "+card.key);
            for(bool coop:{false,true}){
                const auto empty=pm_pve::f_reward_pool(Args{V::list(),V(coop)});
                expect(!py::in(V(card.key),empty),"empty adventure roster qualified "+card.key);
                solo77::Pools pools;pools.plants={card};pools.random_plants=all.random_plants;
                solo77::Campaign lottery;lottery.start("lottery",19,pools,coop);
                expect(lottery.shop.front().key==card.key,"lottery shop missed "+card.key);
                lottery.finish(pools,"draw",true,0,0);
                expect(lottery.rewards==solo77::Keys{card.key},"lottery reward missed "+card.key);
                lottery.deck.clear();
                lottery.reward(pools,card.key);
                expect(lottery.toggle(pools,card.key).empty()&&lottery.toggle(pools,card.key).empty(),"lottery lock "+card.key);
                solo77::Campaign zombie;zombie.start("izombie",11,pools,coop);
                zombie.defenders.clear();
                auto absent=zombie;absent.finish(pools,"empty",true,0,0);
                expect(absent.plant_secrets.empty(),"irrelevant defender secret "+card.key);
                for(const auto& source:card.family){
                    ++sources;
                    expect(std::find(all.defenders.begin(),all.defenders.end(),source)!=all.defenders.end(),"missing defender "+source);
                    const auto offer=pm_pve::f_reward_pool(Args{V::list({V(source)}),V(coop)});
                    expect(py::in(V(card.key),offer),"adventure missed "+card.key+" via "+source);
                    auto single=zombie;single.defenders={source};single.finish(pools,"one",true,0,0);
                    expect(single.plant_secrets==solo77::Keys{card.key},"izombie missed "+card.key+" via "+source);
                }
            }
        }
        expect(families==6&&sources==42,"plant family coverage");
        return J{{"modes",6},{"families",families},{"alternatives_per_side",sources/2}};
    }));
    rows.push_back(scenario("83r4.zombie_family_rosters_and_shops",[](){
        const auto& all=solo77::campaign_pools();
        int families=0,alternatives=0;
        for(const auto& [id,row]:py::items_vec(pm_catalog::CARDS)){
            const auto key=py_str(id);
            if(!key.starts_with("zsecret:")||py::m_get(row,V("dependency")).truthy())continue;
            const V targets=py::m_get(row,V("targets"),V::list());
            if(targets.len()<2)continue;
            ++families;
            expect(pvp76r2::precursor_in_pool(key,24),"wave roster missed "+key);
            expect(!pvp76r2::precursor_in_roster(key,{}),"empty zombie roster qualified "+key);
            auto found=std::find_if(all.zombies.begin(),all.zombies.end(),[&](const auto& card){return card.key==key;});
            if(key=="zsecret:三五成群"){expect(found==all.zombies.end(),"retired izombie secret");continue;}
            expect(found!=all.zombies.end(),"missing izombie secret "+key);
            solo77::Pools pools;pools.zombies={*found};
            for(size_t i=0;i<targets.len();++i){
                auto source=py_str(targets.idx(i));++alternatives;
                expect(pvp76r2::precursor_in_roster(key,{source}),"zombie family missed "+source);
                for(bool coop:{false,true}){
                    solo77::Campaign z;z.start("izombie",23,pools,coop);z.owned={source};z.stock(pools);
                    expect(z.shop.front().key==key,"izombie shop missed "+key+" via "+source);
                }
            }
        }
        expect(families>=7,"missing zombie families");
        return J{{"families",families},{"alternatives",alternatives}};
    }));
    return rows;
}
