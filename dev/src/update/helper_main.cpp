#ifdef _WIN32
#include "update/core.h"
#include <windows.h>
int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR args,int){
    using namespace pvz;
    try{
        if(!*update84::root_modulus)throw std::runtime_error("更新签名公钥尚未配置");
        const std::wstring tail(args?args:L"");
        return update84::helper_main(tail!=L"--apply"&&!tail.starts_with(L"--apply "));
    }catch(const std::exception& e){
        auto text=u8p("更新未完成。请关闭游戏后重新运行 PvPUpdate.exe。\n"+std::string(e.what())).wstring();
        MessageBoxW(nullptr,text.c_str(),L"PvP",MB_OK|MB_ICONERROR);
        return 1;
    }
}
#endif
