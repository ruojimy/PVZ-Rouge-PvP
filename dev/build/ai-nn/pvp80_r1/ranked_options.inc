// Native scores depend on the public state and the candidate card. Test legality in
// score order after finding the production shortlist's 24 legal prior leaders.
static J ranked_options(const V& room,const V& action,const J& request) {
    using namespace pvz::ranked_fast_heads;
    const auto& model=configured().value();
    const auto side=rd(action,V("side")),actor=py::m_get(action,V("seat"),side);
    const auto enemy=side==V("plant")?V("zombie"):V("plant");
    const auto category=py_str(rd(action,V("category")));
    const auto target=py_str(py::m_get(action,V("target"),V(category)));
    const bool ban=py_str(rd(action,V("kind")))=="ban";
    const auto& head=side==V("plant")?model.plant:model.zombie;
    const size_t none=model.keys.size();
    std::vector<size_t> ids;
    for(size_t i=0;i<none;++i){
        const auto& k=model.keys[i];
        if(model.sides[i]==target && (!ban || (category=="secret")==(k.starts_with("secret:")||k.starts_with("zsecret:")))) ids.push_back(i);
    }
    const V decks=attr(room,"decks");
    std::vector<std::pair<size_t,float>> scores;
    rank(model,py_str(side),py_str(rd(action,V("stage"))),ban,rd(decks,side),rd(decks,enemy),attr(room,"bans"),ids,ban,&scores);
    std::vector<float> value(none+1);
    for(auto [i,s]:scores)value[i]=s;
    std::vector<int> legal(none+1,-1);
    auto allowed=[&](size_t i) {
        if(legal[i]<0)legal[i]=!callm(room,Sym(ban?"_ban_error":"_pick_error"),Args{side,i==none?V::none():V(model.keys[i]),actor}).truthy();
        return legal[i]!=0;
    };
    std::vector<size_t> prior=ids, shortlist;
    std::vector<bool> admitted(none,false);
    std::stable_sort(prior.begin(),prior.end(),[&](auto i,auto j){return head.prior[i]>head.prior[j];});
    for(auto i:prior)if(allowed(i)){
        shortlist.push_back(i);admitted[i]=true;
        if(shortlist.size()==24)break;
    }
    for(auto i:ids)if(head.coverage[i]&&!admitted[i]&&legal[i]!=0)shortlist.push_back(i);
    if(ban)shortlist.push_back(none);
    std::stable_sort(shortlist.begin(),shortlist.end(),[&](auto i,auto j){return value[i]>value[j];});
    const auto groups=request.value("groups",std::vector<std::vector<std::string>>{});
    std::vector<std::set<std::string>> sets;
    for(const auto& group:groups)sets.emplace_back(group.begin(),group.end());
    std::vector<J> found(groups.size(),J::array());J top=J::array();
    const auto wanted=request.value("count",8);
    for(auto i:shortlist){
        const auto name=i==none?std::string{}:model.keys[i];
        bool useful=top.size()<wanted;
        for(size_t j=0;j<sets.size();++j)if(found[j].size()<3&&sets[j].count(name))useful=true;
        if(!useful || !allowed(i))continue;
        if(top.size()<wanted)top.push_back(i==none?J(nullptr):J(name));
        for(size_t j=0;j<sets.size();++j)if(found[j].size()<3&&sets[j].count(name))found[j].push_back(name);
    }
    if(top.empty())throw std::runtime_error("no legal ranked candidate");
    return J{{"top",top},{"groups",found},{"checks",int(std::count_if(legal.begin(),legal.end(),[](int n){return n>=0;}))}};
}
