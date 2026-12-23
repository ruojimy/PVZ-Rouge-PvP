// PvP83 r3 AI hot-swap decoupled host & trained draft head verification (2026-12-21).
// Included by pvp76r3_audit.cpp.

J pvp83r3_checks(){
    J rows=J::array();

    // 1) Installed trained PvP83 r3 draft model + SHA-256 implementation + LoadStatus.
    rows.push_back(scenario("83r3.trained_model_and_sha256",[](){
        expect(seat_policy::sha256_hex("abc")=="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad","sha256 NIST vector");
        const auto& p=seat_policy::installed();
        expect(!p.is_null()&&seat_policy::compatible(p),"installed policy invalid");
        const auto st=seat_policy::active_status();
        expect(st.loaded&&st.sha256.size()==64,"active_status missing digest");
        expect(p.at("revision")=="draft-value-pvp83r4-p_base_kept-z_B3-20261223","unexpected revision: "+p.at("revision").get<std::string>());
        const auto build=py_str(rd(pm_catalog::RULES,V("build")));
        expect(build=="1.6.0.83-typed.20261223-r4","unexpected build: "+build);
        expect(p.at("draft").at("build")==build,"policy draft build mismatch");
        const auto& model=ranked_fast_heads::configured();
        expect(model.has_value()&&model->keys.size()==244&&model->plant.hidden==96&&model->plant.shortlist_mode=="prior24_cov"&&model->zombie.shortlist_mode=="all_legal","configured draft bundle mismatch");
        return J{{"revision",st.revision},{"build",build},{"sha256",st.sha256},{"keys",model->keys.size()}};
    }));

    // 2) Dynamic draft-2 host: non-96 hidden width, multi-layer MLPs, no build field,
    //    shortlist_mode ("all_legal" without prior/coverage vs "prior_k_cov"), deterministic temperature.
    rows.push_back(scenario("83r3.dynamic_draft_v2_modes",[](){
        const size_t N=30, D=16, CTX_H=12, CTX_O=10, SCR_H=8;
        J keys=J::array(), sides=J::array();
        for(size_t i=0;i<N;++i){
            char buf[32];std::snprintf(buf,sizeof(buf),"plant:k%02zu",i);
            keys.push_back(std::string(buf));
            sides.push_back("plant");
        }
        auto make_head=[&](const std::string& mode,bool with_prior_cov,double temp,int topk){
            J cards=J::array();
            for(size_t i=0;i<=N;++i){
                std::vector<double> emb(D,0.);
                if(i==28)emb[0]=4.0;          // index 28 > 24: only reachable under all_legal!
                else if(i==1)emb[0]=1.0;     // top-prior card for prior_k_cov
                cards.push_back(emb);
            }
            auto zeros=[](size_t r,size_t c){return std::vector<std::vector<double>>(r,std::vector<double>(c,0.));};
            J ctx_layers=J::array({
                J{{"weights",zeros(CTX_H,4*D+11)},{"bias",std::vector<double>(CTX_H,0.)},{"activation","relu"}},
                J{{"weights",zeros(CTX_O,CTX_H)},{"bias",std::vector<double>(CTX_O,0.)},{"activation","gelu"}},
            });
            auto sw=zeros(SCR_H,CTX_O+D);
            sw[0][CTX_O]=1.0; // copy card emb[0] into score hidden[0]
            J score_layers=J::array({
                J{{"weights",sw},{"bias",std::vector<double>(SCR_H,0.)},{"activation","tanh"}},
            });
            auto ow=zeros(1,SCR_H);ow[0][0]=1.0;
            J out_layer=J{{"weights",ow},{"bias",std::vector<double>{0.}},{"activation","linear"}};
            J h={{"cards",cards},{"context",J{{"layers",ctx_layers}}},{"score",J{{"layers",score_layers}}},{"output",out_layer}};
            if(!mode.empty())h["shortlist_mode"]=mode;
            if(temp>0.)h["temperature"]=temp;
            if(topk>0)h["top_k"]=topk;
            if(with_prior_cov){
                std::vector<double> pr(N,0.);pr[1]=10.;pr[2]=9.;pr[28]=-5.;
                std::vector<bool> cov(N,false);cov[2]=true;
                h["prior"]=pr;h["coverage"]=cov;
            }
            return h;
        };
        // Case A: draft-2 all_legal WITHOUT build, WITHOUT prior/coverage -> picks index 28 (>24).
        J d_all={
            {"format","pvz-ranked-fast-draft-2"},{"schema_version",2},
            {"shortlist_mode","all_legal"},{"keys",keys},{"sides",sides},
            {"plant",make_head("",false,0.,0)},{"zombie",make_head("",false,0.,0)}
        };
        expect(seat_policy::compatible_draft(d_all),"draft-2 all_legal should be compatible");
        ranked_fast_heads::Bundle b_all(d_all);
        expect(b_all.plant.hidden==D&&b_all.plant.shortlist_mode=="all_legal","dynamic hidden/mode");
        std::vector<size_t> offers;for(size_t i=0;i<N;++i)offers.push_back(i);
        V empty=V::list();
        const auto pick_all=ranked_fast_heads::rank(b_all,"plant","opening_pick",false,empty,empty,empty,offers,false);
        expect(pick_all&&py_str(*pick_all)=="plant:k28","all_legal must reach card 28 beyond 24");

        // Case B: prior_k_cov with k=2 & coverage[28]=false -> truncates card 28, picks card 1.
        J d_pk=d_all;
        d_pk["shortlist_mode"]="prior_k_cov";d_pk["shortlist_k"]=2;
        d_pk["plant"]=make_head("",true,0.,0);d_pk["zombie"]=make_head("",true,0.,0);
        expect(seat_policy::compatible_draft(d_pk),"draft-2 prior_k_cov compatible");
        ranked_fast_heads::Bundle b_pk(d_pk);
        const auto pick_pk=ranked_fast_heads::rank(b_pk,"plant","opening_pick",false,empty,empty,empty,offers,false);
        expect(pick_pk&&py_str(*pick_pk)=="plant:k01","prior_k_cov k=2 should pick k01");

        // Case C: deterministic temperature + top_k sampling.
        J d_tmp=d_all;d_tmp["temperature"]=0.5;d_tmp["top_k"]=3;
        d_tmp["plant"]=make_head("all_legal",false,0.5,3);d_tmp["zombie"]=make_head("all_legal",false,0.5,3);
        ranked_fast_heads::Bundle b_tmp(d_tmp);
        const auto s1=ranked_fast_heads::rank(b_tmp,"plant","opening_pick",false,empty,empty,empty,offers,false);
        const auto s2=ranked_fast_heads::rank(b_tmp,"plant","opening_pick",false,empty,empty,empty,offers,false);
        expect(s1&&s2&&py_str(*s1)==py_str(*s2),"temperature sampling must be deterministic");

        // Case D: relaxed build check (sibling build string accepted cleanly).
        J d_sib=d_all;d_sib["build"]="1.6.0.83-typed.20261221-r2";
        expect(seat_policy::compatible_draft(d_sib),"sibling build string must be accepted");

        return J{{"hidden",D},{"pick_all",py_str(*pick_all)},{"pick_pk",py_str(*pick_pk)},{"temp_sample",py_str(*s1)}};
    }));

    // 3) Dynamic multi-layer battle heads (plant/flags) + optional missing heads + enabled_heads fallback.
    rows.push_back(scenario("83r3.dynamic_battle_v2_and_enabled_heads",[](){
        auto zeros=[](size_t r,size_t c){return std::vector<std::vector<double>>(r,std::vector<double>(c,0.));};
        auto make_mlp_head=[&](size_t in_dim,size_t h1,size_t h2,size_t out_dim,double out_bias_val){
            auto w1=zeros(h1,in_dim);w1[0][0]=1.;
            auto w2=zeros(h2,h1);w2[0][0]=1.;
            auto w3=zeros(out_dim,h2);w3[out_dim-1][0]=1.;
            std::vector<double> b3(out_dim,0.);b3[out_dim-1]=out_bias_val;
            return J{
                {"mean",std::vector<double>(in_dim,0.)},
                {"scale",std::vector<double>(in_dim,1.)},
                {"margin",0.5},
                {"layers",J::array({
                    J{{"weights",w1},{"bias",std::vector<double>(h1,0.)},{"activation","relu"}},
                    J{{"weights",w2},{"bias",std::vector<double>(h2,0.)},{"activation","tanh"}},
                    J{{"weights",w3},{"bias",b3},{"activation","linear"}},
                })}
            };
        };
        auto make_flag_mlp=[&](size_t in_dim,double off){
            return J{
                {"mean",std::vector<double>(in_dim,0.)},
                {"scale",std::vector<double>(in_dim,1.)},
                {"offset",off},
                {"layers",J::array({
                    J{{"weights",zeros(6,in_dim)},{"bias",std::vector<double>(6,0.)},{"activation","gelu"}},
                    J{{"weights",zeros(1,6)},{"bias",std::vector<double>{0.25}},{"activation","linear"}},
                })}
            };
        };
        J v2={
            {"format","pvz-seat-policy-v2"},{"schema_version",2},{"revision","test-v2-partial"},
            {"enabled_heads",J{{"draft",false},{"plant",true},{"spawn",false},{"flags",true},{"plan",false}}},
            {"plant",make_mlp_head(535,16,8,3,2.0)},
            {"flags",J{
                {"split",make_flag_mlp(9,0.5)},{"red",make_flag_mlp(15,0.)},
                {"blue",make_flag_mlp(18,0.)},{"unit",make_flag_mlp(9,0.)}
            }}
        };
        expect(seat_policy::compatible(v2),"partial v2 policy without spawn/draft must be compatible");
        expect(!seat_policy::head_enabled(v2,"draft")&&seat_policy::head_enabled(v2,"plant")&&!seat_policy::head_enabled(v2,"spawn"),"enabled_heads flags");
        // Run 3-layer Monitor::policy on plant head -> picks action 3 (logit = 2.0 > margin 0.5).
        typed72app::seat_ai::Monitor mon(Seat::plant);
        std::array<typed72app::seat_ai::Candidate,4> cand{};
        cand[0].valid=cand[1].valid=cand[2].valid=cand[3].valid=true;
        std::vector<double> x(535,0.);x[0]=1.0;
        const int pick=mon.policy(v2.at("plant"),x,cand);
        expect(pick==3,"3-layer plant MLP expected pick 3, got "+std::to_string(pick));
        // Run multi-layer flags.split scorer -> 0.25 + 0.5 = 0.75.
        const double fscore=typed72app::seat_ai::score(v2.at("flags").at("split"),std::vector<double>(9,0.));
        near(fscore,0.75,"multi-layer flags score");
        // Plan disabled -> neutral r22 fallback.
        const auto plan=typed72app::ranked_plan::from_policy(v2);
        expect(plan.source=="disabled"&&plan.plant.empty()&&plan.zombie.empty(),"plan disabled must fall back to r22");
        // Corrupt shape rejected.
        J bad=v2;bad["plant"]["layers"][1]["weights"][0].push_back(0.);
        expect(!seat_policy::compatible(bad),"corrupt v2 layer shape accepted");
        return J{{"pick",pick},{"flag_score",fscore},{"plan_source",plan.source}};
    }));

    // 4) Independent AI pack hot-load, SHA-256 verification, and safe fallback to built-in.
    rows.push_back(scenario("83r3.hot_swap_sha256_and_fallback",[](){
        const auto dir=armor_output/"ai_hotswap_test";
        std::filesystem::remove_all(dir);
        std::filesystem::create_directories(dir);
        const auto ext=dir/"seat-policy-v2.json";
        const auto sha_file=dir/"seat-policy-v2.json.sha256";
        const auto builtin=native_workspace()/"extract"/"data"/"pvp"/"ai"/"seat-policy-v1.json";

        J v2={{"format","pvz-seat-policy-v2"},{"schema_version",2},{"revision","external-hotswap-v2"},
              {"enabled_heads",J{{"draft",false},{"plant",false},{"spawn",false},{"flags",false},{"plan",false}}}};
        const std::string raw=v2.dump();
        {std::ofstream o(ext,std::ios::binary);o<<raw;}
        const std::string digest=seat_policy::sha256_hex(raw);
        {std::ofstream o(sha_file,std::ios::binary);o<<digest<<"  seat-policy-v2.json\n";}

        // Case A: valid external pack + valid sidecar sha256 -> loads external!
        const std::vector<std::pair<std::filesystem::path,bool>> chain={{ext,true},{builtin,false}};
        auto [pA,stA]=seat_policy::load_from_paths(chain);
        expect(stA.loaded&&stA.is_external&&stA.revision=="external-hotswap-v2"&&stA.rejected.empty(),"valid external v2 failed to load");

        // Case B: tampered sidecar sha256 -> rejects external and safely falls back to built-in!
        {std::ofstream o(sha_file,std::ios::binary);o<<std::string(64,'0')<<"  seat-policy-v2.json\n";}
        auto [pB,stB]=seat_policy::load_from_paths(chain);
        expect(stB.loaded&&!stB.is_external&&stB.rejected.size()==1&&stB.rejected[0].second.find("sha256")!=std::string::npos,
               "tampered sha256 must reject external and fall back to built-in");

        // Case C: incompatible external JSON (no sidecar) -> rejects external and safely falls back to built-in!
        std::filesystem::remove(sha_file);
        {std::ofstream o(ext,std::ios::binary);o<<"{\"format\":\"bad-format\",\"revision\":\"x\"}";}
        auto [pC,stC]=seat_policy::load_from_paths(chain);
        expect(stC.loaded&&!stC.is_external&&stC.rejected.size()==1,"incompatible external must fall back to built-in");

        return J{{"ext_sha256",digest},{"fallback_revision",stB.revision},{"rejected_B",stB.rejected[0].second}};
    }));

    return rows;
}
