#pragma once
#include "sim/pvp/pvprt.h"
#include <algorithm>
#include <chrono>

namespace pvz::rally79 {
inline V get(const V& d,const char* key){return d.is_dict()?py::m_get(d,V(key)):V::none();}
inline V state(const V& app){return getattr(app,SY("state"));}
inline V battle(const V& app){return get(getattr(app,SY("view")),"battle");}
inline void put(const V& dict,const char* key,const V& value){setitem(dict,V(key),value);}
inline bool enabled(const V& app){
    const auto s=state(app),view=getattr(app,SY("view"));
    return get(s,"active_side")==V("zombie")&&get(s,"screen")==V("room")&&get(view,"phase")==V("battle")&&
        get(battle(app),"dual_rally").truthy()&&!get(view,"spectating").truthy()&&!get(view,"paused").truthy()&&
        !get(s,"confirm_leave").truthy()&&!get(s,"leave_pending").truthy()&&py::in(V("zombie"),callm(app,SY("local_sides"),Args{}));
}
inline double now(){return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();}
inline V color(const V& s){return get(s,"flag_color")==V("blue")?V("blue"):V("red");}
inline constexpr double box_hold_seconds=.30;
inline bool held(const V& box){return now()-box.idx(2).num()>=box_hold_seconds;}
inline bool mouse_box(const V& s){const auto box=get(s,"flag_box");return box.truthy()&&!box.idx(4).truthy();}
inline V preview_seat(const V& b,const V& s,const V& owner){
    return get(b,"dual_rally").truthy()?(color(s)==V("blue")?V("zombie2"):V("zombie")):owner;
}
inline V selected_point(const V& b,const V& s){
    if(!get(b,"dual_rally").truthy())return get(b,"rally_point");
    return get(get(b,"rally_points"),color(s)==V("blue")?"zombie2":"zombie");
}
inline void clear(const V& s){put(s,"flag_selected",V::list());put(s,"flag_box",V::none());}
inline void reset(const V& s){clear(s);put(s,"flag_color",V("red"));put(s,"flag_drill",V::dict());}
inline void drill(const V& s,const V& key){
    auto d=get(s,"flag_drill");if(!d.is_dict()){d=V::dict();put(s,"flag_drill",d);}setitem(d,key,V(true));
}
inline void assign(const V& app,const V& ids,const V& group){
    if(ids.len()==0)return;
    const auto error=callm(app,SY("input"),Args({V("zombie"),V("rally_group")},{{SY("units"),ids},{SY("color"),group}}));
    if(!error.truthy())drill(state(app),group);
}
inline void change(const V& app){
    const auto s=state(app),next=color(s)==V("red")?V("blue"):V("red");
    put(s,"flag_color",next);const auto ids=get(s,"flag_selected");if(ids.is_list())assign(app,ids,next);
    callm(app,SY("message"),Args{next==V("red")?V("当前为红旗"):V("当前为蓝旗")});
}
inline bool begin(const V& app,const V& pos,int button,bool touch=false){
    if(!enabled(app))return false;
    const auto s=state(app),renderer=getattr(app,SY("renderer"));
    if(get(s,"flag_box").truthy()||get(s,"selected_card").truthy()||get(s,"rally").truthy()||get(s,"teleport").truthy()||
       get(s,"focus").truthy()||!callm(renderer,SY("hit"),Args{pos}).is_none()||callm(renderer,SY("world_point"),Args{pos}).is_none())return false;
    if(touch){const auto f=get(s,"touch_facing");double facing=f.is_none()?0.:f.num();
        if(!facing){const auto h=get(get(battle(app),"players"),"zombie");const auto dir=get(h,"facing");facing=dir.is_none()?-1.:dir.num();}
        button=facing<0?1:3;
    }
    put(s,"flag_box",V::list({pos,pos,V(now()),V(button),V(touch)}));return true;
}
inline void motion(const V& s,const V& pos){auto box=get(s,"flag_box");if(box.truthy())setitem(box,V(1),pos);}
inline V rect(const V& app,const V& a,const V& b){
    const double x=a.idx(0).num(),y=a.idx(1).num(),u=b.idx(0).num(),v=b.idx(1).num();
    return callm(getattr(app,SY("pg")),SY("Rect"),Args{V(std::min(x,u)),V(std::min(y,v)),V(std::abs(x-u)+1),V(std::abs(y-v)+1)});
}
inline bool finish(const V& app,const V& pos){
    const auto s=state(app),box=get(s,"flag_box");if(!box.truthy())return false;
    put(s,"flag_box",V::none());if(!enabled(app))return true;
    if(!held(box))return false;
    const auto region=rect(app,box.idx(0),pos),groups=get(battle(app),"rally_groups");
    const auto visuals=getattr(getattr(getattr(app,SY("renderer")),SY("world")),SY("last_visuals"));
    auto ids=V::list();if(groups.is_dict())for(const auto& [id,group]:py::items_vec(groups)){
        const auto bounds=py::m_get(visuals,id);if(!bounds.is_none()&&callm(region,SY("colliderect"),Args{bounds}).truthy())py::m_append(ids,id);
    }
    put(s,"flag_selected",ids);assign(app,ids,box.idx(3)==V(3)?V("command"):color(s));return true;
}
inline void overlay(const V& app){
    if(!enabled(app))return;
    const auto s=state(app),box=get(s,"flag_box"),ids=get(s,"flag_selected");
    if(!box.truthy()&&(!ids.is_list()||ids.len()==0))return;
    const auto renderer=getattr(app,SY("renderer")),screen=getattr(renderer,SY("screen")),draw=getattr(getattr(app,SY("pg")),SY("draw"));
    const auto ink=V::tuple({V(251),V(232),V(151)});
    if(box.truthy()&&held(box))callm(draw,SY("rect"),Args{screen,ink,rect(app,box.idx(0),box.idx(1)),V(2)});
    if(ids.is_list()){
        const auto visuals=getattr(getattr(renderer,SY("world")),SY("last_visuals"));
        for(size_t i=0;i<ids.len();++i){const auto r=py::m_get(visuals,ids.idx(i));if(!r.is_none())callm(draw,SY("rect"),Args{screen,ink,r,V(1)});}
    }
}
inline void badge(const V& world,const V& screen,const V& battle_view,const V& entity,const V& visual,double tile){
    auto groups=get(battle_view,"rally_groups");if(!groups.is_dict()||visual.is_none())return;
    const auto tag=py::m_get(groups,get(entity,"id"));if(tag.is_none())return;
    const auto x=getattr(visual,SY("right"))-V(3),y=getattr(visual,SY("top"))+V(4);
    if(tag!=V("command")){callm(world,SY("flag"),Args{screen,x,y,V(std::clamp(tile*.33,12.,22.)),tag==V("blue")?V("zombie2"):V("zombie")});return;}
    const auto draw=getattr(getattr(world,SY("pg")),SY("draw")),ink=V::tuple({V(253),V(231),V(134)});
    callm(draw,SY("rect"),Args{screen,V::tuple({V(57),V(46),V(33)}),V::tuple({x-V(2),y-V(12),V(11),V(13)})});
    const auto line=[&](int dx,int dy,int ex,int ey){callm(draw,SY("line"),Args{screen,ink,V::tuple({x+V(dx),y+V(dy)}),V::tuple({x+V(ex),y+V(ey)}),V(2)});};
    line(1,-10,1,-2);line(1,-10,6,-10);line(1,-6,5,-6);
}
}
