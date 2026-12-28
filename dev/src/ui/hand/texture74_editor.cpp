#include "ui/hand/texture74_internal.h"
#include "core/fsutil.h"
#include <SDL_image.h>
#include <algorithm>
#include <cmath>
#include <sstream>
#include <iomanip>
#include <fstream>
namespace pvz::texture74 {
namespace {
std::string filename(std::string value){for(char& c:value)if(static_cast<unsigned char>(c)<32||std::string("<>:\"/\\|?*").find(c)!=std::string::npos)c='_';while(!value.empty()&&(value.back()==' '||value.back()=='.'))value.pop_back();if(value.empty())value="材质包";return value;}
V tuple(int x,int y){return V::tuple({V(x),V(y)});}V rect(SDL_Rect r){return V::tuple({V(r.x),V(r.y),V(r.w),V(r.h)});}
V command(const std::string& op,const V& value=V::none()){return V::tuple({V("texture74"),V(op),value});}
void text(const V& r,const std::string& value,int x,int y,int size=16,SDL_Color color={244,229,193,255},int max=0){Args a{V(value),tuple(x,y),V::tuple({V(color.r),V(color.g),V(color.b)}),V(size)};if(max)a.kw.emplace_back(Sym("max_width"),V(max));callm(r,Sym("text"),a);}
void button(const V& r,const std::string& label,SDL_Rect box,const std::string& op,const V& value=V::none(),bool selected=false,int size=15){callm(r,Sym("button"),Args({V(label),rect(box),command(op,value)},{{Sym("size"),V(size)},{Sym("selected"),V(selected)}}));}
void fill(SDL_Surface* target,SDL_Rect box,SDL_Color color){SDL_FillRect(target,&box,SDL_MapRGBA(target->format,color.r,color.g,color.b,color.a));}
void border(SDL_Surface* target,SDL_Rect box,SDL_Color c,int width=1){fill(target,{box.x,box.y,box.w,width},c);fill(target,{box.x,box.y+box.h-width,box.w,width},c);fill(target,{box.x,box.y,width,box.h},c);fill(target,{box.x+box.w-width,box.y,width,box.h},c);}
bool inside(SDL_Rect r,int x,int y){return x>=r.x&&y>=r.y&&x<r.x+r.w&&y<r.y+r.h;}
std::pair<int,int> pixel(int x,int y){const auto& s=state();return {int(std::floor((x-s.image_rect.x)/s.zoom)),int(std::floor((y-s.image_rect.y)/s.zoom))};}
void checkers(SDL_Surface* target,SDL_Rect r,int step=12){SDL_Rect old;SDL_GetClipRect(target,&old);SDL_SetClipRect(target,&r);for(int y=r.y;y<r.y+r.h;y+=step)for(int x=r.x;x<r.x+r.w;x+=step){bool light=((x-r.x)/step+(y-r.y)/step)%2;fill(target,{x,y,step,step},light?SDL_Color{91,96,104,255}:SDL_Color{65,71,79,255});}SDL_SetClipRect(target,&old);}
void thumbnail(SDL_Surface* target,const Resource& resource,SDL_Rect dest){
 static std::map<std::string,V> cache;static uint64_t rev=0;if(rev!=revision()){cache.clear();rev=revision();}V image;
 auto key=resource.key+":"+std::to_string(dest.w)+":"+std::to_string(dest.h);auto it=cache.find(key);
 if(it!=cache.end())image=it->second;else try{V raw=artwork(resource.key);if(raw.is_none())raw=original(resource);auto* src=pg::surf(raw);int w=src->w(),h=src->h();SDL_Rect region{0,0,w,h};if(h>=w*3&&h%w==0)region.h=w;const double z=std::min(double(dest.w)/region.w,double(dest.h)/region.h);int tw=std::max(1,int(region.w*z)),th=std::max(1,int(region.h*z));image=pg::new_surface(tw,th,true);SDL_Rect d{0,0,tw,th};SDL_BlitScaled(src->s,&region,pg::surf(image)->s,&d);if(cache.size()>256)cache.clear();cache[key]=image;}catch(const std::exception&){return;}
 auto* im=pg::surf(image);SDL_Rect box{dest.x+(dest.w-im->w())/2,dest.y+(dest.h-im->h())/2,im->w(),im->h()};SDL_BlitSurface(im->s,nullptr,target,&box);
}
void change(){state().dirty=true;state().local_enabled=true;}
void sethex(){auto& s=state();std::ostringstream o;o<<std::hex<<std::setfill('0')<<std::setw(8)<<s.color;s.hex_input=o.str();}
std::vector<const Resource*> filtered(){auto& s=state();std::vector<const Resource*> out;for(const auto& r:s.resources){
 if(s.filter=="已修改"&&!s.document["entries"].contains(r.key))continue;
 if(s.filter=="闯关模式"&&!r.campaign)continue;
 if(s.filter=="弹幕"&&!r.projectile)continue;
 if(s.filter=="场景"&&r.category!="场景")continue;
 if(s.filter=="界面"&&r.scope!="ui")continue;
 if(!s.card_filter.empty()&&std::find(r.cards.begin(),r.cards.end(),s.card_filter)==r.cards.end())continue;
 if(!s.hero_filter.empty()&&std::find(r.heroes.begin(),r.heroes.end(),s.hero_filter)==r.heroes.end())continue;
 if(!s.query.empty()&&r.name.find(s.query)==std::string::npos&&r.key.find(s.query)==std::string::npos)continue;out.push_back(&r);}return out;}
void select_all(){auto& s=state();s.selection={0,0,s.canvas.w,s.canvas.h};}
void copy_selection(bool cut){auto& s=state();if(s.selection.w<=0)select_all();auto r=s.selection;s.clip_w=r.w;s.clip_h=r.h;s.clipboard.resize(size_t(r.w)*r.h);auto& p=s.canvas.layers.at(s.canvas.selected).pixels;if(cut)s.canvas.checkpoint();for(int y=0;y<r.h;++y)for(int x=0;x<r.w;++x){auto at=size_t(y+r.y)*s.canvas.w+x+r.x;s.clipboard[size_t(y)*r.w+x]=p[at];if(cut)p[at]=0;}if(cut)change();set_notice(cut?"选区已剪切":"选区已复制");}
void paste(){auto& s=state();if(s.clipboard.empty())return;s.canvas.checkpoint();auto& p=s.canvas.layers.at(s.canvas.selected).pixels;int ox=s.selection.w?s.selection.x:(s.canvas.w-s.clip_w)/2,oy=s.selection.h?s.selection.y:(s.canvas.h-s.clip_h)/2;for(int y=0;y<s.clip_h;++y)for(int x=0;x<s.clip_w;++x){int xx=x+ox,yy=y+oy;if(xx>=0&&yy>=0&&xx<s.canvas.w&&yy<s.canvas.h)p[size_t(yy)*s.canvas.w+xx]=s.clipboard[size_t(y)*s.clip_w+x];}change();}
void erase_selection(){auto& s=state();if(!s.selection.w)select_all();s.canvas.checkpoint();for(int y=s.selection.y;y<s.selection.y+s.selection.h;++y)for(int x=s.selection.x;x<s.selection.x+s.selection.w;++x)s.canvas.layers.at(s.canvas.selected).pixels[size_t(y)*s.canvas.w+x]=0;change();}
void transform_layer(const std::string& op){auto& s=state();auto& c=s.canvas;c.checkpoint();auto before=c.layers.at(c.selected).pixels;auto& p=c.layers.at(c.selected).pixels;
 for(int y=0;y<c.h;++y)for(int x=0;x<c.w;++x){int xx=x,yy=y;if(op=="flip_h")xx=c.w-1-x;else if(op=="flip_v")yy=c.h-1-y;else{xx=y+(c.w-c.h)/2;yy=c.h-1-x+(c.w-c.h)/2;}p[size_t(y)*c.w+x]=xx>=0&&yy>=0&&xx<c.w&&yy<c.h?before[size_t(yy)*c.w+xx]:0;}change();}
void zoom_at(int x,int y,double factor){auto& s=state();auto old=s.zoom;auto next=std::clamp(old*factor,.05,64.);s.panx=(s.panx+x-s.viewport.x-s.viewport.w*.5)*(next/old)-(x-s.viewport.x-s.viewport.w*.5);s.pany=(s.pany+y-s.viewport.y-s.viewport.h*.5)*(next/old)-(y-s.viewport.y-s.viewport.h*.5);s.zoom=next;}
void apply_slider(int x){auto& s=state();int channel=s.active_slider;if(channel<0||channel>=4||s.sliders.size()<4)return;auto r=s.sliders[channel];int value=std::clamp(255*(x-r.x)/std::max(1,r.w),0,255);int shift=24-channel*8;s.color=(s.color&~(0xffu<<shift))|(uint32_t(value)<<shift);sethex();}
void canvas_down(int x,int y,int button){auto& s=state();if(!inside(s.viewport,x,y))return;if(s.tool=="hand"||s.space_down||button==2){s.panning=true;s.pan_mouse_x=x;s.pan_mouse_y=y;return;}
 auto [px,py]=pixel(x,y);if(px<0||py<0||px>=s.canvas.w||py>=s.canvas.h)return;s.sx=s.lastx=px;s.sy=s.lasty=py;
 if(s.tool=="picker"||(SDL_GetModState()&KMOD_ALT)){s.color=s.canvas.flatten()[size_t(py)*s.canvas.w+px];sethex();return;}
 if(s.tool=="select"){s.dragging=true;s.selection={px,py,1,1};return;}
 if(s.tool=="move"){if(!s.selection.w)select_all();copy_selection(false);s.canvas.checkpoint();auto& p=s.canvas.layers.at(s.canvas.selected).pixels;for(int yy=s.selection.y;yy<s.selection.y+s.selection.h;++yy)for(int xx=s.selection.x;xx<s.selection.x+s.selection.w;++xx)p[size_t(yy)*s.canvas.w+xx]=0;s.preview=p;s.dragging=true;return;}
 s.canvas.checkpoint();s.dragging=true;s.erasing=s.tool=="eraser"||button==3;s.preview=s.canvas.layers.at(s.canvas.selected).pixels;
 if(s.tool=="fill"){s.canvas.fill(px,py,s.color);s.dragging=false;change();}else if(s.tool=="pencil"||s.erasing){s.canvas.dot(px,py,s.brush,s.color,s.erasing);change();}
}
void canvas_motion(int x,int y){auto& s=state();if(s.active_slider>=0){apply_slider(x);return;}if(s.panning){s.panx+=x-s.pan_mouse_x;s.pany+=y-s.pan_mouse_y;s.pan_mouse_x=x;s.pan_mouse_y=y;return;}if(!s.dragging)return;auto [px,py]=pixel(x,y);px=std::clamp(px,0,s.canvas.w-1);py=std::clamp(py,0,s.canvas.h-1);
 if(s.tool=="select"){s.selection={std::min(px,s.sx),std::min(py,s.sy),std::abs(px-s.sx)+1,std::abs(py-s.sy)+1};return;}
 if(s.tool=="move"){auto& p=s.canvas.layers.at(s.canvas.selected).pixels;p=s.preview;int ox=s.selection.x+px-s.sx,oy=s.selection.y+py-s.sy;for(int yy=0;yy<s.clip_h;++yy)for(int xx=0;xx<s.clip_w;++xx){int dx=ox+xx,dy=oy+yy;if(dx>=0&&dy>=0&&dx<s.canvas.w&&dy<s.canvas.h)p[size_t(dy)*s.canvas.w+dx]=s.clipboard[size_t(yy)*s.clip_w+xx];}s.lastx=px;s.lasty=py;change();return;}
 if(s.tool=="pencil"||s.erasing)s.canvas.line(s.lastx,s.lasty,px,py,s.brush,s.color,s.erasing);
 else {s.canvas.layers.at(s.canvas.selected).pixels=s.preview;if(s.tool=="line")s.canvas.line(s.sx,s.sy,px,py,s.brush,s.color);else s.canvas.shape(s.sx,s.sy,px,py,s.brush,s.color,s.tool=="ellipse",s.solid);}s.lastx=px;s.lasty=py;change();
}
void end_stroke(){auto& s=state();if(s.tool=="move"&&s.dragging){s.selection.x=std::clamp(s.selection.x+s.lastx-s.sx,0,s.canvas.w-s.selection.w);s.selection.y=std::clamp(s.selection.y+s.lasty-s.sy,0,s.canvas.h-s.selection.h);}s.dragging=false;s.panning=false;s.active_slider=-1;s.preview.clear();}
void block_controls(const V& r,int w,int h,const std::string& op="none"){callm(getattr(r,Sym("controls")),Sym("append"),Args{V::tuple({pg::make_rect(0,0,w,h),command(op)})});}
bool can_room_pick(const V& app){V st=getattr(app,Sym("state")),view=getattr(app,Sym("view"));const auto mode=getattr(app,Sym("mode"),V::none());return py::m_get(st,V("screen"))==V("room")&&py::m_get(view,V("phase"))==V("config")&&(mode==V("host")||mode==V("local"));}
void draw_pack_choices(const V& r,SDL_Surface* target,int w,int h,bool room){auto& s=state();if(room)block_controls(r,w,h,"room_close");SDL_Rect panel{w-400,room?std::max(16,h-466):65,380,std::min(h-100,420)};fill(target,panel,{35,35,47,255});border(target,panel,{181,143,82,255});text(r,room?"切换房间材质（房主共享）":"已保存的材质包",panel.x+14,panel.y+12,16);int top=43;if(room){button(r,"原版材质",{panel.x+12,panel.y+top,356,33},"room_default");top+=40;}const int per=std::max(1,(panel.h-top-45)/40),count=int(s.pack_choices.size());s.card_page=std::clamp(s.card_page,0,std::max(0,(count-1)/per));for(int n=0;n<per&&s.card_page*per+n<count;++n){const auto& item=s.pack_choices[s.card_page*per+n];button(r,item["name"],{panel.x+12,panel.y+top+n*40,room?356:272,33},room?"room_load":"load_pack",V(item["file"].get<std::string>()));if(!room)button(r,"删除",{panel.x+292,panel.y+top+n*40,76,33},"delete_pack",V(item["file"].get<std::string>()));}if(!count)text(r,"尚无已保存的材质包",panel.x+20,panel.y+top+6);button(r,"上一页",{panel.x+12,panel.y+panel.h-36,92,28},"pack_page",V(-1),false,13);button(r,"下一页",{panel.x+112,panel.y+panel.h-36,92,28},"pack_page",V(1),false,13);text(r,std::to_string(s.card_page+1)+" / "+std::to_string(std::max(1,(count+per-1)/per)),panel.x+226,panel.y+panel.h-28,13);}
void draw_pending(const V& r,SDL_Surface* target,int w,int h){auto& s=state();if(s.pending_op.empty())return;block_controls(r,w,h);const bool deleting=s.pending_op=="delete_pack";const int width=std::min(560,w-32);SDL_Rect box{(w-width)/2,(h-190)/2,width,190};fill(target,box,{35,35,47,255});border(target,box,{230,187,91,255},2);text(r,deleting?"确认删除这个材质包？":"当前材质包有未保存的修改",box.x+20,box.y+20,21);text(r,deleting?"删除后无法恢复；正在使用的包将切回原版。":"保存会覆盖当前包；改名不会创建新副本。",box.x+20,box.y+64,15,{234,226,203,255},width-40);int bw=(width-64)/3;if(!deleting)button(r,"保存并继续",{box.x+16,box.y+126,bw,40},"pending_save");button(r,deleting?"确认删除":"放弃修改",{box.x+32+bw,box.y+126,bw,40},"pending_discard");button(r,"取消",{box.x+48+bw*2,box.y+126,bw,40},"pending_cancel");}
void draw_library(const V& app,const V& r,SDL_Surface* target,int w,int h){auto& s=state();callm(r,Sym("start"),Args{V("材质工坊"),V(s.document.value("name",std::string("我的材质包"))+(has_unsaved()?" · 未保存":" · 已保存")+" · "+std::to_string(s.document["entries"].size())+" 项替换 · "+std::to_string(s.resources.size())+" 项绘画资源")});
 button(r,"返回",{w-100,18,78,38},"home");button(r,"材质包",{w-202,18,92,38},"packs",V::none(),s.show_packs);button(r,"导入包",{w-304,18,92,38},"import_pack");button(r,"导出包",{w-406,18,92,38},"export");button(r,"保存启用",{w-518,18,102,38},"save");
 button(r,"新建",{20,90,76,34},"new");button(r,"改名",{104,90,76,34},"rename");button(r,"原版材质",{188,90,108,34},"default");
 SDL_Rect search{310,90,std::max(180,w-332),34};fill(target,search,{34,37,43,255});border(target,search,s.focus=="query"?SDL_Color{255,205,93,255}:SDL_Color{112,113,127,255});text(r,(s.focus=="name"?"包名：":s.focus=="hex"?"颜色：":"搜索：")+(s.focus=="name"?s.document["name"].get<std::string>():s.query)+(s.focus.empty()?"":"|"),search.x+10,search.y+7,16,{234,226,203,255},search.w-20);
 callm(getattr(r,Sym("controls")),Sym("append"),Args{V::tuple({pg::make_rect(search.x,search.y,search.w,search.h),command("focus",V("query"))})});
 const int tabw=std::min(104,(w-32)/8);int tx=16;for(const auto* tab:{"卡牌","英雄","弹幕","全部","已修改","场景","界面","闯关模式"}){button(r,tab,{tx,134,tabw-4,32},"filter",V(tab),s.filter==tab);tx+=tabw;}
 if(!s.card_filter.empty()||!s.hero_filter.empty()){std::string title="卡牌："+s.card_filter;for(const auto& hero:s.heroes)if(hero["id"].get<std::string>()==s.hero_filter)title="英雄："+hero["name"].get<std::string>();text(r,title,20,174,15);button(r,"取消筛选",{w-126,171,104,28},"filter",V(s.hero_filter.empty()?"卡牌":"英雄"),false,13);}
 const int top=205,cols=std::max(2,(w-40)/235),cw=(w-40)/cols,rows=std::max(1,(h-top-72)/86),per=cols*rows;int count=0;
 if(s.filter=="卡牌"||s.filter=="英雄"){const bool heroes=s.filter=="英雄";std::vector<J> cards;for(const auto& c:(heroes?s.heroes:s.cards))if(s.query.empty()||c["name"].get<std::string>().find(s.query)!=std::string::npos||c["id"].get<std::string>().find(s.query)!=std::string::npos)cards.push_back(c);count=cards.size();s.page=std::clamp(s.page,0,std::max(0,(count-1)/per));
  for(int i=0;i<per&&s.page*per+i<count;++i){const auto& c=cards[s.page*per+i];SDL_Rect box{20+(i%cols)*cw,top+(i/cols)*86,cw-10,76};button(r,"",box,heroes?"hero":"card",V(c["id"].get<std::string>()));const Resource* icon=nullptr;for(const auto& a:s.resources)if(a.name==(heroes?c["asset"]:c["name"]).get<std::string>()&&a.scope=="world"){icon=&a;break;}if(!icon)for(const auto& a:s.resources)if(a.key=="icon:"+c["asset"].get<std::string>()){icon=&a;break;}if(icon)thumbnail(target,*icon,{box.x+8,box.y+7,58,60});text(r,c["name"],box.x+73,box.y+12,16,{245,231,194,255},box.w-80);text(r,heroes?"完整英雄 / 状态贴图":c["side"]=="plant"?"植物 · 绘制本体 / 部件":"僵尸 · 绘制本体 / 部件",box.x+73,box.y+43,12,{191,185,166,255},box.w-80);}
 }else{const auto all=filtered();count=all.size();s.page=std::clamp(s.page,0,std::max(0,(count-1)/per));for(int i=0;i<per&&s.page*per+i<count;++i){const auto& a=*all[s.page*per+i];SDL_Rect box{20+(i%cols)*cw,top+(i/cols)*86,cw-10,76};button(r,"",box,"edit",V(a.key),s.document["entries"].contains(a.key));thumbnail(target,a,{box.x+7,box.y+7,58,60});text(r,a.name,box.x+72,box.y+9,15,{245,231,194,255},box.w-80);text(r,std::to_string(a.w)+" × "+std::to_string(a.h)+" · "+a.scope,box.x+72,box.y+39,12,{197,190,171,255},box.w-80);}}
 button(r,"上一页",{20,h-62,90,32},"page",V(-1));button(r,"下一页",{120,h-62,90,32},"page",V(1));text(r,std::to_string(s.page+1)+" / "+std::to_string(std::max(1,(count+per-1)/per))+" 页 · "+std::to_string(count)+" 项",225,h-54,14);text(r,s.notice,20,h-23,13,{243,208,121,255},w-40);
 if(s.show_packs)draw_pack_choices(r,target,w,h,false);

}
void draw_editor(const V& app,const V& r,SDL_Surface* target,int w,int h){auto& s=state();auto& c=s.canvas;const auto* res=resource(s.selected_key);callm(r,Sym("start"),Args{V(res?res->name:"绘制材质"),V(std::to_string(c.w)+" × "+std::to_string(c.h)+" · "+(has_unsaved()?"未保存":"已保存")+" · "+s.document["name"].get<std::string>())});
 button(r,s.card_filter.empty()&&s.hero_filter.empty()?"资源库":"相关部件",{w-318,18,90,38},"library");button(r,"保存启用",{w-216,18,100,38},"save");button(r,"导出包",{w-104,18,84,38},"export");
 int y=110;for(const auto& pair:std::vector<std::pair<std::string,std::string>>{{"铅笔","pencil"},{"橡皮","eraser"},{"填充","fill"},{"取色","picker"},{"直线","line"},{"矩形","rect"},{"椭圆","ellipse"},{"平移","hand"},{"选区","select"},{"移动选区","move"}}){int i=(y-110)/36;button(r,pair.first,{16+(i%2)*74,110+(i/2)*38,70,32},"tool",V(pair.second),s.tool==pair.second,14);y+=36;}
 button(r,"撤销",{16,306,70,32},"undo");button(r,"重做",{90,306,70,32},"redo");
 button(r,"笔尖 −",{16,348,70,30},"brush",V(-1));button(r,"笔尖 +",{90,348,70,30},"brush",V(1));text(r,"画笔 "+std::to_string(s.brush)+" px",22,387,14);
 button(r,s.solid?"形状：实心":"形状：空心",{16,416,144,30},"solid",V::none(),s.solid,14);button(r,s.grid?"像素网格：开":"像素网格：关",{16,453,144,30},"grid",V::none(),s.grid,13);
 button(r,"导入图片",{16,497,92,32},"import_image",V::none(),false,14);button(r,"适配",{112,497,48,32},"import_mode",V::none(),false,12);button(r,"原图",{16,536,70,32},"original");button(r,"清空",{90,536,70,32},"clear");button(r,"导出 PNG",{16,575,144,32},"export_png");
 const int rx=w-204;fill(target,{rx-8,106,196,h-170},{38,39,48,255});text(r,"颜色 · RGBA",rx,114,15);SDL_Rect color{rx,142,176,30};checkers(target,color,8);V swatch=surface(1,1,{s.color});SDL_BlitScaled(pg::surf(swatch)->s,nullptr,target,&color);
 button(r,"#"+s.hex_input,{rx,181,176,30},"focus",V("hex"),s.focus=="hex",14);
 static const uint32_t palette[]={0x15151fff,0xffffffff,0xb4b4b4ff,0x805a42ff,0xf15b5bff,0xffb24dff,0xffe875ff,0x91cc56ff,0x39a65aff,0x54c9c4ff,0x4e9fe5ff,0x5d67b5ff,0x9d70c7ff,0xe18bcbff,0x7b4858ff,0x00000000};
 for(int i=0;i<16;++i){SDL_Rect p{rx+(i%8)*22,220+(i/8)*24,19,19};checkers(target,p,5);V im=surface(1,1,{palette[i]});SDL_BlitScaled(pg::surf(im)->s,nullptr,target,&p);border(target,p,{160,160,161,255});callm(getattr(r,Sym("controls")),Sym("append"),Args{V::tuple({pg::make_rect(p.x,p.y,p.w,p.h),command("color",V(double(palette[i])))})});}
 s.sliders.clear();for(int i=0;i<4;++i){int value=(s.color>>(24-i*8))&255;int yy=278+i*26;text(r,std::string(1,"RGBA"[i]),rx,yy,13);SDL_Rect slider{rx+22,yy+5,117,12};fill(target,slider,{88,91,102,255});fill(target,{slider.x,slider.y,slider.w*value/255,slider.h},i==0?SDL_Color{209,86,86,255}:i==1?SDL_Color{99,186,105,255}:i==2?SDL_Color{91,137,211,255}:SDL_Color{190,190,199,255});text(r,std::to_string(value),rx+144,yy,12);s.sliders.push_back(slider);}
 text(r,"图层（最多 8 层）",rx,392,14);button(r,"+",{rx,418,34,28},"add_layer");button(r,"−",{rx+37,418,34,28},"remove_layer");button(r,"↑",{rx+74,418,30,28},"layer_up");button(r,"↓",{rx+107,418,30,28},"layer_down");button(r,"合并",{rx+140,418,38,28},"merge",V::none(),false,12);
 const int visible=std::max(1,(h-545)/29);int start=std::clamp(c.selected-visible+1,0,std::max(0,int(c.layers.size())-visible));for(int i=start;i<int(c.layers.size())&&i<start+visible;++i){int yy=453+(i-start)*29;const auto& l=c.layers[i];button(r,l.visible?"●":"○",{rx,yy,28,26},"visibility",V(i),l.visible,13);button(r,l.name+" "+std::to_string(l.opacity*100/255)+"%",{rx+32,yy,144,26},"layer",V(i),c.selected==i,12);}
 int ly=h-78;button(r,"层透明 −",{rx,ly,84,28},"layer_alpha",V(-32),false,12);button(r,"层透明 +",{rx+90,ly,86,28},"layer_alpha",V(32),false,12);
 s.viewport={178,111,std::max(60,w-400),std::max(60,h-200)};if(s.fit_pending){fit_canvas();s.fit_pending=false;}fill(target,s.viewport,{31,34,40,255});s.image_rect={int(s.viewport.x+s.viewport.w*.5+s.panx-c.w*s.zoom*.5),int(s.viewport.y+s.viewport.h*.5+s.pany-c.h*s.zoom*.5),std::max(1,int(c.w*s.zoom)),std::max(1,int(c.h*s.zoom))};
 SDL_Rect old;SDL_GetClipRect(target,&old);SDL_SetClipRect(target,&s.viewport);checkers(target,s.image_rect,std::max(4,int(s.zoom*2)));V image=surface(c.w,c.h,c.flatten());SDL_Rect dest=s.image_rect;SDL_BlitScaled(pg::surf(image)->s,nullptr,target,&dest);
 if(s.grid&&s.zoom>=6.){for(int x=0;x<=c.w;++x)fill(target,{int(s.image_rect.x+x*s.zoom),s.image_rect.y,1,s.image_rect.h},{76,80,86,255});for(int yy=0;yy<=c.h;++yy)fill(target,{s.image_rect.x,int(s.image_rect.y+yy*s.zoom),s.image_rect.w,1},{76,80,86,255});}
 if(s.selection.w){SDL_Rect box{int(s.image_rect.x+s.selection.x*s.zoom),int(s.image_rect.y+s.selection.y*s.zoom),int(s.selection.w*s.zoom),int(s.selection.h*s.zoom)};border(target,box,{255,217,101,255},2);}SDL_SetClipRect(target,&old);border(target,s.viewport,{128,117,98,255});
 int bx=178,by=h-77;for(const auto& p:std::vector<std::pair<std::string,std::string>>{{"−","zoom_out"},{"+","zoom_in"},{"适应","fit"},{"水平翻转","flip_h"},{"垂直翻转","flip_v"},{"旋转","rotate"},{"复制","copy"},{"粘贴","paste"}}){int bw=p.first=="−"||p.first=="+"?32:p.first.size()>6?80:52;button(r,p.first,{bx,by,bw,29},p.second,V::none(),false,12);bx+=bw+5;}
 text(r,std::to_string(int(s.zoom*100))+"% · 滚轮缩放 / 空格或中键平移 / Alt 取色 / Ctrl+Z 撤销",178,h-39,12,{63,45,29,255},w-400);text(r,s.notice,18,h-20,12,{63,45,29,255},w-36);
}
}
bool action(const V& app,const V& input){if(!input.has()||input.is_none()||!input.len())return false;const auto tag=py_str(input.idx(0));if(tag!="texture74"&&tag!="texture74_open")return false;auto& s=state();initialize(app);V statev=getattr(app,Sym("state"));
 try{if(tag=="texture74_open"){if(!getattr(app,Sym("transport"),V::none()).is_none()){callm(app,Sym("message"),Args{V("请先离开联机房间再编辑材质包")});return true;}wr(statev,V("screen"))=V("texture_library");wr(statev,V("focus"))=V::none();s.page=0;return true;}
 std::string op=py_str(input.idx(1));V arg=input.len()>2?input.idx(2):V::none();auto& c=s.canvas;bool resolved=false;
 if(op=="pending_cancel"){s.pending_op.clear();s.pending_path.clear();return true;}
 if(op=="pending_save"||op=="pending_discard"){if(s.pending_op.empty())return true;if(op=="pending_save")save_current();else if(s.pending_op!="delete_pack")discard_changes();op=s.pending_op;arg=V(s.pending_path);s.pending_op.clear();s.pending_path.clear();resolved=true;}
 else if(!s.pending_op.empty())return true;
 if(op=="room_close"){s.room_picker=false;return true;}
 if(op=="room_packs"||op=="room_load"||op=="room_default"){if(!can_room_pick(app))return true;select_connection(app);if(op=="room_packs"){s.room_picker=!s.room_picker;s.card_page=0;refresh_pack_choices();return true;}if(op=="room_load")load_saved_pack(u8p(py_str(arg)));else{s.local_enabled=false;save_file(s.root/"selection.json",{{"active",s.active_local_id},{"enabled",false}});activate_local();}s.room_picker=false;callm(app,Sym("message"),Args{V("已切换材质："+s.active_name)});return true;}
 if((op=="home"||op=="new"||op=="load_pack"||op=="import_file")&&has_unsaved()&&!resolved){s.pending_op=op;s.pending_path=arg.is_none()?"":py_str(arg);s.focus.clear();SDL_StopTextInput();return true;}
 if(op=="home"||op=="library"){commit_canvas();wr(statev,V("screen"))=V(op=="home"?"home":"texture_library");s.focus.clear();SDL_StopTextInput();return true;}
 if(op=="save"){save_current();if(s.show_packs)refresh_pack_choices();return true;}if(op=="new"){new_pack();s.page=0;return true;}
 if(op=="focus"||op=="rename"){s.focus=op=="rename"?"name":py_str(arg);SDL_StartTextInput();return true;}
 if(op=="packs"){s.show_packs=!s.show_packs;s.card_page=0;if(s.show_packs)refresh_pack_choices();return true;}
 if(op=="pack_page"){s.card_page=std::max(0,s.card_page+int(arg.num()));return true;}
 if(op=="load_pack"){load_saved_pack(u8p(py_str(arg)));s.show_packs=false;return true;}
 if(op=="import_file"){import_pack(u8p(py_str(arg)));return true;}
 if(op=="delete_pack"){if(!resolved){s.pending_op=op;s.pending_path=py_str(arg);s.focus.clear();SDL_StopTextInput();return true;}delete_saved_pack(u8p(py_str(arg)));return true;}
 if(op=="default"){commit_canvas();s.local_enabled=false;activate_local();save_file(s.root/"selection.json",{{"active",s.active_local_id},{"enabled",false}});set_notice("当前使用原版材质；草稿仍需手动保存");return true;}
 if(op=="import_pack"||op=="import_image"){auto path=choose_file(false,"",op=="import_pack");if(!path.empty())choose_import(u8p(path));return true;}
 if(op=="import_mode"){s.import_mode=(s.import_mode+1)%3;set_notice(s.import_mode==0?"导入适配：等比居中，透明补边":s.import_mode==1?"导入适配：拉伸到画布尺寸":"导入适配：原尺寸居中裁切");return true;}
 if(op=="export_png"){auto suggested=s.root/"exports"/u8p(filename(resource(s.selected_key)->name)+".png");auto chosen=choose_file(true,p8(suggested),false);if(!chosen.empty()){const auto bytes=png_encode(surface(c.w,c.h,c.flatten()));std::ofstream file(u8p(chosen),std::ios::binary);file.write(bytes.data(),bytes.size());file.close();if(!file)throw std::runtime_error("PNG 写入失败");android_export(u8p(chosen));set_notice("PNG 已导出："+chosen);}return true;}
 if(op=="export"){commit_canvas();auto suggested=s.root/"exports"/u8p(filename(s.document["name"].get<std::string>())+".pvptex");auto path=choose_file(true,p8(suggested),true);if(!path.empty()){export_pack(u8p(path));android_export(u8p(path));set_notice("已导出："+path);}return true;}
 if(op=="filter"){s.filter=py_str(arg);s.card_filter.clear();s.hero_filter.clear();s.page=0;return true;}if(op=="page"){s.page=std::max(0,s.page+int(arg.num()));return true;}
 if(op=="hero"){s.hero_filter=py_str(arg);s.card_filter.clear();s.filter="资源";s.query.clear();s.page=0;for(const auto& hero:s.heroes)if(hero["id"].get<std::string>()==s.hero_filter){open_resource("world:"+hero["asset"].get<std::string>());wr(statev,V("screen"))=V("texture_editor");s.focus.clear();SDL_StopTextInput();break;}return true;}
 if(op=="card"){s.hero_filter.clear();s.card_filter=py_str(arg);s.filter="资源";s.query.clear();s.page=0;for(const auto& card:s.cards)if(card["id"].get<std::string>()==s.card_filter){const auto name=card["name"].get<std::string>(),asset=card["asset"].get<std::string>();const Resource* main=resource("world:"+name);if(!main)main=resource("world:"+asset);if(!main)main=resource("icon:"+asset);if(main){open_resource(main->key);wr(statev,V("screen"))=V("texture_editor");s.focus.clear();SDL_StopTextInput();}break;}return true;}
 if(op=="edit"){open_resource(py_str(arg));wr(statev,V("screen"))=V("texture_editor");s.focus.clear();SDL_StopTextInput();return true;}
 if(op=="tool"){end_stroke();s.tool=py_str(arg);return true;}if(op=="color"){s.color=uint32_t(arg.num());sethex();return true;}
 if(op=="undo"||op=="redo"){if(c.undo_step(op=="redo"))change();return true;}if(op=="brush"){s.brush=std::clamp(s.brush+int(arg.num()),1,64);return true;}
 if(op=="solid"){s.solid=!s.solid;return true;}if(op=="grid"){s.grid=!s.grid;return true;}if(op=="fit"){fit_canvas();return true;}
 if(op=="zoom_in"||op=="zoom_out"){zoom_at(s.viewport.x+s.viewport.w/2,s.viewport.y+s.viewport.h/2,op=="zoom_in"?1.25:.8);return true;}
 if(op=="copy"||op=="cut"){copy_selection(op=="cut");return true;}if(op=="paste"){paste();return true;}
 if(op=="flip_h"||op=="flip_v"||op=="rotate"){transform_layer(op);return true;}
 if(op=="clear"||op=="original"){c.checkpoint();c.layers.at(c.selected).pixels=op=="clear"?std::vector<uint32_t>(size_t(c.w)*c.h):pixels(original(*resource(s.selected_key)));change();return true;}
 if(op=="layer"){c.selected=std::clamp(int(arg.num()),0,int(c.layers.size())-1);return true;}
 if(op=="visibility"){c.checkpoint();auto& l=c.layers.at(int(arg.num()));l.visible=!l.visible;change();return true;}
 if(op=="add_layer"){if(c.layers.size()>=8){set_notice("最多 8 个图层");return true;}c.checkpoint();c.layers.push_back({"图层 "+std::to_string(c.layers.size()+1),true,255,std::vector<uint32_t>(size_t(c.w)*c.h)});c.selected=int(c.layers.size())-1;change();return true;}
 if(op=="remove_layer"){c.checkpoint();if(c.layers.size()==1)c.layers[0].pixels.assign(size_t(c.w)*c.h,0);else c.layers.erase(c.layers.begin()+c.selected);c.selected=std::min(c.selected,int(c.layers.size())-1);change();return true;}
 if(op=="layer_alpha"){c.checkpoint();auto& l=c.layers.at(c.selected);l.opacity=std::clamp(l.opacity+int(arg.num()),0,255);change();return true;}
 if(op=="layer_up"||op=="layer_down"){int next=c.selected+(op=="layer_up"?1:-1);if(next>=0&&next<int(c.layers.size())){c.checkpoint();std::swap(c.layers[next],c.layers[c.selected]);c.selected=next;change();}return true;}
 if(op=="merge"&&c.selected>0){c.checkpoint();Canvas temp;temp.w=c.w;temp.h=c.h;temp.layers={c.layers[c.selected-1],c.layers[c.selected]};c.layers[c.selected-1]={"合并图层",true,255,temp.flatten()};c.layers.erase(c.layers.begin()+c.selected);--c.selected;change();return true;}
 }catch(const std::exception& e){set_notice(std::string("操作未完成：")+e.what());}return true;
}
bool draw(const V& app){auto& s=state();V st=getattr(app,Sym("state"));auto screen=py_str(py::m_get(st,V("screen"),V("")));if(screen!="texture_library"&&screen!="texture_editor")return false;initialize(app);V r=getattr(app,Sym("renderer")),target=getattr(r,Sym("screen"));auto* im=pg::surf(target);if(screen=="texture_editor"&&s.canvas.w)draw_editor(app,r,im->s,im->w(),im->h());else draw_library(app,r,im->s,im->w(),im->h());draw_pending(r,im->s,im->w(),im->h());return true;}
void overlay(const V& app){auto& s=state();V st=getattr(app,Sym("state"));if(py::m_get(st,V("screen"))!=V("room"))return;
    // The material picker belongs to room configuration. The battle toolbar,
    // touch controls and BP footer need the full lower edge.
    const V view=getattr(app,Sym("view"),V::none());
    if(view.is_dict()){
        const auto phase=py::m_get(view,V("phase"));
        if(phase=="battle"||phase=="banning"||phase=="picking"){s.room_picker=false;return;}
    }
    V renderer=getattr(app,Sym("renderer"));auto* im=pg::surf(getattr(renderer,Sym("screen")));std::string label;
 if(getattr(app,Sym("mode"),V::none())==V("guest"))label=py_str(py::m_get(st,V("texture_pack_status"),V("正在同步房主材质")));
 else {int acked=int(std::count_if(s.acked.begin(),s.acked.end(),[&](const auto& e){return e.second==s.wire_hash;}));label="材质："+s.active_name+(acked?" · 已同步 "+std::to_string(acked)+" 位":s.offered.empty()?"":" · 共享中");}
 SDL_Rect box{std::max(0,im->w()-332),im->h()-38,322,34};if(can_room_pick(app))button(renderer,label+" ▼",box,"room_packs",V::none(),s.room_picker,13);else{s.room_picker=false;fill(im->s,box,{40,42,51,255});text(renderer,label,box.x+8,box.y+8,12,{230,217,181,255},box.w-16);}if(s.room_picker)draw_pack_choices(renderer,im->s,im->w(),im->h(),true);
}
bool sync_text_input(const V& app){auto& s=state();const auto screen=py_str(py::m_get(getattr(app,Sym("state")),V("screen"),V("")));if(screen!="texture_library"&&screen!="texture_editor")return false;const bool want=!s.focus.empty();if(want){if(!SDL_IsTextInputActive())SDL_StartTextInput();SDL_Rect caret{320,90,100,34};SDL_SetTextInputRect(&caret);}else if(SDL_IsTextInputActive())SDL_StopTextInput();setattr(app,Sym("_text_input_active"),V(want));return true;}
bool event(const V& app,const V& e){auto& s=state();const auto screen=py_str(py::m_get(getattr(app,Sym("state")),V("screen"),V("")));if(screen!="texture_library"&&screen!="texture_editor")return false;const int type=int(getattr(e,Sym("type")).num());const bool editor=screen=="texture_editor";
 try{if(!s.pending_op.empty()&&(type==SDL_KEYDOWN||type==SDL_TEXTINPUT)){if(type==SDL_KEYDOWN&&int(getattr(e,Sym("key")).num())==SDLK_ESCAPE){s.pending_op.clear();s.pending_path.clear();}return true;}if(type==SDL_TEXTINPUT){const std::string chars=py_str(getattr(e,Sym("text")));if(s.focus=="query"){if(s.query.size()+chars.size()<=120)s.query+=chars;s.page=0;}else if(s.focus=="name"){auto name=s.document["name"].get<std::string>();if(name.size()+chars.size()<=160){s.document["name"]=name+chars;s.unsaved=true;}}else if(s.focus=="hex"){for(char c:chars)if(std::isxdigit((unsigned char)c)&&s.hex_input.size()<8)s.hex_input+=c;if(s.hex_input.size()==6||s.hex_input.size()==8)s.color=uint32_t(std::stoul(s.hex_input,nullptr,16))<<(s.hex_input.size()==6?8:0)|(s.hex_input.size()==6?255:0);}return true;}
 if(type==SDL_KEYDOWN||type==SDL_KEYUP){int key=int(getattr(e,Sym("key")).num());if(key==SDLK_SPACE)s.space_down=type==SDL_KEYDOWN;if(type==SDL_KEYUP)return true;int mod=int(getattr(e,Sym("mod"),V(0)).num());bool ctrl=mod&KMOD_CTRL;
  if(!s.focus.empty()){if(key==SDLK_ESCAPE||key==SDLK_RETURN){if(s.focus=="name"&&s.document["name"].get<std::string>().empty())s.document["name"]="我的材质包";s.focus.clear();SDL_StopTextInput();sethex();}else if(key==SDLK_BACKSPACE){std::string t=s.focus=="name"?s.document["name"].get<std::string>():s.focus=="hex"?s.hex_input:s.query;if(!t.empty()){size_t n=t.size()-1;while(n&&((unsigned char)t[n]&0xc0)==0x80)--n;t.resize(n);}if(s.focus=="name"){s.document["name"]=t;s.unsaved=true;}else if(s.focus=="hex")s.hex_input=t;else{s.query=t;s.page=0;}}else if(ctrl&&key==SDLK_a){if(s.focus=="name"){s.document["name"]="";s.unsaved=true;}else if(s.focus=="hex")s.hex_input.clear();else s.query.clear();}return true;}
  if(key==SDLK_ESCAPE||key==1073742094){action(app,command(editor?"library":"home"));return true;}if(ctrl&&key==SDLK_f){s.focus="query";SDL_StartTextInput();return true;}
  if(editor){if(ctrl&&key==SDLK_z)action(app,command(mod&KMOD_SHIFT?"redo":"undo"));else if(ctrl&&key==SDLK_y)action(app,command("redo"));else if(ctrl&&key==SDLK_s)action(app,command("save"));else if(ctrl&&key==SDLK_a)select_all();else if(ctrl&&key==SDLK_c)copy_selection(false);else if(ctrl&&key==SDLK_x)copy_selection(true);else if(ctrl&&key==SDLK_v)paste();else if(key==SDLK_DELETE)erase_selection();else if(key==SDLK_b)s.tool="pencil";else if(key==SDLK_e)s.tool="eraser";else if(key==SDLK_g)s.tool="fill";else if(key==SDLK_i)s.tool="picker";else if(key==SDLK_h)s.tool="hand";else if(key==SDLK_LEFTBRACKET)s.brush=std::max(1,s.brush-1);else if(key==SDLK_RIGHTBRACKET)s.brush=std::min(64,s.brush+1);}return true;
 }
 if(type==SDL_DROPFILE){choose_import(u8p(py_str(getattr(e,Sym("file")))));return true;}
 int x=0,y=0;bool down=type==SDL_MOUSEBUTTONDOWN||type==SDL_FINGERDOWN,up=type==SDL_MOUSEBUTTONUP||type==SDL_FINGERUP,motion=type==SDL_MOUSEMOTION||type==SDL_FINGERMOTION;
 if(type==SDL_MOUSEWHEEL){if(editor){int mx,my;SDL_GetMouseState(&mx,&my);V p=callm(app,Sym("logical_pos"),Args{tuple(mx,my)});zoom_at(int(p.idx(0).num()),int(p.idx(1).num()),std::pow(1.2,getattr(e,Sym("y")).num()));}else{if(s.show_packs)s.card_page=std::max(0,s.card_page-int(getattr(e,Sym("y")).num()));else s.page=std::max(0,s.page-int(getattr(e,Sym("y")).num()));}return true;}
 if(!(down||up||motion))return false;if((type==SDL_MOUSEBUTTONDOWN||type==SDL_MOUSEBUTTONUP)&&getattr(e,Sym("button"),V(1)).num()>3)return true;
 if(type==SDL_FINGERDOWN||type==SDL_FINGERUP||type==SDL_FINGERMOTION){auto* im=pg::surf(getattr(app,Sym("surface")));x=int(getattr(e,Sym("x")).num()*im->w());y=int(getattr(e,Sym("y")).num()*im->h());}else{if(getattr(e,Sym("touch"),V(false)).truthy())return true;V p=getattr(e,Sym("pos"));x=int(p.idx(0).num());y=int(p.idx(1).num());}
 V logical=callm(app,Sym("logical_pos"),Args{tuple(x,y)});x=int(logical.idx(0).num());y=int(logical.idx(1).num());
 if(up){if(editor)canvas_motion(x,y);end_stroke();return true;}if(motion){if(editor)canvas_motion(x,y);return true;}
 if(editor)for(int i=0;i<int(s.sliders.size());++i){auto box=s.sliders[i];box.y-=6;box.h+=12;if(inside(box,x,y)){s.active_slider=i;apply_slider(x);return true;}}
 V hit=callm(getattr(app,Sym("renderer")),Sym("hit"),Args{tuple(x,y)});if(!hit.is_none()){action(app,hit);return true;}s.focus.clear();SDL_StopTextInput();if(editor)canvas_down(x,y,int(getattr(e,Sym("button"),V(1)).num()));return true;
 }catch(const std::exception& ex){end_stroke();set_notice(std::string("绘制操作失败：")+ex.what());return true;}
}
}
