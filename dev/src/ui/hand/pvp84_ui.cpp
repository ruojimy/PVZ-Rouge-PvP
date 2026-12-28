#include "ui/hand/pvp84_ui.h"
#include "sim/pvp/gen/pm_catalog.h"
#include "ui/gen/pm_hud.h"
#include "ui/gen/pm_menu_view.h"
#include <algorithm>
#include <chrono>
#include <cmath>

namespace pvz::pvp84 {
namespace {
V get(const V& d,const char* key,V fallback=V::none()){
    return d.is_dict()?py::m_get(d,V(key),fallback):fallback;
}
V box(int x,int y,int w,int h){return V::tuple({V(x),V(y),V(w),V(h)});}
V point(int x,int y){return V::tuple({V(x),V(y)});}
void button(const V& r,const V& label,const V& rect,const V& action,int size=16){
    callm(r,SY("button"),Args({label,rect,action},{{SY("size"),V(size)}}));
}
void fill(const V& r,const V& rect,int red,int green,int blue){
    callm(getattr(r,SY("screen")),SY("fill"),Args{V::tuple({V(red),V(green),V(blue)}),rect});
}
double now(){
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
}

bool action(const V& app,const V& a){
    if(!a.truthy())return false;
    if(a.idx(0)=="hand_card")return action(app,V::tuple({V("pvp84"),V("hand_card")}));
    if(a.idx(0)!="pvp84")return false;
    V state=getattr(app,SY("state"));
    const auto op=a.idx(1);
    if(op=="versus"||op=="home"){
        setitem(state,V("versus84"),V(op=="versus"));
        setitem(state,V("keyboard_focus"),V::none());
        setitem(state,V("message"),V(""));
    }else if(op=="sticky_grave"||op=="hand_card"){
        setitem(state,op,V(!py::m_get(state,op,V(op=="sticky_grave")).truthy()));
        if(op=="sticky_grave")setitem(state,V("grave"),V::none());
        callm(app,SY("save_settings"),Args{});
    }else if(op=="slider"){
        // Keyboard/gamepad activation advances one step. Pointer drags commit on release.
        const auto key=a.idx(2);
        const double delta=rd(state,key).num()>=a.idx(6).num()/100.?-.01:.01;
        callm(app,SY("action"),Args{key=="ui_scale"||key=="zoom"?
            V::tuple({V("setting"),key,V(delta)}):V::tuple({key,V(delta)})});
    }
    return true;
}

void slider(const V& r,const V& state,const V& key,int x,int y,int width){
    const bool scale=key=="ui_scale"||key=="zoom";
    const int lo=key=="ui_scale"?80:key=="zoom"?65:0;
    const int hi=key=="ui_scale"?(get(state,"touch_mode").truthy()?160:115):key=="zoom"?150:100;
    const int h=scale?40:36,step=scale?44:36;
    auto adjust=[&](double d){
        return scale?V::tuple({V("setting"),key,V(d)}):V::tuple({key,V(d)});
    };
    button(r,V("-"),box(x,y,step,h),adjust(-.01),20);
    button(r,V("+"),box(x+width-step,y,step,h),adjust(.01),20);
    const int left=x+step+12,w=width-2*(step+12),cy=y+h/2;
    const int value=std::clamp(int(std::lround(rd(state,key).num()*100)),lo,hi);
    const int dx=int(std::lround(double(value-lo)*w/(hi-lo)));
    fill(r,box(left,cy-4,w,8),46,37,26);
    if(dx)fill(r,box(left,cy-3,dx,6),216,169,79);
    fill(r,box(left+dx-7,cy-12,14,24),72,49,32);
    fill(r,box(left+dx-5,cy-10,10,20),255,223,139);
    const auto hit=callm(getattr(r,SY("pg")),SY("Rect"),Args{box(left-9,y,w+18,h)});
    const auto a=V::tuple({V("pvp84"),V("slider"),key,V(left),V(w),V(lo),V(hi)});
    py::m_append(getattr(r,SY("controls")),V::tuple({hit,a}));
}

bool drag(const V& app,const V& capture,const V& pos,bool finish){
    if(!capture.truthy()||capture.len()<6||capture.idx(0)!=V(1))return false;
    const V a=capture.idx(1);
    if(!a.truthy()||a.len()!=7||a.idx(0)!="pvp84"||a.idx(1)!="slider")return false;
    V state=getattr(app,SY("state"));
    if(get(state,"screen")!=capture.idx(5))return true;
    const double fraction=std::clamp((pos.idx(0).num()-a.idx(3).num())/a.idx(4).num(),0.,1.);
    const V key=a.idx(2);
    setitem(state,key,V(std::round(a.idx(5).num()+fraction*(a.idx(6).num()-a.idx(5).num()))/100.));
    // Keep logical coordinates stable throughout a drag, including on touchscreens.
    if(finish){
        if(key=="ui_scale"||key=="zoom")callm(app,SY("apply_scale"),Args{});
        callm(app,SY("save_settings"),Args{});
    }
    return true;
}
void options(const V& r,const V& state){
    button(r,V(get(state,"sticky_grave",V(true)).truthy()?"记住出兵墓碑　开":"记住出兵墓碑　关"),
           box(438,340,182,40),V::tuple({V("pvp84"),V("sticky_grave")}),15);
    button(r,V(get(state,"hand_card").truthy()?"放置预览　手持卡牌":"放置预览　单位模型"),
           box(332,300,267,33),V::tuple({V("pvp84"),V("hand_card")}),15);
}
void close_frame(const V& r,const V& x,const V& y,const V& w,const V& h){
    auto screen=getattr(r,SY("screen"));
    auto strip=callm(screen,SY("subsurface"),Args{box(int(x.num()+w.num())-10,int(y.num()),10,int(h.num()))});
    auto flipped=callm(getattr(getattr(r,SY("pg")),SY("transform")),SY("flip"),Args{strip,V(true),V(false)});
    callm(screen,SY("blit"),Args{flipped,point(int(x.num()),int(y.num()))});
}

V nearest(V hits,const V& x,const V& y,const V& width){
    if(hits.len()<2)return hits;
    auto distance=[&](const V& unit){
        const double dx=std::remainder(rd(unit,V("x")).num()-x.num(),width.num());
        const double dy=rd(unit,V("y")).num()-20.-y.num();
        return dx*dx+dy*dy;
    };
    size_t best=0;
    for(size_t i=1;i<hits.len();++i)if(distance(hits.idx(i))<distance(hits.idx(best)))best=i;
    if(best){
        const V first=hits.idx(0),chosen=hits.idx(best);
        setitem(hits,V(0),chosen);
        setitem(hits,V(int(best)),first);
    }
    return hits;
}
V grave(const V& state,const V& hits){
    if(hits.truthy())return rd(hits.idx(0),V("id"));
    return get(state,"sticky_grave",V(true)).truthy()?get(state,"grave"):V::none();
}
bool dim(const V& player,const V& card){
    const auto resource=get(player,"resource");
    return !resource.is_none()&&get(card,"category")!="secret"&&resource.num()<get(card,"cost",V(0)).num();
}
void battle_bar(const V& r,const V& state,int right,int bottom){
    const bool held=get(state,"hand_card").truthy();
    const int h=24,w=96;
    button(r,V(held?"切换为模型":"手持卡牌"),box(right-w,bottom-h,w,h),
           V::tuple({V("pvp84"),V("hand_card")}),13);
}
void hand(const V& r,const V& view,const V& state){
    if(!get(state,"hand_card").truthy())return;
    const auto pointer=get(state,"pointer_pos"),key=get(state,"selected_card");
    if(!pointer.truthy()||!key.truthy()||!get(state,"placement_preview").truthy())return;
    const auto game=get(view,"battle"),players=get(game,"players");
    const auto p=get(players,py_str(get(state,"active_side")).c_str());
    if(!p.is_dict())return;
    auto map=get(game,"map");
    if(!map.is_dict())map=get(view,"map");
    const auto card=pm_hud::f_battle_card(Args{key,p,game,get(get(map,"environment"),"night",V(false)),get(state,"copy")});
    // The pointer and logical surface already share a coordinate system. Only the
    // ground marker goes through the world camera, never the packet itself.
    const auto size=callm(getattr(r,SY("screen")),SY("get_size"),Args{});
    const bool touch=get(state,"touch_mode").truthy();
    const int w=touch?70:62,h=touch?96:85;
    const int x=std::clamp(int(pointer.idx(0).num())-w/2,0,int(size.idx(0).num())-w);
    const int y=std::clamp(int(pointer.idx(1).num())-(touch?h+24:h/2),0,int(size.idx(1).num())-h);
    callm(r,SY("seed_packet"),Args({key,box(x,y,w,h)},{{SY("label"),V(false)},
        {SY("cost"),rd(card,V("cost"))},{SY("display_card"),card},{SY("disabled"),V(dim(p,card))}}));
}

// Only the UI owns this transition. Wait for a committed deck change so that
// bans, pending picks and rejected commands cannot create phantom cards.
void draft_start(V state,const V& view){
    const auto prev=get(state,"bp84_phase");
    setitem(state,V("bp84_picking"),V(prev=="picking"));
    setitem(state,V("bp84_phase"),get(view,"phase"));
    setitem(state,V("bp84_sources"),get(state,"bp84_visible",V::dict()));
    setitem(state,V("bp84_visible"),V::dict());
    if(!get(state,"bp84_flights").is_dict())setitem(state,V("bp84_flights"),V::dict());
    setitem(state,V("bp84_time"),V(now()));
}
void draft_source(const V& state,const V& key,const V& rect){
    auto visible=get(state,"bp84_visible");
    if(visible.is_dict())setitem(visible,key,rect);
}
bool flying(const V& state,const V& side,const V& seat,const V& key,const V& index,const V& slot,const V& deck){
    V flights=get(state,"bp84_flights");
    if(!flights.is_dict())return false;
    const V who=seat.truthy()?seat:side, id=V::tuple({who,index});
    const auto previous=py::m_get(get(state,"bp84_counts",V::dict()),who,V(-1));
    const auto time=get(state,"bp84_time");
    if(get(state,"bp84_picking").truthy()&&previous==index&&index.num()+1==deck.len()){
        auto from=py::m_get(get(state,"bp84_sources"),key);
        setitem(flights,id,V::tuple({key,from,slot,time,side}));
    }
    const auto active=py::m_get(flights,id);
    return active.truthy()&&active.idx(0)==key&&(time.num()-active.idx(3).num())<.26;
}
void draft_finish(const V& r,V state,const V& view,const V& boxes){
    V counts=V::dict();
    for(const auto& [who,deck]:py::items_vec(get(view,"decks",V::dict())))setitem(counts,who,V(int(deck.len())));
    setitem(state,V("bp84_counts"),counts);
    auto flights=get(state,"bp84_flights");
    const double time=get(state,"bp84_time").num();
    for(const auto& [id,f]:py::items_vec(flights)){
        double t=(time-f.idx(3).num())/.26;
        const auto deck=py::m_get(get(view,"decks"),id.idx(0),V::list());
        if(t>=1.||id.idx(1).num()>=deck.len()||rd(deck,id.idx(1))!=f.idx(0)){
            callm(flights,SY("pop"),Args{id});
            continue;
        }
        auto from=f.idx(1);
        if(!from.truthy()){
            const auto panel=rd(boxes,f.idx(4));
            from=box(int(panel.idx(0).num()+panel.idx(2).num()*.5)-26,int(panel.idx(1).num()+panel.idx(3).num()*.5)-36,52,72);
        }
        t=t*t*(3.-2.*t);
        const auto dest=f.idx(2);
        auto at=[&](int i){return int(std::lround(from.idx(i).num()*(1.-t)+dest.idx(i).num()*t));};
        const auto card=pm_catalog::f_actual_card(Args{f.idx(0),deck,get(get(get(view,"map"),"environment"),"night",V(false))});
        callm(r,SY("seed_packet"),Args({f.idx(0),box(at(0),at(1),at(2),at(3))},
              {{SY("label"),V(false)},{SY("display_card"),card}}));
    }
}
void timer(const V& r,const V& view,const V& x,const V& y,const V& w,const V& h){
    if(get(view,"draft_stage")=="complete"||get(view,"deadline").is_none())return;
    const int left=int(x.num())+132,width=int(w.num())-294;
    const int seconds=std::max(0,int(get(view,"deadline").num()));
    const auto color=seconds<=5?V::tuple({V(255),V(116),V(88)}):pm_menu_view::GOLD;
    pm_menu_view::f__center(Args{r,V(std::to_string(seconds)+" 秒"),box(left,int(y.num()),width,int(h.num())),V(18),color});
}
} // namespace pvz::pvp84
