#ifdef _WIN32
#include "update/core.h"
#include <windows.h>
#include <shellapi.h>
#include <fstream>

namespace pvz::update84 {
namespace {
Path directory(){
    std::wstring s(32768,0);
    auto n=GetModuleFileNameW(nullptr,s.data(),DWORD(s.size()));
    require(n&&n<s.size(),"无法确定程序目录");
    s.resize(n);return Path(s).parent_path();
}
HANDLE lock_install(const Paths& p,bool exclusive){
    fs::create_directories(p.cache);
    return CreateFileW(safe_path(p.cache,"running.lock").c_str(),GENERIC_READ,
        exclusive?0:FILE_SHARE_READ,nullptr,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
}
std::wstring quoted(const std::wstring& s){
    std::wstring out=L"\"";size_t slashes=0;
    for(auto c:s){
        if(c==L'\\'){++slashes;continue;}
        out.append(c==L'"'?2*slashes+1:slashes,L'\\');slashes=0;out+=c;
    }
    out.append(2*slashes,L'\\');return out+L"\"";
}
HANDLE launch(bool helper,bool install=false){
    const auto root=directory(),exe=safe_path(root,helper?"PvPUpdate.exe":"PvZPvPNative.exe");
    int n=0;auto args=CommandLineToArgvW(GetCommandLineW(),&n);
    require(args!=nullptr,"无法读取启动参数");
    std::wstring command=quoted(exe.wstring());
    if(helper)command+=install?L" --apply":L" --reopen";
    for(int i=helper?1:2;i<n;++i)command+=L" "+quoted(args[i]);
    LocalFree(args);
    STARTUPINFOW si{};si.cb=sizeof(si);PROCESS_INFORMATION pi{};
    require(CreateProcessW(exe.c_str(),command.data(),nullptr,nullptr,FALSE,0,nullptr,root.c_str(),&si,&pi)!=0,
        "无法启动更新助手或游戏，请使用完整安装包修复");
    CloseHandle(pi.hThread);return pi.hProcess;
}
Path stage(const Paths& p,const Index& idx){
    return safe_path(p.root,".pvp84/"+std::to_string(idx.seq));
}
Path backup(const Paths& p,const Index& idx,size_t i){
    return safe_path(stage(p,idx),std::to_string(i)+".old");
}
std::string current(const Path& path){
    if(!fs::exists(path))return {};
    require(fs::is_regular_file(path)&&fs::hard_link_count(path)==1,"更新目标不是独立文件");
    return file_hash(path);
}
// Journal is a signed manifest. No mutable path or operation is taken from local state.
void undo(const Paths& p){
    const auto journal=p.cache/"transaction.idx";
    auto idx=verify(read_small(journal),false);
    require(idx.kind=="windows","恢复记录类型错误");
    for(size_t i=idx.files.size();i--;){
        const auto& f=idx.files[i];
        auto dst=safe_path(p.root,f.path),old=backup(p,idx,i);
        auto got=current(dst);
        if(got==f.base)continue;
        require(got==f.sha,"目标已被修改，已保留文件，请手动修复");
        if(f.base.empty())fs::remove(dst);
        else{
            require(current(old)==f.base,"缺少经过验证的恢复文件");
            replace_file(old,dst);
        }
        require(current(dst)==f.base,"回退校验失败");
    }
    atomic_write(p.cache/"blocked",std::to_string(idx.seq));
    fs::remove(p.cache/"program.idx");
    fs::remove(p.cache/"trial");
    fs::remove(p.cache/"claimed");
    fs::remove(journal);
}
void install(const Paths& p){
    const auto pending=p.cache/"program.idx",journal=p.cache/"transaction.idx";
    const auto data=read_small(pending);auto idx=verify(data,true);
    require(idx.kind=="windows"&&idx.build==installed_build(p.root)&&
        read_small(p.cache/"seen",256)==std::to_string(idx.seq)+" "+sha256(data),"版本已变化，请重新检查更新");
    require(!fs::exists(p.cache/"blocked")||read_small(p.cache/"blocked",32)!=std::to_string(idx.seq),"已停用故障版本");
    // All backups and targets must be durable before publishing the first write intent.
    for(size_t i=0;i<idx.files.size();++i){
        const auto& f=idx.files[i];auto dst=safe_path(p.root,f.path),old=backup(p,idx,i);
        require(current(dst)==f.base,"安装文件已改变，取消更新");
        if(!f.remove)require(current(safe_path(stage(p,idx),f.sha+".new"))==f.sha,"暂存文件校验失败");
        if(!f.base.empty()&&current(old)!=f.base){
            require(!fs::exists(old),"恢复目录存在冲突");
            fs::copy_file(dst,old);persist(old);
            require(current(old)==f.base,"备份校验失败");
        }
    }
    fs::remove(p.cache/"trial");fs::remove(p.cache/"claimed");
    atomic_write(journal,data);
    for(const auto& f:idx.files){
        auto dst=safe_path(p.root,f.path);
        require(current(dst)==f.base,"安装期间文件发生变化");
        if(f.remove)fs::remove(dst);
        else{
            fs::create_directories(dst.parent_path());
            auto src=safe_path(stage(p,idx),f.sha+".new");
            // Identical targets may share one staged file.
            auto tmp=safe_path(stage(p,idx),"commit.tmp");
            fs::copy_file(src,tmp);
            persist(tmp);require(current(tmp)==f.sha,"提交前摘要不匹配");
            replace_file(tmp,dst);
        }
        require(current(dst)==f.sha,"安装后摘要不匹配");
    }
    require(installed_build(p.root)==idx.target,"安装版本不匹配");
    fs::remove(pending);
    atomic_write(p.cache/"trial",sha256(data));
}
}
Paths locations(){
    Paths p;p.root=directory();
    auto local=environment_path("LOCALAPPDATA");
    require(!local.empty(),"无法读取本地缓存目录");
    p.cache=safe_path(local,"PVZ-PvP-Native/updates/"+sha256(p8(p.root)));
    return p;
}
void restart_windows(bool install){CloseHandle(launch(true,install));}
bool start_windows(const Paths& p){
    // Keep the shared handle open until process termination, even through SDL teardown.
    auto lock=lock_install(p,false);
    require(lock!=INVALID_HANDLE_VALUE,"此安装正在更新，请稍后重新打开");
    if(fs::exists(p.cache/"transaction.idx")){
        auto raw=read_small(p.cache/"transaction.idx");auto index=verify(raw,false);
        if(fs::exists(p.cache/"trial")&&read_small(p.cache/"trial",64)==sha256(raw)&&
           installed_build(p.root)==index.target){
            auto claim=CreateFileW((p.cache/"claimed").c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,0,nullptr);
            if(claim!=INVALID_HANDLE_VALUE){CloseHandle(claim);return true;}
        }
        restart_windows(true);return false;
    }
    if(fs::exists(p.cache/"program.idx")){
        restart_windows(true);return false;
    }
    return true;
}
void confirm_windows(const Paths& p){
    const auto journal=p.cache/"transaction.idx";
    if(!fs::exists(journal))return;
    const auto raw=read_small(journal);
    require(read_small(p.cache/"trial",64)==sha256(raw)&&verify(raw,false).target==p.build,"试运行状态错误");
    // The atomic rename is the commit point. Remove only explicitly owned old backup files.
    const auto previous=p.cache/"confirmed.idx";
    Bytes prior;
    if(fs::exists(previous))prior=read_small(previous);
    replace_file(journal,previous);
    try{
        fs::remove(p.cache/"trial");fs::remove(p.cache/"claimed");
        auto remove_staged=[&](const Index& idx,bool prune){
            for(size_t i=0;i<idx.files.size();++i){
                auto& f=idx.files[i];
                if(!f.remove)fs::remove(safe_path(stage(p,idx),f.sha+".new"));
                if(prune)fs::remove(backup(p,idx,i));
            }
        };
        remove_staged(verify(raw,false),false);
        if(!prior.empty())remove_staged(verify(prior,false),true);
    }catch(...){} // Cleanup is optional and must never reverse a successful commit.
}
int helper_main(bool repair){
    auto p=locations();
    HANDLE lock=INVALID_HANDLE_VALUE;
    for(int i=0;i<240&&lock==INVALID_HANDLE_VALUE;++i){
        lock=lock_install(p,true);
        if(lock==INVALID_HANDLE_VALUE)Sleep(250);
    }
    require(lock!=INVALID_HANDLE_VALUE,"请先关闭此目录下的其他游戏窗口，再重新启动。");
    const auto journal=p.cache/"transaction.idx";
    const bool interrupted=fs::exists(journal);
    if(interrupted)undo(p);
    else if(!repair&&fs::exists(p.cache/"program.idx")){
        try{install(p);}
        catch(...){
            if(fs::exists(journal))undo(p);
            else fs::remove(p.cache/"program.idx");
            CloseHandle(lock);
            CloseHandle(launch(false));
            throw;
        }
    }
    CloseHandle(lock);
    const bool trial=fs::exists(journal);
    HANDLE child=nullptr;
    try{child=launch(false);}
    catch(...){if(!trial)throw;}
    if(child){
        if(trial)while(fs::exists(journal)&&WaitForSingleObject(child,250)==WAIT_TIMEOUT){}
        CloseHandle(child);
    }
    if(trial&&fs::exists(journal)){
        lock=lock_install(p,true);require(lock!=INVALID_HANDLE_VALUE,"请关闭游戏后运行修复助手");
        if(fs::exists(journal))undo(p);
        CloseHandle(lock);CloseHandle(launch(false));
    }
    return 0;
}
}
#endif
