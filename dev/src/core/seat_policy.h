#pragma once
#include "core/resource_paths.h"
#include "core/official_content.h"
#include "core/fsutil.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <tuple>
#include <vector>

namespace pvz::seat_policy {
using Json=nlohmann::json;

inline std::string sha256_hex(std::string_view input){
    static constexpr std::array<uint32_t,64> k={
        0x428a2f98u,0x71374491u,0xb5c0fbcfu,0xe9b5dba5u,0x3956c25bu,0x59f111f1u,0x923f82a4u,0xab1c5ed5u,
        0xd807aa98u,0x12835b01u,0x243185beu,0x550c7dc3u,0x72be5d74u,0x80deb1feu,0x9bdc06a7u,0xc19bf174u,
        0xe49b69c1u,0xefbe4786u,0x0fc19dc6u,0x240ca1ccu,0x2de92c6fu,0x4a7484aau,0x5cb0a9dcu,0x76f988dau,
        0x983e5152u,0xa831c66du,0xb00327c8u,0xbf597fc7u,0xc6e00bf3u,0xd5a79147u,0x06ca6351u,0x14292967u,
        0x27b70a85u,0x2e1b2138u,0x4d2c6dfcu,0x53380d13u,0x650a7354u,0x766a0abbu,0x81c2c92eu,0x92722c85u,
        0xa2bfe8a1u,0xa81a664bu,0xc24b8b70u,0xc76c51a3u,0xd192e819u,0xd6990624u,0xf40e3585u,0x106aa070u,
        0x19a4c116u,0x1e376c08u,0x2748774cu,0x34b0bcb5u,0x391c0cb3u,0x4ed8aa4au,0x5b9cca4fu,0x682e6ff3u,
        0x748f82eeu,0x78a5636fu,0x84c87814u,0x8cc70208u,0x90befffau,0xa4506cebu,0xbef9a3f7u,0xc67178f2u};
    auto rotr=[](uint32_t x,uint32_t n){return (x>>n)|(x<<(32u-n));};
    std::array<uint32_t,8> h={0x6a09e667u,0xbb67ae85u,0x3c6ef372u,0xa54ff53au,0x510e527fu,0x9b05688cu,0x1f83d9abu,0x5be0cd19u};
    const uint64_t bit_len=uint64_t(input.size())*8u;
    const size_t rem=(input.size()+9u)%64u;
    const size_t total=input.size()+9u+(rem?(64u-rem):0u);
    std::vector<uint8_t> buf(total,0u);
    if(!input.empty())std::copy(input.begin(),input.end(),buf.begin());
    buf[input.size()]=0x80u;
    for(int i=0;i<8;++i)buf[total-1u-size_t(i)]=uint8_t((bit_len>>(i*8))&0xffu);
    for(size_t off=0;off<total;off+=64u){
        uint32_t w[64];
        for(size_t i=0;i<16u;++i){
            const size_t j=off+i*4u;
            w[i]=(uint32_t(buf[j])<<24u)|(uint32_t(buf[j+1u])<<16u)|(uint32_t(buf[j+2u])<<8u)|uint32_t(buf[j+3u]);
        }
        for(size_t i=16u;i<64u;++i){
            const uint32_t s0=rotr(w[i-15u],7u)^rotr(w[i-15u],18u)^(w[i-15u]>>3u);
            const uint32_t s1=rotr(w[i-2u],17u)^rotr(w[i-2u],19u)^(w[i-2u]>>10u);
            w[i]=w[i-16u]+s0+w[i-7u]+s1;
        }
        uint32_t a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
        for(size_t i=0;i<64u;++i){
            const uint32_t S1=rotr(e,6u)^rotr(e,11u)^rotr(e,25u);
            const uint32_t ch=(e&f)^((~e)&g);
            const uint32_t t1=hh+S1+ch+k[i]+w[i];
            const uint32_t S0=rotr(a,2u)^rotr(a,13u)^rotr(a,22u);
            const uint32_t maj=(a&b)^(a&c)^(b&c);
            const uint32_t t2=S0+maj;
            hh=g;g=f;f=e;e=d+t1;d=c;c=b;b=a;a=t1+t2;
        }
        h[0]+=a;h[1]+=b;h[2]+=c;h[3]+=d;h[4]+=e;h[5]+=f;h[6]+=g;h[7]+=hh;
    }
    static constexpr char hex[]="0123456789abcdef";
    std::string out(64u,'0');
    for(size_t i=0;i<8u;++i)for(size_t j=0;j<8u;++j)out[i*8u+j]=hex[(h[i]>>((7u-j)*4u))&0xfu];
    return out;
}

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
inline bool valid_activation(const Json& layer){
    if(!layer.contains("activation"))return true;
    if(!layer.at("activation").is_string())return false;
    const auto a=layer.at("activation").get<std::string>();
    return a=="tanh"||a=="gelu"||a=="relu"||a=="silu"||a=="linear";
}
inline double activate(double x,std::string_view name){
    if(name=="linear")return x;
    if(name=="relu")return x>0.?x:0.;
    if(name=="gelu")return .5*x*(1.+std::erf(x*.7071067811865475));
    if(name=="silu")return x/(1.+std::exp(-std::clamp(x,-40.,40.)));
    return std::tanh(x);
}
inline bool validate_layers(const Json& layers,size_t expected_in,std::optional<size_t> expected_out,size_t& final_out){
    if(!layers.is_array() || layers.empty())return false;
    size_t cur_in=expected_in;
    for(const auto& layer:layers){
        if(!layer.is_object()||!layer.contains("weights")||!layer.contains("bias")||!valid_activation(layer))return false;
        const auto& w=layer.at("weights");
        const auto& b=layer.at("bias");
        if(!w.is_array()||w.empty()||!b.is_array()||w.size()!=b.size())return false;
        const size_t out=w.size();
        if(!matrix(w,out,cur_in)||!numbers(b,out))return false;
        cur_in=out;
    }
    final_out=cur_in;
    return !expected_out || final_out==*expected_out;
}
inline bool validate_dense_or_layers(const Json& node,size_t expected_in,std::optional<size_t> expected_out,size_t& final_out){
    if(node.is_array())return validate_layers(node,expected_in,expected_out,final_out);
    if(!node.is_object())return false;
    if(node.contains("layers"))return validate_layers(node.at("layers"),expected_in,expected_out,final_out);
    if(!node.contains("weights")||!node.contains("bias")||!valid_activation(node))return false;
    const auto& w=node.at("weights");const auto& b=node.at("bias");
    if(!w.is_array()||w.empty()||!b.is_array()||w.size()!=b.size())return false;
    const size_t out=w.size();
    if(!matrix(w,out,expected_in)||!numbers(b,out))return false;
    final_out=out;
    return !expected_out || final_out==*expected_out;
}
inline bool valid_shortlist_mode(const std::string& mode){
    return mode=="prior24_cov"||mode=="all_legal"||mode=="prior_k_cov";
}
inline bool compatible_draft(const Json& d){
    if(!d.is_object()||!d.contains("format")||!d.at("format").is_string())return false;
    const auto fmt=d.at("format").get<std::string>();
    const bool v1=fmt=="pvz-ranked-fast-draft-1", v2=fmt=="pvz-ranked-fast-draft-2";
    if(!v1&&!v2)return false;
    if(d.contains("schema_version")){
        if(!d.at("schema_version").is_number_integer())return false;
        const int sv=d.at("schema_version").get<int>();
        if(sv!=1&&sv!=2)return false;
    }
    if(v1){
        if(!d.contains("build")||!d.at("build").is_string())return false;
    }else if(d.contains("build")&&!d.at("build").is_string()){
        return false;
    }
    if(!d.contains("keys")||!d.contains("sides")||!d.at("keys").is_array()||!d.at("sides").is_array())return false;
    const auto& keys=d.at("keys");const auto& sides=d.at("sides");
    const size_t count=keys.size();
    if(!count||sides.size()!=count)return false;
    for(size_t i=0;i<count;++i){
        if(!keys[i].is_string()||(i&&keys[i].get<std::string>()<=keys[i-1].get<std::string>()))return false;
        if(!sides[i].is_string()||(sides[i]!="plant"&&sides[i]!="zombie"))return false;
    }
    std::string bundle_mode=v2?"all_legal":"prior24_cov";
    if(d.contains("shortlist_mode")){
        if(!d.at("shortlist_mode").is_string())return false;
        bundle_mode=d.at("shortlist_mode").get<std::string>();
        if(!valid_shortlist_mode(bundle_mode))return false;
    }
    if(d.contains("shortlist_k")&&(!d.at("shortlist_k").is_number_integer()||d.at("shortlist_k").get<int64_t>()<=0))return false;
    if(d.contains("temperature")&&(!d.at("temperature").is_number()||!std::isfinite(d.at("temperature").get<double>())||d.at("temperature").get<double>()<0.))return false;
    if(d.contains("top_k")&&(!d.at("top_k").is_number_integer()||d.at("top_k").get<int64_t>()<0))return false;
    for(const auto key:{"plant","zombie"}){
        if(!d.contains(key)||!d.at(key).is_object())return false;
        const auto& h=d.at(key);
        if(!h.contains("cards")||!h.at("cards").is_array()||h.at("cards").size()!=count+1)return false;
        const auto& first_card=h.at("cards").at(0);
        if(!first_card.is_array()||first_card.empty())return false;
        const size_t hidden=first_card.size();
        if(!matrix(h.at("cards"),count+1,hidden))return false;
        std::string head_mode=bundle_mode;
        if(h.contains("shortlist_mode")){
            if(!h.at("shortlist_mode").is_string())return false;
            head_mode=h.at("shortlist_mode").get<std::string>();
            if(!valid_shortlist_mode(head_mode))return false;
        }
        if(h.contains("shortlist_k")&&(!h.at("shortlist_k").is_number_integer()||h.at("shortlist_k").get<int64_t>()<=0))return false;
        if(h.contains("temperature")&&(!h.at("temperature").is_number()||!std::isfinite(h.at("temperature").get<double>())||h.at("temperature").get<double>()<0.))return false;
        if(h.contains("top_k")&&(!h.at("top_k").is_number_integer()||h.at("top_k").get<int64_t>()<0))return false;
        const bool need_shortlist=v1||head_mode!="all_legal";
        if(need_shortlist||h.contains("prior")){
            if(!h.contains("prior")||!numbers(h.at("prior"),count))return false;
        }
        if(need_shortlist||h.contains("coverage")){
            if(!h.contains("coverage")||!h.at("coverage").is_array()||h.at("coverage").size()!=count)return false;
            for(const auto& flag:h.at("coverage"))if(!flag.is_boolean())return false;
        }
        if(!h.contains("context")||!h.contains("score")||!h.contains("output"))return false;
        size_t ctx_out=0,score_out=0,out_dim=0;
        if(!validate_dense_or_layers(h.at("context"),4*hidden+11,std::nullopt,ctx_out))return false;
        if(!validate_dense_or_layers(h.at("score"),ctx_out+hidden,std::nullopt,score_out))return false;
        if(!validate_dense_or_layers(h.at("output"),score_out,1u,out_dim))return false;
    }
    return true;
}
inline bool compatible_event_net(const Json& n,size_t inputs,size_t outputs){
    if(!n.is_object()||!n.contains("mean")||!n.contains("scale")||!n.contains("margin"))return false;
    if(!numbers(n.at("mean"),inputs)||!numbers(n.at("scale"),inputs,true))return false;
    if(!n.at("margin").is_number()||!std::isfinite(n.at("margin").get<double>()))return false;
    if(n.contains("layers")){
        size_t out=0;
        return validate_layers(n.at("layers"),inputs,outputs,out);
    }
    if(!n.contains("w1")||!n.contains("b1")||!n.contains("w2")||!n.contains("b2")||!n.at("b1").is_array())return false;
    const size_t hidden=n.at("b1").size();
    return hidden>0&&matrix(n.at("w1"),inputs,hidden)&&numbers(n.at("b1"),hidden)&&matrix(n.at("w2"),hidden,outputs)&&numbers(n.at("b2"),outputs);
}
inline bool compatible_flag_net(const Json& n,size_t inputs){
    if(!n.is_object()||!n.contains("mean")||!n.contains("scale"))return false;
    if(!numbers(n.at("mean"),inputs)||!numbers(n.at("scale"),inputs,true))return false;
    if(n.contains("layers")){
        size_t out=0;
        if(n.contains("offset")&&(!n.at("offset").is_number()||!std::isfinite(n.at("offset").get<double>())))return false;
        return validate_layers(n.at("layers"),inputs,1u,out);
    }
    if(!n.contains("w")||!n.contains("out")||!n.contains("bias")||!n.contains("offset")||!n.at("bias").is_array())return false;
    const size_t hidden=n.at("bias").size();
    return hidden>0&&matrix(n.at("w"),inputs,hidden)&&numbers(n.at("out"),hidden)&&numbers(n.at("bias"),hidden)&&
           n.at("offset").is_number()&&std::isfinite(n.at("offset").get<double>());
}
inline bool compatible_flags(const Json& f){
    if(!f.is_object())return false;
    for(const auto& [key,inputs]:{std::pair{"split",size_t(9)},{"red",size_t(15)},{"blue",size_t(18)},{"unit",size_t(9)}}){
        if(!f.contains(key)||!compatible_flag_net(f.at(key),inputs))return false;
    }
    return true;
}
inline bool compatible_enabled_heads(const Json& p){
    if(!p.contains("enabled_heads"))return true;
    const auto& eh=p.at("enabled_heads");
    if(eh.is_object()){
        for(const auto& [k,v]:eh.items())if(!v.is_boolean())return false;
        return true;
    }
    if(eh.is_array()){
        for(const auto& x:eh)if(!x.is_string())return false;
        return true;
    }
    return false;
}
inline bool head_enabled(const Json& p,std::string_view head){
    if(!p.is_object())return false;
    if(p.contains("enabled_heads")){
        const auto& eh=p.at("enabled_heads");
        if(eh.is_object()){
            const std::string key(head);
            if(eh.contains(key))return eh.at(key).is_boolean()&&eh.at(key).get<bool>();
        }else if(eh.is_array()){
            for(const auto& x:eh)if(x.is_string()&&x.get<std::string>()==head)return true;
            return false;
        }
    }
    return true;
}
inline bool compatible(const Json& p){
    try{
        if(!p.is_object()||!p.contains("format")||!p.at("format").is_string())return false;
        const auto fmt=p.at("format").get<std::string>();
        const bool v1=fmt=="pvz-seat-policy-v1", v2=fmt=="pvz-seat-policy-v2";
        if(!v1&&!v2)return false;
        if(p.contains("schema_version")){
            if(!p.at("schema_version").is_number_integer())return false;
            const int sv=p.at("schema_version").get<int>();
            if(sv!=1&&sv!=2)return false;
        }
        if(!p.contains("revision")||!p.at("revision").is_string())return false;
        if(!compatible_enabled_heads(p))return false;
        if(v1||p.contains("draft")){
            if(!p.contains("draft")||!compatible_draft(p.at("draft")))return false;
        }
        for(const auto key:{"plant","spawn"}){
            const size_t inputs=std::string(key)=="plant"?535u:539u;
            if(v1||p.contains(key)){
                if(!p.contains(key)||!compatible_event_net(p.at(key),inputs,3u))return false;
            }
        }
        if(v1||p.contains("flags")){
            if(!p.contains("flags")||!compatible_flags(p.at("flags")))return false;
        }
        return true;
    }catch(const std::exception&){
        return false;
    }
}

struct LoadStatus {
    std::filesystem::path source_path;
    std::string sha256;
    std::string format;
    std::string revision;
    bool loaded=false;
    bool is_external=false;
    std::vector<std::pair<std::string,std::string>> rejected;
};

inline std::optional<std::string> read_sidecar_sha256(const std::filesystem::path& path){
    auto sidecar=path;
    sidecar+=std::filesystem::path(".sha256");
    std::ifstream in(sidecar,std::ios::binary);
    if(!in)return std::nullopt;
    std::string token;
    in>>token;
    if(token.size()!=64u)return std::string{};
    for(char& ch:token){
        if(!std::isxdigit(static_cast<unsigned char>(ch)))return std::string{};
        ch=static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    }
    return token;
}

inline std::vector<std::pair<std::filesystem::path,bool>> candidate_paths(){
    std::vector<std::pair<std::filesystem::path,bool>> paths;
    auto push_dir=[&](const std::filesystem::path& dir,bool external){
        if(dir.empty())return;
        paths.emplace_back(dir/"seat-policy-v2.json",external);
        paths.emplace_back(dir/"seat-policy-v1.json",external);
    };
    if(auto p=environment_path("PVZ_AI_POLICY");!p.empty()){
        std::error_code ec;
        if(std::filesystem::is_directory(p,ec))push_dir(p,true);
        else paths.emplace_back(p,true);
    }
    if(auto p=environment_path("PVZ_AI_POLICY_DIR");!p.empty())push_dir(p,true);
    if(auto p=environment_path("PVP_USERDATA");!p.empty())push_dir(p/"ai",true);
    if(!official_content::policy.empty())paths.emplace_back(official_content::policy,false);
    push_dir(native_workspace()/"extract"/"data"/"pvp"/"ai",false);
    return paths;
}

inline std::pair<Json,LoadStatus> load_from_paths(const std::vector<std::pair<std::filesystem::path,bool>>& paths){
    LoadStatus st;
    for(const auto& [path,external]:paths){
        std::ifstream f(path,std::ios::binary);
        if(!f)continue;
        std::string raw((std::istreambuf_iterator<char>(f)),std::istreambuf_iterator<char>());
        const std::string digest=sha256_hex(raw);
        if(const auto expected=read_sidecar_sha256(path);expected.has_value()){
            if(*expected!=digest){
                st.rejected.emplace_back(p8(path),"sidecar sha256 mismatch");
                continue;
            }
        }
        try{
            Json p=Json::parse(raw);
            if(!compatible(p)){
                st.rejected.emplace_back(p8(path),"incompatible schema or layer dimensions");
                continue;
            }
            st.source_path=path;
            st.sha256=digest;
            st.format=p.value("format",std::string{});
            st.revision=p.value("revision",std::string{});
            st.loaded=true;
            st.is_external=external;
            return {std::move(p),std::move(st)};
        }catch(const std::exception& e){
            st.rejected.emplace_back(p8(path),std::string("parse error: ")+e.what());
        }
    }
    return {Json{},std::move(st)};
}

namespace detail {
struct Store {
    std::mutex mu;
    std::atomic<uint64_t> gen{0};
    Json policy;
    LoadStatus status;
};
inline Store& store(){
    static Store s;
    return s;
}
inline void ensure_loaded_locked(Store& s){
    if(s.gen.load(std::memory_order_acquire)!=0)return;
    auto [p,st]=load_from_paths(candidate_paths());
    s.policy=std::move(p);
    s.status=std::move(st);
    s.gen.store(1,std::memory_order_release);
}
} // namespace detail

inline uint64_t generation(){
    auto& s=detail::store();
    uint64_t g=s.gen.load(std::memory_order_acquire);
    if(g!=0)return g;
    std::lock_guard<std::mutex> lock(s.mu);
    detail::ensure_loaded_locked(s);
    return s.gen.load(std::memory_order_acquire);
}
inline const Json& installed(){
    auto& s=detail::store();
    if(s.gen.load(std::memory_order_acquire)==0){
        std::lock_guard<std::mutex> lock(s.mu);
        detail::ensure_loaded_locked(s);
    }
    return s.policy;
}
inline LoadStatus active_status(){
    auto& s=detail::store();
    std::lock_guard<std::mutex> lock(s.mu);
    detail::ensure_loaded_locked(s);
    return s.status;
}
inline LoadStatus reload(){
    auto& s=detail::store();
    std::lock_guard<std::mutex> lock(s.mu);
    auto [p,st]=load_from_paths(candidate_paths());
    s.policy=std::move(p);
    s.status=std::move(st);
    const uint64_t next=s.gen.load(std::memory_order_relaxed)+1u;
    s.gen.store(next==0?1u:next,std::memory_order_release);
    return s.status;
}
}
