#include "pvp742_guest_memory_fixture.h"
#include "ui/gen/pm_snapshot_delivery.h"
#include "ui/gen/pm_presentation.h"
#include <cmath>
#include <random>
using namespace pvz;
using namespace pvz::guest_memory_audit;
namespace {
V val(const J& j){return py::json_loads(V(j.dump()));}
J run(std::string scenario,int hz) {
    double t=0.;V pres=pm_presentation::new_GuestPresentation(Args{V::func([&t](const Args&){return V(t);})});
    V latest=V::none();
    Receiver r;r.open();
    int seq=0,n=0,stopped=0,processed=0,sent=0,skips=0;double last=0.,total_lag=0.,err=0.,max_lag=0.;
    std::mt19937 rng(645);
    std::vector<int> due;
    for(int i=0;i<300;++i){
        int delay=0;
        if(scenario=="alternating"&&i%2==0)delay=2;
        if(scenario=="paired"&&i%2==0)delay=3;
        if(scenario=="jitter")delay=int(rng()%4);
        if(scenario=="heavy")delay=int(rng()%8);
        if(scenario=="triple")delay=3*(2-i%3);
        due.push_back(i*3+delay);
    }
    for(int step=0;step<900;++step){
        t=step/60.;
        while(sent<300&&due[sent]<=step){
            int i=sent++;
            if((scenario=="outage"&&i%20>=14)||(scenario=="skip20"&&rng()%5==0&&i>0)){++skips;continue;}
            const double at=std::floor(i*hz/20.)/hz,x=at*80.;
            J data={{"phase","battle"},{"mode","duel"},{"match_id",1},{"revision",i},{"terrain_hash","map"},
                {"battle",{{"time",at},{"terrain_revision",0},{"players",{{"plant",{{"x",x},{"y",0},{"hp",100},{"seq",i}}}}},
                {"units",J::array({{{"id","u"},{"x",x},{"y",0},{"hp",100}}})},{"native_frame",{{"positions",{{"u",{x,0}},{"hero:plant",{x,0}}}}}}}}};
            if(i==0)data["map"]={{"width",4096},{"tile_size",48}};
            V payload=pm_snapshot_delivery::f_annotate_snapshot(Args{pm_app::f_pack_snapshot(Args{val(data)}),val(J::array({"map","battle",1})),V(i==0)});
            r.produce(py::bytes_data(pm_network::f_encode_frame(Args{py_dict({{SV("type"),SV("data")},{SV("seq"),V(++seq)},{SV("payload"),payload}})})));
        }
        V ev=pm_snapshot_delivery::f_coalesce_snapshot_events(Args{callm(r.transport,SY("poll"),Args{})});
        for(auto& event:ev.items()) {
            V fresh=pm_app::f_unpack_snapshot(Args{event.get(SV("payload"))});
            if(!processed)require(fresh.contains(SV("map")),"map barrier lost");
            else if(!fresh.contains(SV("map")))fresh.at(SV("map"))=latest.get(SV("map"));
            ++processed;latest=fresh;callm(pres,SY("accept"),Args{latest});
        }
        if(latest.is_none())continue;
        const auto current=latest.get(SV("battle"));
        const auto shown=callm(pres,SY("sample"),Args{latest}).get(SV("battle"));
        const auto player=shown.get(SV("players")).get(SV("plant"));
        const double x=player.get(SV("x")).num(),dt=(x-last)*60./80.;
        const double lag=(current.get(SV("time")).num()-x/80.)*1000.;
        require(player.get(SV("seq"))==latest.get(SV("revision")),"ACK lag");
        require(lag>=-1.e-7&&dt>=-1.e-7,"extrapolation or reverse movement");
        require(std::abs(shown.get(SV("units")).idx(0).get(SV("x")).num()-x)<1.e-7,"hero/unit separation");
        if(step>12){ ++n;if(dt<1.e-7)++stopped;total_lag+=lag;err+=(dt-1.)*(dt-1.);max_lag=std::max(max_lag,lag);}
        last=x;
    }
    require(r.client->a__in_seq.num()==seq,"sequence lost");r.close();
    return {{"scenario",scenario},{"hz",hz},{"count",n},{"stationary",stopped},{"velocity_rmse",std::sqrt(err/n)},{"mean_presentation_delay_ms",total_lag/n},{"max_presentation_delay_ms",max_lag},{"received",seq},{"decoded",processed},{"skipped",skips}};
}
}
int main(int argc,char** argv){
    SDL_SetMainReady();gil::init();data::set_data_dir("extract/data");pg::install_pygame();init_pvp_modules();pm_network::init();
    J rows=J::array();
    try{
        for(int hz:{60,30})for(std::string k:{"steady","alternating","jitter","heavy","paired","triple","skip20","outage"}){
            auto row=run(k,hz);std::cout<<row.dump()<<std::endl;rows.push_back(row);
        }
        std::ofstream(u8p(argv[1]))<<rows.dump(2);return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<std::endl;return 1;}
}
