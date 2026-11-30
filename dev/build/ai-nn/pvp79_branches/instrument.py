"""Instrument the existing native match runner at its public command boundary."""
def generate(text):
    edits=[
    ('#include "plan_codec.h"','#include "plan_codec.h"\n#include "event_control.h"'),
    ('auto session=Session::create(load_corpus_entry(entry),entry.map);','''auto cold=load_corpus_entry(entry);
    const auto rules=cold.cold.at("battle").at("rules");
    if(!rules.at("ranked").get<bool>() || rules.at("extra_slot").get<bool>() || rules.at("build")!="1.6.0.79-typed.20261130-r4"
       || rules.at("plant_slots")!=7 || rules.at("zombie_slots")!=7 || entry.plant_deck.size()!=7 || entry.zombie_deck.size()!=7
       || entry.map!="家院" || entry.night || cold.cold.at("battle").at("mode")!="duel")throw std::runtime_error("wrong native opening");
    auto session=Session::create(std::move(cold),entry.map);
    const auto config=branch_study::load_config();
    J student=nullptr;
    if(config.contains("model")){std::ifstream f(config.at("model").get<std::string>());student=J::parse(f);}
    std::array<branch_study::Monitor,2> monitors{branch_study::Monitor(Seat::plant),branch_study::Monitor(Seat::zombie)};
    ainn::Sha256 plan_transcript;J deployments=J::array(),regular=nullptr;'''),
    ('header["seq_base"]=o.seq_base;', 'header["seq_base"]=o.seq_base;header["rules"]=rules;header["build"]=AI_NN_SIM_FINGERPRINT;'),
    ('const auto event=session->log_entry(log_read);','''const auto event=session->log_entry(log_read);
            if(event.value("event",std::string())=="deploy")deployments.push_back({{"tick",session->tick()},{"side",event.at("side")},{"card",event.at("card")}});'''),
    ('if(o.ai&&external.is_null()&&(o.records||o.telemetry))','if(o.ai&&external.is_null())'),
    ('if(o.telemetry)activity.push_back(J{{"kind","plan"}', '''plan_transcript.update(J::array({session->tick(),ainn::seat_text(owner),ainn::memory_json(before),ainn::plan_json(plan)}).dump());
        if(o.telemetry)activity.push_back(J{{"kind","plan"}'''),
    ('(void)session->ai_control(s.seat,"r22",[&](const std::string& kind,const ai::Args& data){','''auto& monitor=monitors[s.seat==Seat::plant?0:1];
                auto send_option=[&](J cmd){cmd["seq"]=++s.seq;auto err=session->command(s.name,cmd);++s.sends;if(!err.empty())++s.send_errors;return err;};
                auto prefix=[&](){
                    J clocks=J::array();
                    for(const auto& a:seats)clocks.push_back({a.name,a.seq,a.next_ctl,a.plan_at,a.has_plan,a.sends,a.send_errors});
                    J pending=J::array();for(auto i=log_read;i<session->log_size();++i)pending.push_back(session->log_entry(i));
                    return branch_study::hash(J::array({session->tick(),digest.hex(),plan_transcript.hex(),clocks,pending,session->rng_state(),session->snapshot(false,true)}));
                };
                monitor.before(*session,config,student,send_option,prefix);
                (void)session->ai_control(s.seat,"r22",[&](const std::string& kind,const ai::Args& data){
                    if(monitor.block(kind))return std::string("study option controls this input");'''),
    ('session->step();\n        absorb(','''session->step();
        if(session->tick()==18000)regular={{"finished",session->finished()},{"result",session->result_json()},{"tick",session->tick()}};
        absorb('''),
    ('footer["ai"]=ai;', '''footer["ai"]=ai;footer["regular"]=regular.is_null()?J{{"finished",session->finished()},{"result",session->result_json()},{"tick",clock.room_tick}}:regular;
    footer["deployments"]=deployments;
    for(const auto& m:monitors)footer["study"][m.name]={{"events",m.events},{"activity",m.activity},{"interventions",m.interventions},{"vetoed_templates",m.vetoed_templates}};'''),
    ('const Options o=parse(argc,argv);','''if(argc==2 && std::string(argv[1])=="--contract"){
            const pvz::typed72::ColdCatalog c;std::cout<<J{{"fingerprint",AI_NN_SIM_FINGERPRINT},{"behaviors",ainn::neural_behaviors()},
                {"catalog_hash",c.data().catalog_hash},{"rules_hash",c.data().rules_hash}}.dump()<<std::endl;return 0;
        }
        const Options o=parse(argc,argv);''')]
    for old,new in edits:
        if text.count(old)!=1:raise ValueError(old)
        text=text.replace(old,new)
    return text

