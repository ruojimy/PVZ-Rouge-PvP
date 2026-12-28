"""Apply after the earlier PvP UI hooks. Never replace a whole translated module."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CHECK = '--check' in sys.argv
outputs = {}

def module(name):
    global path, s
    path = ROOT / 'src/ui/gen' / ('pm_' + name + '.cpp')
    s = path.read_text('utf8')
    if name not in ('touch', 'tutorial', 'world_view', 'display_pipeline'):
        old = '#include "ui/gen/pm_' + name + '.h"'
        if name == "app":
            old = '#include "ui/hand/seat_view.h"'
        if name == "battle_view":
            old = '#include "ui/hand/rally79.h"'
        sub(old, old + '\n#include "ui/hand/pvp84_ui.h"')

def sub(old, new, count=1):
    global s
    if s.count(new) == count:
        return
    if CHECK or s.count(old) != count:
        raise SystemExit(f'{path.name}: expected {count} hooks for {old[:85]}')
    s = s.replace(old, new)

def after(anchor, extra):
    sub(anchor, anchor + '\n' + extra)

def after_block(start, end, extra):
    i = s.index(start)
    j = s.index(end, i) + len(end)
    after(s[i:j], extra)

def before(anchor, extra):
    sub(anchor, extra + '\n' + anchor)

def lines(start, end, body):
    global s
    if body in s:
        return
    if CHECK or s.count(start) != 1:
        raise SystemExit(f'{path.name}: missing hook {body[:80]}')
    i = s.index(start)
    j = s.index('\n', s.index(end, i))
    s = s[:i] + body + s[j:]

def done():
    if s != path.read_text('utf8'):
        outputs[path] = s

module('touch')
before('    pvz::setitem(a_fingers, L_fid, V::list({SV("screen"), L_pos, L_pos, V(0.0), V(false), L_button}));',
       '''    const V state84=pvz::getattr(a_app,SY("state"));
    if(py::m_get(state84,SV("screen"))=="room"&&py::m_get(state84,SV("hand_card")).truthy()&&
       py::m_get(state84,SV("selected_card")).truthy()&&py::m_get(pvz::getattr(a_app,SY("view")),SV("phase"))=="battle"&&
       callm(pvz::getattr(a_app,SY("renderer")),SY("hit"),Args{L_pos}).is_none()){
        a__hover=L_pos;
        pvz::setitem(a_fingers,L_fid,V::tuple({SV("hand84"),rd(state84,SV("selected_card")),L_button,rd(state84,SV("active_side"))}));
        return V::none();
    }''')
after_block('    L_role = py::m_get(a_fingers, L_fid);', '    if (py_is(L_role, V::none())) {\n        return V::none();\n    }',
      '    if(L_role.truthy()&&L_role.idx(0)=="hand84"){a__hover=L_pos;return V::none();}')
after_block('    L_role = callm(a_fingers, SY("pop"), Args{L_fid, V::none()});', '    if (py_is(L_role, V::none())) {\n        return V::none();\n    }',
      '''    if(L_role.truthy()&&L_role.idx(0)=="hand84"){
        const auto state84=pvz::getattr(a_app,SY("state"));
        a__hover=V::none();
        if(py::m_get(state84,SV("screen"))=="room"&&py::m_get(state84,SV("selected_card"))==L_role.idx(1)&&
           py::m_get(state84,SV("active_side"))==L_role.idx(3)&&!py::m_get(state84,SV("confirm_leave")).truthy()&&
           py::m_get(pvz::getattr(a_app,SY("view")),SV("phase"))=="battle"&&m__hit(Args{L_pos}).is_none()&&
           callm(pvz::getattr(a_app,SY("renderer")),SY("hit"),Args{L_pos}).is_none())
            callm(a_app,SY("world_click"),Args{L_pos,V(L_role.idx(2)==V(3))});
        return V::none();
    }''')
sub('if (((rd(L_role, V(3.0)) >= pm_touch::LONG_PRESS_SECONDS)',
    'if (py::m_get(pvz::getattr(a_app,SY("state")),SV("screen"))!="settings"&&((rd(L_role, V(3.0)) >= pm_touch::LONG_PRESS_SECONDS)')
done()

if '--touch-only' in sys.argv:
    for file,content in outputs.items():
        file.write_bytes(content.encode('utf8'))
    raise SystemExit(0)

module('app')
before('    if((rd(a_state,SV("screen"))==SV("update84")', '    if(pvp84::action(self(),L_action))return V::none();')
after('    pvz::setitem(a_state, SV("numeric_cd"), py::bool_(py::m_get(L_value, SV("numeric_cd"), V(true))));',
      '''    pvz::setitem(a_state,SV("sticky_grave"),py::bool_(py::m_get(L_value,SV("sticky_grave"),V(true))));
    pvz::setitem(a_state,SV("hand_card"),py::bool_(py::m_get(L_value,SV("hand_card"),V(false))));''')
before('    pvz::setitem(L_value,SV("touch_options")',
       '''    pvz::setitem(L_value,SV("sticky_grave"),py::m_get(a_state,SV("sticky_grave"),V(true)));
    pvz::setitem(L_value,SV("hand_card"),py::m_get(a_state,SV("hand_card"),V(false)));''')
after('    if ((L_kind == SV("reset_settings"))) {',
      '''        pvz::setitem(a_state,SV("sticky_grave"),V(true));
        pvz::setitem(a_state,SV("hand_card"),V(false));
        pvz::setitem(a_state,SV("grave"),V::none());''')
after_block('    V L_position = A.get(0, SY("position"), nullptr, "pointer_motion");', '    V L_captured;',
      '    if(pvp84::drag(self(),a_pointer_capture,L_position,false))return V::none();')
after('    a_pointer_capture = V::tuple({L_button, L_action, L_position, L_rect, py::m_get(a_view, SV("revision")), py::m_get(a_state, SV("screen"))});',
      '    pvp84::drag(self(),a_pointer_capture,L_position,false);')
after_block('    V L_button = A.get(1, SY("button"), nullptr, "pointer_up");', '    V L_captured;',
      '    if(L_button==V(1)&&pvp84::drag(self(),a_pointer_capture,L_position,true)){a_pointer_capture=V::none();return V::none();}')
before('            pvz::setitem(a_state, SV("screen"), SV("home"));\n        }\n        return V::none();',
       '            if(rd(a_state,SV("screen"))=="home")pvz::setitem(a_state,SV("versus84"),V(false));')
after_block('    } else if ((L_kind == SV("cancel_action"))) {', '        (void)(callm(self(), SY("cancel_battle_action"), Args{}));',
      '        if(py::m_get(a_view,SV("phase"))=="battle")m_input(Args{rd(a_state,SV("active_side")),SV("balloon_cancel")});')
after_block('    if ((pvz::getattr(L_event, SY("key")) == rd(rd(a_state, SV("bindings")), SV("cancel")))) {', '        (void)(callm(self(), SY("cancel_battle_action"), Args{}));',
      '        if(!pvz::getattr(L_event,Sym("repeat"),V(false)).truthy())m_input(Args{rd(a_state,SV("active_side")),SV("balloon_cancel")});')
sub('        pvz::setitem(a_state, SV("grave"), rd(rd(L_graves, V(0.0)), SV("id")));',
    '''        const bool remember=py::m_get(a_state,SV("sticky_grave"),V(true)).truthy();
        pvz::setitem(a_state,SV("grave"),remember?pvp84::grave(a_state,L_graves):V::none());
        if(!remember&&!py::m_get(a_state,SV("selected_card")).truthy())return V::none();''')
sub('{SY("grave"), py::m_get(a_state, SV("grave"))}, {SY("copy"), ((rd(rd(pm_catalog::CARDS, L_card)',
    '{SY("grave"), L_side=="zombie"?pvp84::grave(a_state,L_graves):V::none()}, {SY("copy"), ((rd(rd(pm_catalog::CARDS, L_card)')
sub('L_grave = ((L_graves).truthy() ? V(rd(rd(L_graves, V(0.0)), SV("id"))) : V(py::m_get(a_state, SV("grave"))));',
    'L_grave = L_side=="zombie"?pvp84::grave(a_state,L_graves):V::none();')
after_block('    L_options = py_dict({{SV("facing"), L_facing}});', 'if (!(L_error).truthy()) {',
            '            if(L_side=="zombie"&&rd(rd(pm_catalog::CARDS,L_card),SV("behavior"))=="grave")pvz::setitem(a_state,SV("grave"),V::none());')
after('    pvz::setitem(a_state, SV("placement_preview"), py_dict({{SV("x"), L_x}, {SV("y"), L_y}, {SV("error"), L_error}}));',
      '    if(L_side=="zombie"&&rd(rd(pm_catalog::CARDS,L_card),SV("behavior"))!="grave")pvz::setitem(rd(a_state,SV("placement_preview")),SV("grave"),L_grave);')
i = s.index('V C_Application::m_graves_at(')
j = s.index('\n}',i)
if 'pvp84::nearest(' not in s[i:j]:
    old = next(line for line in s[i:j].splitlines() if 'return [&]() -> V' in line)
    sub(old,old.replace('return [&]()','return pvp84::nearest([&]()')[:-1]+',L_x,L_y,L_width);')
done()

module('rendering')
lines('        (void)(callm(self(), SY("button"), Args{SV("-"), V::tuple({(L_x + V(190.0)), L_by', 'SV("setting"), L_key, V(0.1)',
      '        pvp84::slider(self(),L_state,L_key,182,int(L_by.num()),241);')
for key,top in [('volume',342),('music_volume',434)]:
    lines('    (void)(callm(self(), SY("button"), Args{SV("-"), V::tuple({((L_rx + L_rw) - V(112.0)), V('+str(top)+'.0)',
          'SV("'+key+'"), V(0.1)',
          '    pvp84::slider(self(),L_state,SV("'+key+'"),int(L_rx.num())+85,'+str(top)+',int(L_rw.num())-85);')
before('    (void)(callm(self(), SY("button"), Args{(SV("数字冷却：")', '    pvp84::options(self(),L_state);')
done()

module('menu_view')
sub('    (void)(pm_menu_view::f__center(Args{L_r, SV("横版对战"),',
    '''    const bool versus=py::m_get(L_state,SV("versus84"),V(false)).truthy();
    (void)(pm_menu_view::f__center(Args{L_r, versus?SV("横版对战"):SV("选择模式"),''')
sub('L_total = ((L_card_w * V(3.0)) + (L_gap * V(2.0)));',
    'L_total = versus?((L_card_w * V(3.0)) + (L_gap * V(2.0))):(L_card_w*V(2)+L_gap);')
before('    { V it2_ = py::iter_list(L_cards); const double st2_ = 0.0;',
       '''    if(!versus)L_cards=V::tuple({
        V::tuple({SV("对战模式"),SV("新游戏"),SV("versus"),SV("联机 / 本地演练")}),
        V::tuple({SV("闯关模式"),SV("继续游戏"),SV("solo77"),SV("选择关卡")})});''')
sub('Args{L_rect}), V::tuple({SV("menu"), L_action})})));',
    'Args{L_rect}), versus?V::tuple({SV("menu"),L_action}):L_action=="solo77"?V::tuple({SV("solo77"),SV("modes")}):V::tuple({SV("pvp84"),SV("versus")})})));')
lines('    L_buttons_width = ((L_button_w * V(5.0))', 'const double st4_ = 0.0;',
      '''    V bottom84=versus?V::tuple({V::tuple({SV("对战图鉴"),SV("almanac")}),V::tuple({SV("规则帮助"),SV("help")}),
        V::tuple({SV("设置"),SV("settings")}),V::tuple({SV("返回"),SV("home")})}):
        V::tuple({V::tuple({SV("设置"),SV("settings")}),V::tuple({SV("退出游戏"),SV("exit")})});
    L_buttons_width=(L_button_w+V(18))*V(int(bottom84.len()))-V(18);
    L_bx = floordiv((L_width - L_buttons_width), V(2.0));
    L_by = py::min_it(V::list({(L_height - V(97.0)), ((L_top + L_card_h) + V(28.0))}), py::Key(), V());
    { V it4_ = py::iter_list(bottom84); const double st4_ = 0.0;''')
sub('((L_action == SV("solo77")) ? V(V::tuple({L_action,SV("modes")})) : V(V::tuple({SV("menu"), L_action})))',
    '(L_action=="home"?V::tuple({SV("pvp84"),SV("home")}):V::tuple({SV("menu"),L_action}))')
before('    (void)(callm(L_r, SY("button"), Args({SV("公开大厅"), V::tuple({(L_width - V(175.0)), V(18.0)',
       '    if(versus){')
before('    (void)(pm_menu_view::f__center(Args{L_r, rd(pm_catalog::RULES, SV("build")),', '    } // versus84')
after('V::tuple({L_x, L_identity_y, L_card_w, L_card_h}), V(3.0)}));',
      '        if(callm(L_side,SY("startswith"),Args{SV("plant")}).truthy())pvp84::close_frame(L_r,L_x,L_identity_y,L_card_w,L_card_h);')
done()

module('battle_view')
sub('{SY("display_card"), L_card}, {SY("disabled"), L_blocked}',
    '{SY("display_card"), L_card}, {SY("disabled"), V(L_blocked.truthy()||pvp84::dim(L_p,L_card))}',2)
before('    L_draw_notice = pvz::getattr(pm_deathmatch_presentation::module_ns()', '    pvp84::hand(L_r,L_view,L_state);')
sub('    L_x0 = ((rd(L_move, V(0.0)) + rd(L_move, V(2.0))) + V(10.0));\n    L_x1 = (rd(L_column, V(0.0)) - V(10.0));',
    '''    if(L_move.idx(0)>L_column.idx(0))std::swap(L_move,L_column);
    L_x0 = L_move.idx(0)+L_move.idx(2)+V(10);
    L_x1 = L_column.idx(0)-V(10);''')
before('    (void)(callm(L_r, SY("text"), Args{L_message, V::tuple({V(12.0), (L_height - V(23.0))',
       '    pvp84::battle_bar(L_r,L_state,int(L_width.num())-205,int(L_height.num())-2);')
sub('V(14.0), (L_width - V(205.0))}));','V(14.0), (L_width - V(321.0))}));')
done()

module('world_view')
sub('    if ((py::m_get(L_entity, SV("id")) == py::m_get(L_settings, SV("grave")))) {',
    '    if (py::m_get(L_entity,SV("id"))==(py::m_get(L_settings,SV("placement_preview")).truthy()?py::m_get(rd(L_settings,SV("placement_preview")),SV("grave")):py::m_get(L_settings,SV("grave")))) {')
sub('    if ((L_preview).truthy()) {\n        { V ut23_',
    '    if (L_preview.truthy()&&!py::m_get(L_settings,SV("hand_card")).truthy()) {\n        { V ut23_')
done()

module('display_pipeline')
sub('py::m_get(L_state, SV("placement_preview")), py::bool_',
    'py::m_get(L_state, SV("placement_preview")), py::m_get(L_state,SV("hand_card")), (py::m_get(L_state,SV("hand_card")).truthy()?py::m_get(L_state,SV("pointer_pos")):V::none()), py::bool_')
done()

module('draft_view')
before('    L_boxes = pm_draft_view::f_panels(', '    pvp84::draft_start(L_state,L_view);')
after('            L_key = rd(L_deck, L_index);',
      '            const bool flying84=pvp84::flying(L_state,L_side,L_seat,L_key,L_index,L_slot,L_deck);')
sub('            (void)(callm(L_r, SY("seed_packet"), Args({L_key, L_slot}',
    '            if(!flying84)(void)(callm(L_r, SY("seed_packet"), Args({L_key, L_slot}')
sub('            if ((rd(rd(pm_catalog::CARDS, L_key), SV("category")) == SV("secret"))) {',
    '            if (!flying84&&rd(rd(pm_catalog::CARDS,L_key),SV("category"))=="secret") {')
before('        L_taken = V(py::in(L_key, L_mate));','        pvp84::draft_source(L_state,L_key,L_box);')
before('    L_banned_keys = [&]()', '    if(L_highlighted.truthy())pvp84::timer(L_r,L_view,L_x,L_py,L_w,L_pb_h);')
lines('    L_subtitle = ', 'pm_draft_view::STAGES',
      '    L_subtitle = (L_banning.truthy()?L_actor_label+SV(" · "):SV(""))+py::m_get(pm_draft_view::STAGES,L_stage,L_stage);')
before('    (void)(callm(L_r, SY("footer"), Args{L_state}));','    pvp84::draft_finish(L_r,L_state,L_view,L_boxes);')
done()

module('tutorial')
sub('僵尸从墓碑里出发：先点一座墓碑，再选普通僵尸卡（也可以先选卡再点墓碑）。脑光不够就等墓碑产一会儿。',
    '选普通僵尸卡，点想出兵的墓碑。设置里可关闭“记住出兵墓碑”，关闭后每次都要点墓碑。在设置的“放置预览”中切换单位模型和手持卡牌。触屏手持时拖到目标再松手。')
sub('每局第一次濒死时会自动飞起气球逃生（植物方 10 血，带坚固脑光墓碑的僵尸方 12 血）。',
    '每局首次濒死时气球会自动带你飞起（通常为 10 血，带坚固脑光墓碑的僵尸方为 12 血）。按取消键或点触屏取消即可提前落下。')
done()

for file,content in outputs.items():
    if b'\r\n' in file.read_bytes():
        content=content.replace('\n','\r\n')
    file.write_bytes(content.encode('utf8'))
print('PvP84 UI hooks checked' if CHECK else f'PvP84 UI hooks applied to {len(outputs)} files')
