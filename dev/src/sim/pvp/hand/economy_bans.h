#pragma once
#include <algorithm>
#include <array>
#include <string_view>

namespace pvz {
struct EconomyBanGroup {
    std::array<std::string_view,3> cards;
    std::string_view notice;
};
inline const EconomyBanGroup* economy_ban_group(std::string_view key){
    static constexpr EconomyBanGroup groups[]{
        {{"plant:阳光菇","plant:向日葵","plant:双子向日葵"},"阳光菇、向日葵、双子向日葵三者中最多禁用一个"},
        {{"zombie:脑光墓碑","zombie:双生脑光墓碑","zombie:成长脑光墓碑"},"脑光墓碑、双生脑光墓碑、成长脑光墓碑三者中最多禁用一个"},
    };
    for(const auto& group:groups)
        if(std::find(group.cards.begin(),group.cards.end(),key)!=group.cards.end())return &group;
    return nullptr;
}
}
