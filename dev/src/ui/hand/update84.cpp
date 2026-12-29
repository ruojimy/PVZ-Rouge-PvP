#include "ui/hand/update84.h"
#include "update/client.h"
#include "core/seat_policy.h"
#include "ui/hand/ranked_fast_heads.h"
#include "ui/gen/pm_menu_view.h"
#include "sim/pvp/gen/pm_almanac_text.h"
#include "sim/pvp/gen/pm_catalog.h"
#include <SDL.h>
#include <algorithm>
#include <mutex>
#include <thread>
#include <cstdio>

namespace pvz::update84 {
void validate_models(const Path& policy,const Path& ranked,const std::string& build){
    const auto model=J::parse(read_small(policy,16*block));
    require(seat_policy::compatible(model)&&model.at("format")=="pvz-seat-policy-v1","战斗 AI 格式或维度错误");
    const auto heads=J::parse(read_small(ranked,16*block));
    require(heads==model.at("draft")&&heads.at("build")==build,"选卡与战斗 AI 不匹配");
    const ranked_fast_heads::Bundle candidate(heads);
    const auto builtin=J::parse(read_small("extract/data/pvp/ai/ranked-fast-heads.json",16*block));
    require(heads.at("keys")==builtin.at("keys")&&heads.at("sides")==builtin.at("sides"),"AI 卡池不兼容");
}
namespace {
Paths paths;
Content content;
enum class Step { idle, offer, ready, install };
struct View {
    Step step=Step::idle;
    bool busy=false;
    std::string message,summary,notes;
};
View view;
struct ChangePage {const char* title;const char* lines[4];};
constexpr ChangePage changes[]={
    {"植物与种植",{
        "胆小菇、海蘑菇各15阳光，毁灭菇125阳光。忧郁蘑菇12生命。",
        "黄金蓓蕾冷却36秒。冰瓜投手、寒冰菇可直接种在雪上。",
        "水兵额外消耗25阳光。雷蘑菇75阳光，啃咬者眩晕0.75秒。",
        "鹦鹉与乌鸦啃咬大蒜或携带体香的戴夫，眩晕0.75秒。"}},
    {"僵尸与自爆",{
        "梯子僵尸100脑光。传送带僵尸125脑光，冷却32秒。",
        "稻草人和垃圾桶各40脑光。垃圾桶冷却28秒，气球冷却32秒。",
        "机枪僵尸移除基础防御，携带散弹攻击时仍有16点防御。",
        "毁灭菇僵尸和小丑僵尸被冰冻或减速时无法自爆。"}},
    {"僵尸秘籍",{
        "威压使植物间隔延长15%。体育生加速25%，斩首行动加速50%。",
        "蹦蹦让两种蹦蹦僵尸获得10点防御。",
        "阿姆斯特朗使报纸僵尸冷却缩短25%。",
        "腐化也适用于僵尸戴夫的普通、红火和蓝火豌豆。"}},
    {"防具与召集旗",{
        "僵王出品提高30%防具生命，穿戴时防御+6，破损后失效。",
        "新获防具也受强化。二手保留75%防具生命，强化只计算一次。",
        "汇流改为召集旗6格内防御+3，死亡自动收集15脑光。",
        "两面旗都生效，重叠处只计算一次。汇流不再加速。"}}
};
constexpr int page_count=int(sizeof(changes)/sizeof(changes[0]));
int change_page=0;
std::mutex mutex;
std::thread work;
std::atomic_bool cancelled=false;
bool enabled=false,entered=false,restart=false,wifi=true;
std::string ai_source;
Offer offer;
std::string mib(uint64_t n){
    char text[48];std::snprintf(text,sizeof(text),"%.2f MiB",double(n)/block);return text;
}
void check_cancel(){require(!cancelled,"已暂停。再次检查可续传已验证的分块");}
View snapshot(){std::lock_guard l(mutex);return view;}
void publish(View state){std::lock_guard l(mutex);view=std::move(state);}
void message(const std::string& text){std::lock_guard l(mutex);view.message=text;}
void run_job(std::string job){
    if(snapshot().busy)return;
    if(work.joinable())work.join();
    cancelled=false;
    auto state=snapshot();
    state.busy=true;
    state.message=job=="check"?"正在检查版本和本地文件…":job=="download"?"正在下载并校验…":"正在准备系统安装…";
    publish(state);
    try{
        work=std::thread([state,job,only_wifi=wifi]()mutable{
            try{
                if(job=="check"){
                    offer=check(paths,only_wifi,check_cancel);
                    const auto& idx=offer.idx;
                    state.step=Step::offer;
                    state.summary=idx.version+"  ·  "+(idx.kind=="content"?"内容更新":idx.kind=="android"?"系统覆盖安装":"退出后更新程序");
                    state.notes=idx.notes;
                    state.message="下载 "+mib(offer.download)+"    预留 "+mib(offer.cache_space+offer.install_space);
                }else if(job=="download"){
                    stage_update(paths,offer,only_wifi,check_cancel,[](uint64_t got,uint64_t total){
                        message("已下载 "+mib(got)+" / "+mib(total)+"，正在校验还原");
                    });
                    state.step=offer.idx.kind=="android"?Step::install:Step::ready;
                    state.message=state.step==Step::install?"已验证安装包，点击安装后由系统确认":"已验证。现在重启或下次打开时生效";
                }else if(job=="install"){
                    state.message=install_android(paths,check_cancel);
                }
            }catch(const std::exception& e){
                if(job!="install")state.step=Step::idle;
                state.message=e.what();
            }
            state.busy=false;publish(std::move(state));
        });
    }catch(...){state.busy=false;state.message="无法创建更新任务";publish(std::move(state));}
}
V bounds(int x,int y,int w,int h){return V::tuple({V(x),V(y),V(w),V(h)});}
void button(const V& r,const std::string& label,int x,int y,int w,const char* op){
    callm(r,SY("button"),Args({V(label),bounds(x,y,w,39),V::tuple({V("update84"),V(op)})},{{SY("size"),V(16)}}));
}
void line(const V& r,const std::string& s,int y,int w,int size=18,bool gold=false){
    pm_menu_view::f__center(Args{r,V(s),bounds(36,y,w-72,34),V(size),gold?pm_menu_view::GOLD:pm_menu_view::PAPER});
}
}
bool startup(){
    if(!*root_modulus||std::string(platform)=="unsupported")return true;
    try{
        paths=locations();
        fs::create_directories(paths.cache);
    }catch(const std::exception& e){
        view.message=e.what();
        return true; // No writable cache: leave the installed offline game available.
    }
#ifdef _WIN32
    if(!start_windows(paths))return false;
#endif
    paths.build=installed_build(paths.root);
    try{
        content=boot(paths);
        official_content::policy=content.policy;
        official_content::ranked=content.ranked;
        enabled=true;
#ifdef __ANDROID__
        if(fs::exists(paths.cache/"apk.idx")){
            auto idx=verify(read_small(paths.cache/"apk.idx"),true);
            if(idx.code>paths.code&&idx.build==paths.build){
                view.step=Step::install;view.summary=idx.version;
                view.message="有已验证下载，可继续安装或重新检查";
            }
        }
#endif
    }catch(const std::exception& e){view.message=e.what();}
    return true;
}
void apply_text(){
    if(content.text.empty())return;
    pm_almanac_text::init();
    for(const auto& [section,rows]:content.text.items())for(const auto& [key,value]:rows.items())
        require(py::in(V(key),pm_catalog::CARDS),"图鉴含未知卡牌，重新启动将恢复原内容");
    for(const auto& [section,rows]:content.text.items()){
        auto& table=section=="NOTES"?pm_almanac_text::NOTES:pm_almanac_text::BRIEF;
        for(const auto& [key,value]:rows.items())pvz::setitem(table,V(key),V(value.get<std::string>()));
    }
}
void home(const V& r){
    if(enabled&&!entered){
        try{
            require(!pm_catalog::CARDS.kv().empty(),"卡表未初始化");
            require(fs::is_directory(paths.root/"extract/assets")&&fs::is_regular_file(paths.root/"fonts/freesansbold.ttf"),"缺少基础资源");
            const auto ai=seat_policy::active_status();
            require(ai.loaded,"AI 权重加载失败");
            ai_source=ai.is_external?"玩家自选":ai.source_path==content.policy?"官方更新":"程序内置";
            const auto saves=environment_path("PVP_USERDATA");
            if(!saves.empty()&&fs::exists(saves/"player.json"))
                require(J::accept(read_small(saves/"player.json",16*block)),"玩家存档无法读取");
            confirm(paths);
        }catch(const std::exception& e){view.message=e.what();enabled=false;}
        entered=true;
    }
    auto size=py::as_seq(callm(getattr(r,SY("screen")),SY("get_size"),Args{}));
    button(r,"检查更新",int(size.idx(0).num())-175,68,150,"open");
}
void draw(const V& r){
    auto size=py::as_seq(callm(getattr(r,SY("screen")),SY("get_size"),Args{}));
    int w=int(size.idx(0).num()),h=int(size.idx(1).num());
    auto s=snapshot();
    pm_menu_view::f__backdrop(Args{r});
    const int small=std::clamp((w-60)/36,13,17);
    line(r,"游戏更新与平衡调整",h/30,w,27,true);
    const auto build=paths.build.empty()?py_str(rd(pm_catalog::RULES,V("build"))):paths.build;
    line(r,"当前程序 "+build+(content.version.empty()?"":"   内容 "+content.version)+
        (ai_source.empty()?"":"   AI 来源 "+ai_source),h/30+34,w,small);
    const auto& page=changes[change_page];
    const int top=std::max(h/5,84),gap=std::clamp(h/17,23,40);
    const int bw=std::clamp(w/7,86,136);
    const int mid=w/2,span=std::min(240,mid-bw-14);
    const int panel_width=std::min(w-28,std::max(2*(span+bw)+52,small*36+64));
    const int msg_y=std::min(h-std::max(56,h/8)-37,top+47+6*gap);
    callm(r,SY("box"),Args{bounds(mid-panel_width/2,top-19,panel_width,106+3*gap)});
    button(r,"上一页",mid-span-bw,top,bw,"previous");
    line(r,std::string("PvP84 r3  ·  ")+page.title+"    "+std::to_string(change_page+1)+" / "+std::to_string(page_count),top+2,w,small+2,true);
    button(r,"下一页",mid+span,top,bw,"next");
    const int first=top+43;
    for(int i=0;i<4;++i)line(r,page.lines[i],first+i*gap,w,small);
    int y=h-std::max(56,h/8);
    const int status=first+4*gap+4;
    if(!s.summary.empty())line(r,s.summary,status,w,small+1,true);
    if(!s.notes.empty())line(r,s.notes,status+gap,w,small);
    if(!s.message.empty()){
        if(!enabled&&s.summary.empty()&&s.notes.empty()){
            const int strip=std::min(panel_width,small*30+32);
            callm(r,SY("box"),Args{bounds(mid-strip/2,msg_y-9,strip,52)});
        }
        line(r,s.message,msg_y,w,small);
    }
    if(s.busy){
        button(r,"暂停并保留进度",w/2-95,y,190,"pause");
        return;
    }
    if(!enabled){button(r,"返回主菜单",mid-95,y,190,"back");return;}
    const auto width=std::min(190,(w-80)/3);
    button(r,"返回主菜单",w/2-width/2-width-12,y,width,"back");
    button(r,"重新检查",w/2-width/2,y,width,"check");
    int x=w/2+width/2+12;
    if(s.step==Step::offer)button(r,"下载更新",x,y,width,"download");
    if(s.step==Step::install)button(r,"安装更新",x,y,width,"install");
    if(s.step==Step::ready){
#ifdef _WIN32
        button(r,"保存并重启",x,y,width,"restart");
#else
        button(r,"保存并退出",x,y,width,"restart");
        line(r,"退出后请再次打开游戏",y-68,w,16);
#endif
    }
#ifdef __ANDROID__
    button(r,wifi?"仅 Wi-Fi 下载":"允许移动网络",w-195,20,170,"wifi");
#endif
}
bool action(const V& app,const V& input){
    const V state=getattr(app,SY("state")),screen=rd(state,V("screen"));
    if(input.len()<2||input.idx(0)!=V("update84"))return screen==V("update84");
    const V op=input.idx(1);
    if(screen==V("home")&&op==V("open")){
        for(auto key:{"room","transport","playback","tutorial","ai_room"})
            if(getattr(app,Sym(key),V::none()).truthy())return true;
        change_page=0;
        pvz::setitem(state,V("screen"),V("update84"));
        if(!enabled){if(snapshot().message.empty())message("此版本需手动更新，可从 GitHub 发布页下载。");}
        else if(snapshot().step==Step::idle)run_job("check");
        return true;
    }
    if(screen!=V("update84"))return true;
    if(op==V("previous")||op==V("next")){
        change_page=(change_page+(op==V("next")?1:page_count-1))%page_count;
        return true;
    }
    auto s=snapshot();
    if(s.busy){
        if(op==V("back")||op==V("pause")){cancelled=true;message("等待当前请求结束…");}
        return true;
    }
    if(op==V("back")){
        stop();pvz::setitem(state,V("screen"),V("home"));
    }else if(enabled){
        if(op==V("check"))run_job("check");
        else if(op==V("wifi"))wifi=!wifi;
        else if(op==V("download")&&s.step==Step::offer)run_job("download");
        else if(op==V("install")&&s.step==Step::install)run_job("install");
        else if(op==V("restart")&&s.step==Step::ready){
            restart=true;pvz::setattr(app,SY("running"),V(false));
        }
    }
    return true;
}
void stop(){cancelled=true;if(work.joinable())work.join();}
void finish(){
    stop();
#ifdef _WIN32
    if(restart)restart_windows(fs::exists(paths.cache/"program.idx"));
#endif
}
}
