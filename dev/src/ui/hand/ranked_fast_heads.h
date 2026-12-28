#pragma once

#include "sim/pvp/pvprt.h"
#include "core/resource_paths.h"
#include "core/seat_policy.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <limits>
#include <mutex>
#include <nlohmann/json.hpp>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace pvz::ranked_fast_heads {
using Json=nlohmann::json;

enum class Activation { Gelu, Tanh, Relu, Silu, Linear };

inline Activation parse_activation(const Json& node,Activation fallback){
    if(!node.is_object()||!node.contains("activation"))return fallback;
    const auto name=node.at("activation").get<std::string>();
    if(name=="gelu")return Activation::Gelu;
    if(name=="tanh")return Activation::Tanh;
    if(name=="relu")return Activation::Relu;
    if(name=="silu")return Activation::Silu;
    if(name=="linear")return Activation::Linear;
    throw std::invalid_argument("unsupported ranked draft activation: "+name);
}

inline float gelu(float x){return .5f*x*(1.f+std::erf(x*.7071067811865475f));}

inline float apply_activation(float x,Activation act){
    switch(act){
        case Activation::Gelu:return gelu(x);
        case Activation::Tanh:return std::tanh(x);
        case Activation::Relu:return x>0.f?x:0.f;
        case Activation::Silu:return x/(1.f+std::exp(-std::clamp(x,-40.f,40.f)));
        case Activation::Linear:return x;
    }
    return x;
}

struct Dense {
    std::vector<std::vector<float>> weights;
    std::vector<float> bias;
    size_t inputs=0;
    size_t outputs=0;
    Activation activation=Activation::Linear;
    Dense(const Json& source,size_t expected_in,std::optional<size_t> expected_out,Activation default_act)
        :weights(source.at("weights").get<decltype(weights)>()),bias(source.at("bias").get<decltype(bias)>()),
         inputs(expected_in),outputs(weights.size()),activation(parse_activation(source,default_act)){
        if(outputs==0||bias.size()!=outputs||(expected_out&&outputs!=*expected_out)||
           std::any_of(weights.begin(),weights.end(),[&](const auto& row){return row.size()!=inputs;}))
            throw std::invalid_argument("incompatible ranked draft layer");
    }
    float row(size_t index,const float* values)const{
        float result=bias[index];
        const auto& w=weights[index];
        for(size_t i=0;i<w.size();++i)result+=w[i]*values[i];
        return result;
    }
    void forward(const float* values,std::vector<float>& out)const{
        out.resize(outputs);
        for(size_t i=0;i<outputs;++i)out[i]=apply_activation(row(i,values),activation);
    }
};

struct Mlp {
    std::vector<Dense> layers;
    size_t input_dim=0;
    size_t output_dim=0;
    Mlp(const Json& source,size_t expected_in,std::optional<size_t> expected_out,Activation default_act)
        :input_dim(expected_in){
        size_t cur=expected_in;
        auto push_list=[&](const Json& arr){
            if(!arr.is_array()||arr.empty())throw std::invalid_argument("empty ranked draft layers");
            for(size_t i=0;i<arr.size();++i){
                const bool last=i+1==arr.size();
                layers.emplace_back(arr[i],cur,last?expected_out:std::nullopt,default_act);
                cur=layers.back().outputs;
            }
        };
        if(source.is_array())push_list(source);
        else if(source.is_object()&&source.contains("layers"))push_list(source.at("layers"));
        else{
            layers.emplace_back(source,cur,expected_out,default_act);
            cur=layers.back().outputs;
        }
        output_dim=cur;
    }
    void forward(const std::vector<float>& in,std::vector<float>& out,std::vector<float>& scratch)const{
        if(layers.size()==1){layers[0].forward(in.data(),out);return;}
        const std::vector<float>* src=&in;
        for(size_t i=0;i<layers.size();++i){
            const bool to_out=(i+1==layers.size());
            std::vector<float>& dst=to_out?out:((i%2==0)?scratch:out);
            layers[i].forward(src->data(),dst);
            src=&dst;
        }
    }
};

struct Head {
    size_t hidden=0;
    std::vector<std::vector<float>> cards;
    std::vector<double> prior;
    std::vector<bool> coverage;
    std::string shortlist_mode;
    size_t shortlist_k=24;
    double temperature=0.;
    size_t top_k=0;
    Mlp context,score,output;
    static size_t infer_hidden(const Json& source,size_t count){
        const auto& c=source.at("cards");
        if(!c.is_array()||c.size()!=count+1||!c.at(0).is_array()||c.at(0).empty())
            throw std::invalid_argument("incompatible ranked draft vocabulary");
        return c.at(0).size();
    }
    Head(const Json& source,size_t count,const std::string& bundle_mode,size_t bundle_k,double bundle_temp,size_t bundle_top_k,bool v1)
        :hidden(infer_hidden(source,count)),
         cards(source.at("cards").get<decltype(cards)>()),
         shortlist_mode(source.value("shortlist_mode",bundle_mode)),
         shortlist_k(size_t(source.value("shortlist_k",int64_t(bundle_k)))),
         temperature(source.value("temperature",bundle_temp)),
         top_k(size_t(source.value("top_k",int64_t(bundle_top_k)))),
         context(source.at("context"),4*hidden+11,std::nullopt,Activation::Gelu),
         score(source.at("score"),context.output_dim+hidden,std::nullopt,Activation::Gelu),
         output(source.at("output"),score.output_dim,1u,Activation::Linear){
        if(cards.size()!=count+1||std::any_of(cards.begin(),cards.end(),[&](const auto& row){return row.size()!=hidden;}))
            throw std::invalid_argument("incompatible ranked draft card embeddings");
        if(!seat_policy::valid_shortlist_mode(shortlist_mode)||shortlist_k==0||temperature<0.||!std::isfinite(temperature))
            throw std::invalid_argument("invalid ranked draft head controls");
        const bool need_shortlist=v1||shortlist_mode!="all_legal";
        if(source.contains("prior"))prior=source.at("prior").get<decltype(prior)>();
        if(source.contains("coverage"))coverage=source.at("coverage").get<decltype(coverage)>();
        if(need_shortlist&&(prior.size()!=count||coverage.size()!=count))
            throw std::invalid_argument("incompatible ranked draft shortlist metadata");
        if((!prior.empty()&&prior.size()!=count)||(!coverage.empty()&&coverage.size()!=count))
            throw std::invalid_argument("incompatible ranked draft prior/coverage length");
    }
};

struct Bundle {
    std::string format;
    std::string build;
    std::string shortlist_mode;
    std::vector<std::string> keys,sides;
    Head plant,zombie;
    explicit Bundle(const Json& source)
        :format(source.at("format").get<std::string>()),
         build(source.value("build",std::string{})),
         shortlist_mode(source.value("shortlist_mode",format=="pvz-ranked-fast-draft-2"?"all_legal":"prior24_cov")),
         keys(source.at("keys").get<decltype(keys)>()),
         sides(source.at("sides").get<decltype(sides)>()),
         plant(source.at("plant"),keys.size(),shortlist_mode,size_t(source.value("shortlist_k",int64_t(24))),
               source.value("temperature",0.),size_t(source.value("top_k",int64_t(0))),format=="pvz-ranked-fast-draft-1"),
         zombie(source.at("zombie"),keys.size(),shortlist_mode,size_t(source.value("shortlist_k",int64_t(24))),
                source.value("temperature",0.),size_t(source.value("top_k",int64_t(0))),format=="pvz-ranked-fast-draft-1"){
        if((format!="pvz-ranked-fast-draft-1"&&format!="pvz-ranked-fast-draft-2")||
           keys.empty()||sides.size()!=keys.size()||!std::is_sorted(keys.begin(),keys.end()))
            throw std::invalid_argument("incompatible ranked draft bundle");
        for(size_t i=1;i<keys.size();++i)if(keys[i]==keys[i-1])throw std::invalid_argument("duplicate ranked draft key");
    }
    size_t id(const std::string& key)const{
        const auto found=std::lower_bound(keys.begin(),keys.end(),key);
        if(found==keys.end()||*found!=key)throw std::invalid_argument("unknown ranked card");
        return size_t(found-keys.begin());
    }
};

namespace detail {
inline std::optional<Bundle> load_configured(){
    const auto path=environment_path("PVZ_RANKED_FAST_HEADS");
    if(path.empty()){
        const auto& p=seat_policy::installed();
        if(!p.is_null()){
            if(!seat_policy::head_enabled(p,"draft"))return {};
            if(p.contains("draft")){
                try{return Bundle(p.at("draft"));}catch(const std::exception&){return {};}
            }
            return {};
        }
    }
    const auto source=!path.empty()?path:
        !official_content::ranked.empty()?official_content::ranked:
        native_workspace()/"extract"/"data"/"pvp"/"ai"/"ranked-fast-heads.json";
    std::ifstream file(source,std::ios::binary);
    if(!file)return {};
    try{return Bundle(Json::parse(file));}catch(const std::exception&){return {};}
}
inline uint64_t mix64(uint64_t h,uint64_t v){
    h^=v+0x9e3779b97f4a7c15ull+(h<<6u)+(h>>2u);
    return h;
}
inline uint64_t mix_str(uint64_t h,std::string_view s){
    for(unsigned char c:s)h=mix64(h,c);
    return mix64(h,s.size());
}
inline double deterministic_unit(uint64_t seed){
    uint64_t z=seed+0x9e3779b97f4a7c15ull;
    z=(z^(z>>30u))*0xbf58476d1ce4e5b9ull;
    z=(z^(z>>27u))*0x94d049bb133111ebull;
    z=z^(z>>31u);
    return double(z>>11u)*(1./9007199254740992.);
}
struct Cache {
    std::mutex mu;
    uint64_t gen=0;
    std::optional<Bundle> bundle;
};
inline Cache& cache(){
    static Cache c;
    return c;
}
} // namespace detail

inline const std::optional<Bundle>& configured(){
    auto& c=detail::cache();
    const uint64_t g=seat_policy::generation();
    if(c.gen!=g){
        std::lock_guard<std::mutex> lock(c.mu);
        if(c.gen!=g){
            c.bundle=detail::load_configured();
            c.gen=g;
        }
    }
    return c.bundle;
}

inline void reload(){
    auto& c=detail::cache();
    std::lock_guard<std::mutex> lock(c.mu);
    c.bundle=detail::load_configured();
    c.gen=seat_policy::generation();
}

inline std::optional<V> rank(const Bundle& model,const std::string& side,const std::string& stage,bool ban,
                             const V& mine,const V& enemy,const V& bans,std::vector<size_t> offers,bool pass){
    const auto& head=side=="plant"?model.plant:model.zombie;
    const auto none=model.keys.size();
    const size_t hidden=head.hidden;
    if(offers.empty())return pass?std::optional<V>(V::none()):std::nullopt;

    std::vector<size_t> candidates;
    if(head.shortlist_mode=="all_legal"||head.prior.empty()||head.coverage.empty()){
        std::sort(offers.begin(),offers.end());
        candidates=offers;
    }else{
        std::stable_sort(offers.begin(),offers.end(),[&](size_t a,size_t b){return head.prior[a]>head.prior[b];});
        candidates=offers;
        if(candidates.size()>head.shortlist_k)candidates.resize(head.shortlist_k);
        std::sort(offers.begin(),offers.end());
        for(const auto i:offers)
            if(head.coverage[i]&&std::find(candidates.begin(),candidates.end(),i)==candidates.end())candidates.push_back(i);
    }
    if(pass)candidates.push_back(none);

    std::vector<float> input(4*hidden+11,0.f);
    const auto add=[&](size_t group,size_t id){
        const auto& emb=head.cards[id];
        for(size_t i=0;i<hidden;++i)input[group*hidden+i]+=emb[i];
    };
    uint64_t sample_seed=detail::mix_str(detail::mix_str(0x51a7f319u,side),stage);
    sample_seed=detail::mix64(sample_seed,uint64_t(ban));
    for(size_t group=0;group<3;++group){
        const auto& list=group==0?mine:group==1?enemy:bans;
        for(const auto& key:list.items()){
            if(!key.truthy())continue;
            const auto name=py_str(key);
            sample_seed=detail::mix_str(sample_seed,name);
            const auto it=std::lower_bound(model.keys.begin(),model.keys.end(),name);
            if(it==model.keys.end()||*it!=name)continue; // Test-only and workshop cards have no trained embedding.
            const size_t id=size_t(it-model.keys.begin());
            add(group==2&&model.sides[id]!=side?3:group,id);
        }
    }
    const std::array<float,11> flags{float(stage=="opening_ban"),float(stage=="opening_pick"),float(stage=="second_ban"),
        float(stage=="final_pick"),float(!ban),float(ban),float(side=="plant"),float(side=="zombie"),
        float(mine.len())/7.f,float(enemy.len())/7.f,float(bans.len())/16.f};
    std::copy(flags.begin(),flags.end(),input.begin()+ptrdiff_t(4*hidden));

    std::vector<float> ctx_out,scratch,features,out_vec;
    head.context.forward(input,ctx_out,scratch);
    std::vector<float> pair(ctx_out.size()+hidden,0.f);
    std::copy(ctx_out.begin(),ctx_out.end(),pair.begin());

    std::vector<std::pair<size_t,float>> scored;
    scored.reserve(candidates.size());
    auto best=candidates.front();
    float best_value=-std::numeric_limits<float>::infinity();
    for(const auto id:candidates){
        sample_seed=detail::mix64(sample_seed,id);
        std::copy(head.cards[id].begin(),head.cards[id].end(),pair.begin()+ptrdiff_t(ctx_out.size()));
        head.score.forward(pair,features,scratch);
        head.output.forward(features,out_vec,scratch);
        const float value=out_vec[0];
        scored.emplace_back(id,value);
        if(value>best_value){best=id;best_value=value;}
    }

    if(head.temperature>0.&&scored.size()>1){
        if(head.top_k>0&&head.top_k<scored.size()){
            std::stable_sort(scored.begin(),scored.end(),[](const auto& a,const auto& b){return a.second>b.second;});
            scored.resize(head.top_k);
        }
        double max_s=-std::numeric_limits<double>::infinity();
        for(const auto& [id,s]:scored)max_s=std::max(max_s,double(s));
        std::vector<double> probs(scored.size(),0.);
        double sum=0.;
        for(size_t i=0;i<scored.size();++i){
            probs[i]=std::exp((double(scored[i].second)-max_s)/head.temperature);
            sum+=probs[i];
        }
        if(sum>0.&&std::isfinite(sum)){
            const double u=detail::deterministic_unit(sample_seed)*sum;
            double acc=0.;
            best=scored.back().first;
            for(size_t i=0;i<scored.size();++i){
                acc+=probs[i];
                if(u<=acc){best=scored[i].first;break;}
            }
        }
    }
    return best==none?V::none():V(model.keys[best]);
}

inline std::optional<V> choose(const V& room,const V& action){
    const auto& model=configured();
    if(!model)return {};
    const auto mode=py_str(getattr(room,Sym("mode")));
    if(mode!="duel"&&mode!="duo")return {};
    const auto side=rd(action,V("side"));
    const auto actor=py::m_get(action,V("seat"),side);
    const auto foe=side==V("plant")?V("zombie"):V("plant");
    auto decks=getattr(room,Sym("decks")), bans=getattr(room,Sym("bans"));
    if(mode=="duo"){
        auto scoped=callm(room,Sym("advisor_view"),Args{actor});
        decks=rd(scoped,V("decks"));
    }
    const bool ban=rd(action,V("kind"))==V("ban");
    const auto category=py_str(rd(action,V("category")));
    const auto target=py_str(py::m_get(action,V("target"),V(category)));
    const auto check=Sym(ban?"_ban_error":"_pick_error");
    std::vector<size_t> offers;
    for(size_t i=0;i<model->keys.size();++i){
        const auto& key=model->keys[i];
        if(model->sides[i]!=target||(ban&&((category=="secret")!=(key.starts_with("secret:")||key.starts_with("zsecret:")))))continue;
        try{
            if(!callm(room,check,Args{side,V(key),actor}).truthy())offers.push_back(i);
        }catch(const PyError&){
            // Relaxed compatibility: ignore keys absent from this build's card table.
        }
    }
    const bool pass=ban&&!callm(room,check,Args{side,V::none(),actor}).truthy();
    return rank(*model,py_str(side),py_str(rd(action,V("stage"))),ban,rd(decks,side),rd(decks,foe),bans,std::move(offers),pass);
}

// Candidate rows are supplied by the active mode after dependency, terrain, slot and opening-resource checks.
inline V recommendation(const V& side,const V& mine,const V& enemy,const V& public_bans,const V& rows,const V& preferred){
    const auto& model=configured();
    if(!model)return V::none();
    std::vector<size_t> offers,preferred_offers;
    for(const auto& row:rows.items()){
        const auto key=row.idx(1);const auto name=py_str(key);
        const auto it=std::lower_bound(model->keys.begin(),model->keys.end(),name);
        if(it==model->keys.end()||*it!=name)continue;
        const auto i=size_t(it-model->keys.begin());offers.push_back(i);
        if(preferred.truthy()&&py::in(key,preferred))preferred_offers.push_back(i);
    }
    if(!preferred_offers.empty())offers=std::move(preferred_offers);
    std::sort(offers.begin(),offers.end());
    const auto card=rank(*model,py_str(side),mine.len()<3?"opening_pick":"final_pick",false,
                         mine,enemy,public_bans,std::move(offers),false);
    if(card)for(const auto& row:rows.items())if(row.idx(1)==*card)return row;
    return V::none();
}
}
