#pragma once
#include <string_view>

namespace pvz::typed72 {
constexpr bool pea_hybrid_plant(std::string_view name) {
    if(name.starts_with("plant:"))name.remove_prefix(6);
    return name=="豌豆射手" || name=="寒冰射手" || name=="双发射手" ||
           name=="机枪射手" || name=="裂荚射手" || name=="原始豌豆射手";
}
}
