"""Replay the native boundary after the existing UI generation and hooks."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
CHECK = "--check" in sys.argv


def insert(path, steps):
    original = text = path.read_text(encoding="utf8")
    for anchor, extra, before in steps:
        if text.count(anchor) != 1:
            raise ValueError("expected one anchor "+anchor)
        s = text.index(anchor) + (0 if before else len(anchor))
        if text[s-len(extra):s] == extra if before else text[s:s+len(extra)] == extra:
            continue
        if extra in text:
            raise ValueError("misplaced updater hook in "+path.name)
        text = text[:s]+extra+text[s:]
    if original != text:
        if CHECK:
            raise SystemExit("missing update integration in "+path.name)
        crlf = b"\r\n" in path.read_bytes()
        path.write_bytes((text.replace("\n","\r\n") if crlf else text).encode())


app = ROOT/"src/ui/gen/pm_app.cpp"
replay = ROOT/"src/ui/gen/pm_replay.cpp"
def line(path, start):
    found = [s for s in path.read_text(encoding="utf8").splitlines(keepends=True) if s.startswith(start)]
    if len(found) != 1:
        raise ValueError(start)
    return found[0]


insert(app, [
    ('#include "ui/hand/texture_pack.h"\n', '#include "ui/hand/update84.h"\n', True),
    (line(app,'    a_identity = py_dict('),
     '    pvz::setitem(a_identity,SV("simulation"),SV("typed84.3"));\n', False),
    ('V C_Application::m_close(const Args& A) {\n', '    update84::stop();\n', False),
    ('    V L_action = A.get(0, SY("action"), nullptr, "action");\n', '    if(!L_action.truthy())return V::none();\n', False),
    ('    if(test74::action(self(),L_action))return V::none();\n',
     '    if((rd(a_state,SV("screen"))==SV("update84")||(L_action.len()&&L_action.idx(0)==SV("update84")))&&update84::action(self(),L_action))return V::none();\n', True),
    ('    if ((py::m_get(a_state, SV("bind_pending"))).truthy()) {\n',
     '    if(rd(a_state,SV("screen"))==SV("update84")){\n'
     '        if(pvz::getattr(L_event,SY("key"))==pvz::getattr(L_pg,SY("K_ESCAPE")))update84::action(self(),V::tuple({SV("update84"),SV("back")}));\n'
     '        return V::none();\n    }\n', True),
    ('        (void)(callm(a_renderer, SY("home"), Args{a_state}));\n',
     '        update84::home(a_renderer);\n    } else if (L_screen==SV("update84")) {\n        update84::draw(a_renderer);\n',False)
])
insert(replay,[
    (line(replay,'    L_metadata = py_dict({{SV("format"), pm_replay::FORMAT}'),
     '    pvz::setitem(L_metadata,SV("simulation"),SV("typed84.3"));\n',False),
    (line(replay,'    if ((V::tuple({py::m_get(L_data, SV("build"))'),
     '    if(py::m_get(L_data,SV("simulation"),SV("typed84.3"))!=SV("typed84.3"))\n'
     '        py::raise(py::make_exc(SV("ValueError"),Args{SV("回放需要不同的模拟版本，请保留原文件并切换对应版本")}, ""));\n',True)
])
