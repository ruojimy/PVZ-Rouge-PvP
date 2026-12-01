#pragma once
#include "core/resource_paths.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <tuple>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <vector>

namespace pvz::seat_policy {
using Json=nlohmann::json;
inline bool numbers(const Json& row,size_t size,bool positive=false){
    if(!row.is_array() || row.size()!=size)return false;
    for(const auto& x:row)if(!x.is_number() || !std::isfinite(x.get<double>()) || (positive && x.get<double>()<=0))return false;
    return true;
}
inline bool matrix(const Json& m,size_t rows,size_t columns){
    if(!m.is_array() || m.size()!=rows)return false;
    for(const auto& row:m)if(!numbers(row,columns))return false;
    return true;
}
inline bool compatible(const Json& p){
    if(p.at("format")!="pvz-seat-policy-v1")return false;
    if(!p.at("revision").is_string())return false;
    const auto& d=p.at("draft");const auto count=d.at("keys").size();
    if(!d.at("build").is_string()||!d.at("keys").is_array()||!d.at("sides").is_array())return false;
    for(size_t i=0;i<count;++i){
        if(!d["keys"][i].is_string() || (i && d["keys"][i]==d["keys"][i-1]))return false;
        if(i>=d["sides"].size() || (d["sides"][i]!="plant" && d["sides"][i]!="zombie"))return false;
    }
    if(d.at("format")!="pvz-ranked-fast-draft-1" || !count || d.at("sides").size()!=count ||
       !std::is_sorted(d.at("keys").begin(),d.at("keys").end()))return false;
    for(const auto key:{"plant","zombie"}){
        const auto& h=d.at(key);
        if(!matrix(h.at("cards"),count+1,96)||!numbers(h.at("prior"),count)||h.at("coverage").size()!=count)return false;
        if(!h["coverage"].is_array())return false;
        for(const auto& flag:h["coverage"])if(!flag.is_boolean())return false;
        for(const auto& [layer,inputs,outputs]:{std::tuple{"context",395,96},{"score",192,96},{"output",96,1}})
            if(!matrix(h.at(layer).at("weights"),outputs,inputs)||!numbers(h.at(layer).at("bias"),outputs))return false;
    }
    for(const auto key:{"plant","spawn"}){
        const auto& n=p.at(key);size_t inputs=std::string(key)=="plant"?535:539,hidden=n.at("b1").size();
        if(!hidden||!numbers(n.at("mean"),inputs)||!numbers(n.at("scale"),inputs,true)||!matrix(n.at("w1"),inputs,hidden)
           ||!numbers(n.at("b1"),hidden)||!matrix(n.at("w2"),hidden,3)||!numbers(n.at("b2"),3)||!n.at("margin").is_number())return false;
    }
    for(const auto& [key,inputs]:{std::pair{"split",9},{"red",15},{"blue",18},{"unit",9}}){
        const auto& n=p.at("flags").at(key);size_t hidden=n.at("bias").size();
        if(!hidden||!numbers(n.at("mean"),inputs)||!numbers(n.at("scale"),inputs,true)||!matrix(n.at("w"),inputs,hidden)
           ||!numbers(n.at("out"),hidden)||!numbers(n.at("bias"),hidden)||!n.at("offset").is_number())return false;
    }
    return true;
}
inline const Json& installed(){
    static const Json bundle=[]{
        std::vector<std::filesystem::path> paths;
        if(auto p=std::getenv("PVZ_AI_POLICY");p&&*p)paths.push_back(std::filesystem::u8path(p));
        if(auto p=std::getenv("PVP_USERDATA");p&&*p)paths.push_back(std::filesystem::u8path(p)/"ai"/"seat-policy-v1.json");
        paths.push_back(native_workspace()/"extract"/"data"/"pvp"/"ai"/"seat-policy-v1.json");
        for(const auto& path:paths){
            std::ifstream f(path,std::ios::binary);if(!f)continue;
            try{Json p=Json::parse(f);if(compatible(p))return p;}catch(const Json::exception&){}
        }
        return Json{};
    }();
    return bundle;
}
}
