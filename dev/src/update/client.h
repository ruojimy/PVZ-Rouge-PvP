#pragma once
#include "update/core.h"

namespace pvz::update84 {
// Only these paths are read by the loaders. Written once before module initialization.
struct Content {
    Path policy,ranked;
    J text=J::object();
    std::string version;
};
struct Offer {
    Bytes raw;
    Index idx;
    std::vector<bool> delta;
    uint64_t download=0,cache_space=0,install_space=0;
};
using Progress=std::function<void(uint64_t,uint64_t)>;
Offer check(const Paths&,bool wifi,const Cancel&);
void stage_update(const Paths&,const Offer&,bool wifi,const Cancel&,const Progress&);
Content load_content(const Paths&,const Index&);
Content boot(const Paths&);
void confirm(const Paths&);
void validate_models(const Path& policy,const Path& ranked,const std::string& build);
std::string install_android(const Paths&,const Cancel&);
}
