// Persist the shipping ColdExport verbatim for deterministic offline continuations.
#include "sim/typed72_app/cold_export.h"
#include "sim/pvp/battle_api.h"
#include "core/gil.h"
#include "core/fsutil.h"
#include "data/datastore.h"
#include "pg/pg.h"
#include "common.h"
#include <fstream>
#include <iostream>

using namespace pvz;
using J=nlohmann::json;
int main(int argc,char** argv) {
    const bool draw_only=argc==5 && std::string(argv[3])=="--draw-only";
    if(argc!=4 && !draw_only)return 1;
    SDL_SetMainReady(); SDL_setenv("SDL_VIDEODRIVER","dummy",0); SDL_setenv("SDL_AUDIODRIVER","dummy",0);
    gil::init(); data::set_data_dir("extract/data"); pg::install_pygame();
    callm(pg::pygame_module(),Sym("init"),Args{});
    try {
        std::ifstream input(u8p(argv[1]),std::ios::binary);
        auto scenario=J::parse(input);
        auto battle=battle_from_scenario(scenario);
        auto cold=typed72app::export_cold(battle.battle,scenario.at("seed").get<double>());
        std::ofstream atlas;
        if(!draw_only)atlas.open(u8p(argv[3]),std::ios::binary);
        ainn::Sha256 digest;
        auto bytes=[&](const void* data,size_t size){
            digest.update(data,size);
            if(!draw_only)atlas.write(static_cast<const char*>(data),static_cast<std::streamsize>(size));
        };
        auto integer=[&](uint32_t n){bytes(&n,sizeof(n));};
        integer(static_cast<uint32_t>(cold.atlas.size()));
        for(const auto& [name,pixels]:cold.atlas){
            integer(static_cast<uint32_t>(name.size())); bytes(name.data(),name.size());
            integer(pixels.width); integer(pixels.height);bytes(pixels.rgba.data(),pixels.rgba.size()*4);
        }
        if(!draw_only && !atlas)throw std::runtime_error("unable to write release atlas");
        auto write_json=[](const auto& path,const J& item){
            std::ofstream file(u8p(path),std::ios::binary);
            file<<item.dump(-1,' ',false,J::error_handler_t::replace);
            if(!file)throw std::runtime_error("unable to write cold payload");
        };
        write_json(argv[2],cold.cold);
        write_json(draw_only?std::string(argv[4]):std::string(argv[3])+".draw.json",cold.draw_atlas);
        std::cout<<J{{"atlas_sha256",digest.hex()},{"sprites",cold.atlas.size()}}.dump()<<std::endl;
        return 0;
    } catch(const std::exception& e){ std::cerr<<e.what()<<std::endl;return 2; }
}
