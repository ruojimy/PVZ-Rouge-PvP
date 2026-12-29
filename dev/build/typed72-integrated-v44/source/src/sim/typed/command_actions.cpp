#include "sim/typed/command_actions.h"
#include "sim/typed/pvp75_content.h"
#include "core/pymath.h"
#include <algorithm>
#include <cmath>
#include <cstdio>

namespace pvz::typed72 {
namespace {
bool text(const Field<std::string>& value,std::string_view expected){return value.present()&&!value.is_null()&&value.get()==expected;}
std::string one_decimal(double value){char out[64];std::snprintf(out,sizeof(out),"%.1f",value);return out;}
bool published_solid(const TargetSight& map,Point point,double tile,double width){
    const auto row=std::floor(point.y/tile);if(row<0.)return false;if(row>=double(map.solid.size()))return true;
    const auto& cells=map.solid.at(size_t(row));if(cells.empty())throw std::logic_error("empty published command row");
    return cells.at(size_t(std::floor(py::mod(point.x,width)/tile))%cells.size())!=0;
}
}
bool NativeRoomCommands::secret(Seat seat,std::string_view key)const{
    const auto& secrets=world_.heroes.players.at(seat_index(seat))->secrets;
    return std::find(secrets.begin(),secrets.end(),key)!=secrets.end();
}
bool NativeRoomCommands::coordinates(const NativeCommand& c)const{
    return c.x.valid()&&c.y.valid()&&std::isfinite(c.x.value)&&std::isfinite(c.y.value)&&c.x.value>=0.&&c.x.value<world_.world_width.get()&&c.y.value>=0.&&c.y.value<world_.world_height.get();
}
std::string NativeRoomCommands::turn(Seat seat,const NativeCommand& c){
    if(team_of(seat)!=Seat::plant||!secret(seat,"secret:转向"))return "需要植物方携带转向秘籍";
    if(!c.facing.valid()||(c.facing.value!=-1&&c.facing.value!=1))return "转向方向无效";
    const auto record=c.target.valid()?world_.native_objects.get(c.target.value):std::nullopt;
    const auto* ptr=record?std::get_if<PlantRef>(&*record):nullptr;
    if(!ptr||!text((*ptr)->source.owner,"plant")||(*ptr)->hp.or_missing(0.)<=0.||(*ptr)->dead.present())return "请选择己方存活植物";
    std::vector<std::string> ids;
    for(const auto& p:*world_.plant_roster){
        if(!text(p->source.owner,"plant")||p->hp.or_missing(0.)<=0.||p->dead.present()||p->cell!=(*ptr)->cell)continue;
        p->facing=double(c.facing.value);if(text(p->flying.mode,"sweep"))p->flying.sweep_facing.set(double(c.facing.value));
        ids.push_back(p->source.id.get());
    }
    RoomActionEvent event{RoomActionKind::plant_turned,seat,c.target.value};event.entities=std::move(ids);event.facing=double(c.facing.value);
    services_.emit(std::move(event));services_.sync_public();return {};
}
std::string NativeRoomCommands::select_grave(Seat seat,const NativeCommand& c){
    if(team_of(seat)!=Seat::zombie||!world_.protection.secrets.seat_has(seat,DamageSecret::seal))return "需要携带解除封印秘籍";
    const auto* target=c.grave.valid()?services_.published_target(c.grave.value):nullptr;
    if(!target||!target->grave||target->hp<=0.||team_of(target->side)!=Seat::zombie)return "请选择己方存活的墓碑";
    auto& selected=world_.protection.selected_grave[seat_index(seat)];
    if(selected!=c.grave.value){selected=c.grave.value;services_.emit(RoomActionEvent{RoomActionKind::select_grave,seat,c.grave.value});}
    return {};
}
// PvP82 解除封印: the holder reports its camera window; units inside take 15% less damage.
// x/y absent means the camera follows its Dave again. Sizes are clamped to the map.
std::string NativeRoomCommands::seal_view(Seat seat,const NativeCommand& c){
    if(team_of(seat)!=Seat::zombie||!world_.protection.secrets.seat_has(seat,DamageSecret::seal))return "需要携带解除封印秘籍";
    const double width=world_.world_width.get(),height=world_.world_height.get(),tile=world_.runtime.tile;
    if(!c.w.valid()||!c.h.valid()||!std::isfinite(c.w.value)||!std::isfinite(c.h.value)||c.w.value<tile||c.h.value<tile)return "视野大小无效";
    UnitProtection::SealView view;view.w=std::min(c.w.value,width);view.h=std::min(c.h.value,height);
    if(c.x.valid()||c.y.valid()){
        if(!c.x.valid()||!c.y.valid()||!std::isfinite(c.x.value)||!std::isfinite(c.y.value))return "视野坐标无效";
        view.follow=false;view.x=py::mod(c.x.value,width);view.y=std::clamp(c.y.value,0.,height);
    }
    world_.protection.seal_view[seat_index(seat)]=view;return {};
}
std::string NativeRoomCommands::detonate(Seat seat,const NativeCommand& c){
    if(!c.target.valid())return "目标编号无效";
    const auto record=world_.native_objects.get(c.target.value);const auto* ptr=record?std::get_if<ZombieRef>(&*record):nullptr;
    if(record&&(!ptr||(*ptr)->body.kind!="小丑僵尸")&&team_of(seat)==Seat::zombie&&services_.has_self_destruct(seat))return services_.self_destruct(seat,c.target.value);
    if(!ptr||(*ptr)->body.kind!="小丑僵尸"||(*ptr)->body.hp<=0.||(*ptr)->body.ash.present())return "只能引爆存活的小丑僵尸";
    if(world_.heroes.owner(source_ref(*ptr))!=team_of(seat))return "只能引爆己方小丑僵尸";
    if((*ptr)->body.hand!="玩偶匣")return "这只小丑僵尸已没有玩偶匣";
    if((*ptr)->body.ice.or_missing(0.)>0.)return "冰冻或减速期间无法引爆";
    (*ptr)->body.hp=-299.;services_.emit(RoomActionEvent{RoomActionKind::clown_detonate,seat,c.target.value});services_.sync_public();return {};
}
std::string NativeRoomCommands::teleport(Seat seat,const NativeCommand& c){
    auto& avatar=world_.heroes.hero(seat);if(avatar.frame.hp.get()<=0.)return "戴夫已阵亡";
    if(avatar.ice.or_missing(0.)>1000.||avatar.butter.or_missing(0.)>0.||avatar.stun.or_missing(0.)>0.)return "冰冻、黄油或眩晕期间无法传送";
    auto& player=state_.players[seat_index(seat)];const auto remaining=player.teleport_ready_at-world_.heroes.time;
    if(remaining>0.)return "传送冷却中："+one_decimal(remaining)+"秒";
    const auto* target=c.target.valid()?services_.published_target(c.target.value):nullptr;const auto team=team_of(seat);
    if(!target||target->hp<=0.||target->side!=team)return "请选择己方存活的植物或墓碑";
    if((team==Seat::plant&&(target->card_side!=Seat::plant||target->tentacle))||(team==Seat::zombie&&!target->grave))return "植物方只能传送至植物，僵尸方只能传送至墓碑";
    const auto tile=world_.runtime.tile,width=world_.world_width.get(),height=world_.world_height.get();std::optional<Point> spot,air;
    for(const double up:{0.,1.,2.,3.,-1.,-2.}){
        for(const double dx:{0.,-1.,1.,-2.,2.}){
            const double x=py::mod(target->position.x+dx*tile,width),y=target->position.y-up*tile;
            if(y<1.5*tile||y>=height)continue;
            bool blocked=false;
            for(int64_t col=int64_t(std::floor((x-.3*tile)/tile));col<=int64_t(std::floor((x+.3*tile)/tile));++col)
                for(int64_t row=int64_t(std::floor((y-1.5*tile)/tile));row<=int64_t(std::floor((y-.01)/tile));++row)
                    if(published_solid(map_,{(col+.5)*tile,(row+.5)*tile},tile,width))blocked=true;
            if(blocked)continue;
            bool supported=false;for(const double offset:{-.2*tile,0.,.2*tile})
                if(published_solid(map_,{x+offset,y+1.},tile,width)||map_.water_at({x+offset,y+1.},tile,width))supported=true;
            if(!supported){if(target->airborne&&!air)air=Point{x,y};continue;}
            spot=Point{x,y};break;
        }
        if(spot)break;
    }
    if(!spot)spot=air;if(!spot)return "目标附近没有安全落点，未消耗传送冷却";
    *avatar.frame.position.get()={spot->x,spot->y,0.,0.};if(team==Seat::zombie)services_.zombie_teleport(seat);
    auto cooldown=rules_.teleport_cooldown;
    if(team==Seat::plant&&secret(seat,"secret:闪现")){
        cooldown*=.5;avatar.frame.hp.get()+=4.;RoomActionEvent heal{RoomActionKind::blink_heal,seat};heal.amount=4.;services_.emit(std::move(heal));
    }
    if(team==Seat::zombie&&rally_.any(world_.mode,seat))cooldown*=.5;
    player.teleport_ready_at=world_.heroes.time+cooldown;RoomActionEvent event{RoomActionKind::teleport,seat,c.target.value};event.position=*spot;
    services_.emit(std::move(event));services_.sync_public();return {};
}
std::string NativeRoomCommands::cannon(Seat seat,const NativeCommand& c){
    if(team_of(seat)!=Seat::plant)return "只有植物方可操作玉米炮";
    auto& aim=state_.players[seat_index(seat)].cannon_aim;
    if(c.kind==NativeCommandKind::cannon_cancel){plants_.selected_cannon.reset();aim.reset();return {};}
    if(!coordinates(c))return "炮击坐标无效";
    world_.heroes.globals.overlay(world_.heroes.hero(seat).frame,true);world_.heroes.globals.mode.set("正常模式");world_.heroes.globals.secrets.set(native_secrets_);
    plants_.pointer={int(py::floordiv(c.y.value,world_.runtime.tile)),int64_t(py::floordiv(c.x.value,world_.runtime.tile))};
    if(plants_.selected_cannon){
        PlantRef cannon;for(const auto& p:*world_.plant_roster)if(p->cell==*plants_.selected_cannon&&p->kind=="玉米加农炮"&&p->hp.get()>0.){cannon=p;break;}
        if(!cannon||cannon->cannon_cd.get()!=0.||cannon->cannon_animation.get()!=0.){plants_.selected_cannon.reset();aim.reset();return "玉米炮已失效或未装填完成";}
        // The original fire region performs a second plant lookup, so a
        // layered stack can select a different record than the guard above.
        const auto index=lookup_pvp_plant(world_,*plants_.selected_cannon,true);
        const auto fired=world_.plant_roster->at(index.value_or(world_.plant_roster->size()-1));
        const double target_x=(world_.world_width.present()&&!world_.world_width.is_null()&&world_.world_width.get()>0.)?py::mod(c.x.value,world_.world_width.get()):c.x.value;
        fired->cannon_cd.set(9000.);fired->cannon_animation.set(1.);fired->cannon_column.set(double(plants_.pointer.x));fired->cannon_target.set({target_x,c.y.value});plants_.selected_cannon.reset();
        RoomActionEvent event{RoomActionKind::cannon_fire,seat,cannon->source.id.get()};event.position={c.x.value,c.y.value};services_.emit(std::move(event));
    }else{
        const auto& cell=plants_.pointer;
        if(!world_.terrain.outside(cell.y,cell.x)&&world_.terrain.native_at(cell.y,cell.x).plant.present()){
            const auto index=lookup_pvp_plant(world_,cell,true);const auto p=world_.plant_roster->at(index.value_or(world_.plant_roster->size()-1));
            if(p->kind=="玉米加农炮"&&p->cannon_cd.get()==0.&&p->cannon_animation.get()==0.)plants_.selected_cannon=cell;
        }
        if(!plants_.selected_cannon)return "此处没有装填完成的玉米炮";
    }
    aim=plants_.selected_cannon;return {};
}
void NativeRoomCommands::clear_laser_aim(Seat seat){
    auto& aim=state_.players[seat_index(seat)].laser_aim;if(!aim)return;
    if(const auto record=world_.native_objects.get(*aim))if(const auto* p=std::get_if<PlantRef>(&*record))(*p)->pvp75.aimed=false;
    aim.reset();
}
// PvP75 激光豆: click a bean to aim (or to stop its beam), then click a point.
std::string NativeRoomCommands::laser(Seat seat,const NativeCommand& c){
    if(team_of(seat)!=Seat::plant)return "只有植物方可操作激光豆";
    if(c.kind==NativeCommandKind::laser_cancel){clear_laser_aim(seat);return {};}
    if(!coordinates(c))return "激光坐标无效";
    const double tile=world_.runtime.tile;const Cell cell{int(py::floordiv(c.y.value,tile)),int64_t(py::floordiv(c.x.value,tile))};
    const auto live=[](const PlantRef& p){return p&&p->kind=="激光豆"&&p->hp.or_missing(0.)>0.&&!p->dead.present();};
    PlantRef clicked;
    // The UI names the bean it hit (its sprite reaches above its own cell); otherwise the clicked cell decides.
    if(c.target.valid()){
        if(const auto record=world_.native_objects.get(c.target.value))if(const auto* p=std::get_if<PlantRef>(&*record))if(live(*p)&&text((*p)->source.owner,"plant"))clicked=*p;
        if(!clicked){clear_laser_aim(seat);return "激光豆已失效";}
    }else for(const auto& p:*world_.plant_roster)if(p->cell==cell&&live(p)&&text(p->source.owner,"plant"))clicked=p;
    if(clicked){
        if(clicked->pvp75.firing){clicked->pvp75=Pvp75PlantState{};clear_laser_aim(seat);return {};}
        if(clicked->sleep.present()){clear_laser_aim(seat);return "激光豆正在睡眠";}
        clear_laser_aim(seat);clicked->pvp75.aimed=true;
        state_.players[seat_index(seat)].laser_aim=clicked->source.id.or_missing(std::string{});return {};
    }
    auto& aim=state_.players[seat_index(seat)].laser_aim;
    if(!aim)return "此处没有激光豆";
    PlantRef bean;if(const auto record=world_.native_objects.get(*aim))if(const auto* p=std::get_if<PlantRef>(&*record))bean=*p;
    if(!live(bean)||bean->sleep.present()){clear_laser_aim(seat);return "激光豆已失效";}
    const Point target{c.x.value,c.y.value};
    const auto error=pvp75::laser_target_error(*bean,target,tile,world_.world_width.get());
    clear_laser_aim(seat);
    if(!error.empty())return error;
    bean->pvp75.firing=true;bean->pvp75.target=target;bean->pvp75.clock=0.;bean->pvp75.started=world_.heroes.tick;
    return {};
}
std::string NativeRoomCommands::shovel(Seat seat,const NativeCommand& c){
    if(team_of(seat)!=Seat::plant)return "只有植物方可使用铲子";
    if(!coordinates(c)||(!c.right.absent()&&!c.right.valid()))return "铲除坐标无效";
    const bool right=c.right.valid()&&c.right.value;const auto tile=world_.runtime.tile;
    const Cell cell{int(py::floordiv(c.y.value,tile)),int64_t(py::floordiv(c.x.value,tile))};
    PlantRef p;
    for(const auto& candidate:*world_.plant_roster){
        if(candidate->cell!=cell || candidate->dead.present() || candidate->hp.or_missing(0.)<=0. ||
           text(candidate->source.content,"抓人草触手"))continue;
        if(pvp_shell(*candidate)){
            if(right)continue;
            p=candidate;
            break;
        }
        p=candidate;
    }
    if(!p)return "这里没有可铲除的植物";
    if(p->source.owner.present()&&!text(p->source.owner,"plant"))return "只能铲除己方植物";
    p->shoveled=true;
    const bool basin=text(p->source.content,"水盆");
    if(basin){
        p->hp.set(0.);p->dead.set(DeathMarker(0.));services_.remove_basin(p);
        if(right){const auto id=services_.basin_to_pot(p,cell,p->facing);if(id.empty())throw std::runtime_error("水盆转换花盆失败");services_.emit(RoomActionEvent{RoomActionKind::basin_to_pot,seat,id,p->source.id.or_missing(std::string{})});}
    }else{
        HeroContext scope(world_.heroes,{Seat::zombie,Seat::plant,CombatPhase::plants,source_ref(p),{}});
        p->dead.set(DeathMarker(0.));p->shovel_dead.set(DeathMarker(0.));
    }
    NativeCommand cancel{NativeCommandKind::cannon_cancel};cannon(seat,cancel);
    RoomActionEvent event{RoomActionKind::shovel,seat,p->source.id.or_missing(std::string{})};event.right=right;services_.emit(std::move(event));
    if(basin)services_.sync_public();return {};
}
std::string NativeRoomCommands::apply(Seat seat,const NativeCommand& c){
    switch(c.kind){
    case NativeCommandKind::turn:return turn(seat,c);
    case NativeCommandKind::detonate:return detonate(seat,c);
    case NativeCommandKind::select_grave:return select_grave(seat,c);
    case NativeCommandKind::seal_view:return seal_view(seat,c);
    case NativeCommandKind::balloon_cancel:{
        auto& g=world_.heroes.hero(seat).frame;
        if(g.balloon.or_missing(0.)>0.) {
            g.balloon.set(-1.);
            auto& p=*g.position.get();
            p.vy=std::max(0.,p.vy);
            world_.runtime.emit_particles("气球",{p.x,p.y-world_.runtime.tile*2.5},12);
            world_.runtime.play_sound("气球爆炸");
        }
        return {};
    }
    case NativeCommandKind::teleport:return teleport(seat,c);
    case NativeCommandKind::cannon:case NativeCommandKind::cannon_cancel:return cannon(seat,c);
    case NativeCommandKind::shovel:return shovel(seat,c);
    case NativeCommandKind::laser:case NativeCommandKind::laser_cancel:return laser(seat,c);
    case NativeCommandKind::deploy:return services_.deploy(seat,c);
    case NativeCommandKind::wake:
        switch(graves_.wake_input(seat,c.grave.valid()?std::optional<std::string>(c.grave.value):std::nullopt)){
        case GraveWakeResult::success:return {};case GraveWakeResult::wrong_team:return "只有僵尸方可唤醒墓碑";
        case GraveWakeResult::invalid_id:return "墓碑编号无效";case GraveWakeResult::missing:return "墓碑不存在";
        case GraveWakeResult::nonproducer:return "墓碑不需要照料";
        }
    }
    throw std::logic_error("invalid native command kind");
}
} // namespace pvz::typed72
