#pragma once
#include "sim/pvp/pvprt.h"

namespace pvz::pvp84 {
bool action(const V& app,const V& action);
void slider(const V& renderer,const V& state,const V& key,int x,int y,int width);
bool drag(const V& app,const V& capture,const V& pos,bool finish);
void options(const V& renderer,const V& state);
void close_frame(const V& renderer,const V& x,const V& y,const V& width,const V& height);
V nearest(V graves,const V& x,const V& y,const V& width);
V grave(const V& state,const V& hits);
void battle_bar(const V& renderer,const V& state,int right,int bottom);
void hand(const V& renderer,const V& view,const V& state);
bool dim(const V& player,const V& card);
void draft_start(V state,const V& view);
void draft_source(const V& state,const V& key,const V& rect);
bool flying(const V& state,const V& side,const V& seat,const V& key,const V& index,const V& slot,const V& deck);
void draft_finish(const V& renderer,V state,const V& view,const V& boxes);
void timer(const V& renderer,const V& view,const V& x,const V& y,const V& width,const V& height);
}
