#include "update/client.h"
#include <algorithm>
#include <chrono>
#include <memory>
#include <set>
#include <thread>
#ifdef _WIN32
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>
#endif

namespace pvz::update84 {
namespace {
struct Writer {
#ifdef _WIN32
    HANDLE h=INVALID_HANDLE_VALUE;
    explicit Writer(const Paths& p){
        h=CreateFileW(safe_path(p.cache,"update.lock").c_str(),GENERIC_WRITE,0,nullptr,OPEN_ALWAYS,0,nullptr);
        require(h!=INVALID_HANDLE_VALUE,"其他窗口正在处理更新");
    }
    ~Writer(){CloseHandle(h);}
#else
    int fd=-1;
    explicit Writer(const Paths& p){
        fd=open(safe_path(p.cache,"update.lock").c_str(),O_CREAT|O_RDWR|O_NOFOLLOW,0600);
        if(fd<0||flock(fd,LOCK_EX|LOCK_NB)!=0){
            if(fd>=0)close(fd);
            throw std::runtime_error("正在处理另一项更新");
        }
    }
    ~Writer(){close(fd);}
#endif
};
// Keep another instance from treating a live content trial as a failed launch.
std::unique_ptr<Writer> trial_writer;
Path objects(const Paths& p){return safe_path(p.cache,"objects");}
Path object(const Paths& p,const File& f){return safe_path(objects(p),f.sha+(f.path=="base.apk"?".apk":".data"));}
Path staging(const Paths& p,const Index& idx){
    return idx.kind=="windows"?safe_path(p.root,".pvp84/"+std::to_string(idx.seq)):objects(p);
}
Path output(const Paths& p,const Index& idx,const File& f){
    return idx.kind=="windows"?safe_path(staging(p,idx),f.sha+".new"):object(p,f);
}
bool matches(const Path& path,const std::string& hash,uint64_t size){
    return fs::is_regular_file(path)&&fs::file_size(path)==size&&file_hash(path)==hash;
}
std::string marker(const Offer& offer){return std::to_string(offer.idx.seq)+" "+sha256(offer.raw);}
void current(const Paths& p,const Offer& o){
    require(read_small(p.cache/"seen",256)==marker(o),"更新清单已改变，请重新检查");
    require(o.idx.build==installed_build(p.root),"基础版本已改变");
    require(!fs::exists(p.cache/"blocked")||read_small(p.cache/"blocked",32)!=std::to_string(o.idx.seq),"此版本试运行失败，等待修复版");
}
Bytes retry(const std::string& url,size_t limit,bool wifi,const Cancel& cancel){
    for(int i=0;;++i){
        cancel();
        try{return fetch(url,limit,wifi);}
        catch(const std::exception&){if(i>=2)throw;}
        for(int j=0;j<(4<<i);++j){cancel();std::this_thread::sleep_for(std::chrono::milliseconds(100));}
    }
}
void preflight(const Paths& p,const Offer& o){
    const bool same=p.cache.root_name()==p.root.root_name();
    require(fs::space(p.cache).available>=o.cache_space+(same?o.install_space:0),"下载或还原空间不足");
    if(o.install_space){
        require(fs::space(p.root).available>=o.install_space,"安装盘空间不足");
        auto probe=safe_path(staging(p,o.idx),"write.probe");
        atomic_write(probe,"1");atomic_write(probe,"2");fs::remove(probe);
    }
}
void refuse(const Paths& p,const Path& pending){
    try{auto idx=verify(read_small(pending),false);atomic_write(p.cache/"blocked",std::to_string(idx.seq));}catch(...){}
    fs::remove(pending);
}
}
Offer check(const Paths& p,bool wifi,const Cancel& cancel){
    require(*root_modulus&&std::string(platform)!="unsupported","当前构建未启用更新渠道");
    const auto url=std::string(origin)+"latest/download/pvp84-"+channel+"-"+platform+"-"+abi+"-"+p.build+".idx";
    Offer o;
    o.raw=retry(url,max_index,wifi,cancel);
    o.idx=verify(o.raw,true);
    const auto& idx=o.idx;
    require(idx.build==p.build,"请从原渠道获取匹配的完整安装包");
    Writer lock(p);
    auto seen=p.cache/"seen";
    if(fs::exists(seen)){
        auto prev=read_small(seen,256);
        auto seq=std::stoll(prev);
        require(idx.seq>seq||prev==marker(o),"拒绝过旧或同序号不同内容的更新");
    }
    cancel();
    atomic_write(seen,marker(o));
    current(p,o);
    for(auto name:{"active.idx","confirmed.idx","program.idx","pending.idx"}){
        if(fs::exists(p.cache/name)&&read_small(p.cache/name)==o.raw)throw std::runtime_error("已经是最新版本");
    }
    if(idx.kind=="android"){
        require(!p.apk.empty(),"分包安装请从原渠道更新");
        require(idx.code>p.code,"当前安卓版本已是最新版");
    }
    if(idx.kind=="windows")require(fs::is_regular_file(safe_path(p.root,"PvPUpdate.exe")),"缺少更新助手，请使用完整安装包");
    std::set<std::string> needed,targets;
    uint64_t peak=0;
    for(const auto& f:idx.files){
        cancel();
        bool delta=false;
        if(idx.kind=="windows"){
            auto old=safe_path(p.root,f.path);
            if(fs::exists(old)){
                require(!f.base.empty()&&fs::is_regular_file(old)&&fs::hard_link_count(old)==1&&
                    file_hash(old)==f.base,"发现本地改动，已保留文件，请使用独立目录完整安装");
                o.install_space+=fs::file_size(old);
            }else require(f.base.empty(),"缺少安装文件，请使用完整安装包修复");
            delta=f.delta.size&&f.delta.size*5<f.full.size*4;
            peak=std::max(peak,f.size);
        }else if(idx.kind=="android"){
            delta=f.delta.size&&f.delta.size*5<f.full.size*4&&file_hash(p.apk)==f.base;
            o.cache_space+=f.size; // PackageInstaller session
        }
        o.delta.push_back(delta);
        if(f.remove||!targets.insert(f.sha).second||matches(output(p,idx,f),f.sha,f.size))continue;
        if(idx.kind=="windows")o.install_space+=f.size;else o.cache_space+=f.size;
        const auto& b=delta?f.delta:f.full;
        for(size_t i=0;i<b.chunks.size();++i){
            const auto& h=b.chunks[i];
            const auto n=std::min<uint64_t>(block,b.size-i*block);
            if(needed.insert(h).second&&!matches(safe_path(p.cache,h+".part"),h,n))o.download+=n;
        }
    }
    if(idx.kind=="windows")o.install_space+=peak+8*block;
    o.cache_space+=o.download+8*block;
    return o;
}
void stage_update(const Paths& p,const Offer& o,bool wifi,const Cancel& cancel,const Progress& progress){
    Writer lock(p);
    const auto idx=verify(o.raw,true);
    current(p,o);
    preflight(p,o);
    fs::create_directories(staging(p,idx));
    uint64_t got=0;
    for(size_t i=0;i<idx.files.size();++i){
        cancel();
        const auto& f=idx.files[i];
        if(f.remove)continue;
        auto dest=output(p,idx,f);
        if(matches(dest,f.sha,f.size))continue;
        const bool delta=o.delta.at(i);
        const Blob& b=delta?f.delta:f.full;
        for(size_t k=0;k<b.chunks.size();++k){
            cancel();
            const auto& h=b.chunks[k];
            auto part=safe_path(p.cache,h+".part");
            auto n=std::min<uint64_t>(block,b.size-k*block);
            if(matches(part,h,n))continue;
            require(got+n<=o.download,"下载量变化，请重新检查并确认");
            auto data=retry(std::string(origin)+"download/"+idx.tag+"/"+h+".p84",n,wifi,cancel);
            require(data.size()==n&&sha256(data)==h,"下载分块损坏，已停止更新");
            atomic_write(part,data);got+=n;progress(got,o.download);
        }
        auto tmp=safe_path(staging(p,idx),f.sha+".partial");
        if(fs::exists(tmp))fs::remove(tmp);
        Path base;
        if(delta)base=idx.kind=="android"?p.apk:safe_path(p.root,f.path);
        try{
            restore(f,b,base,p.cache,tmp,cancel);
            replace_file(tmp,dest);
        }catch(...){std::error_code ec;fs::remove(tmp,ec);throw;}
    }
    if(idx.kind=="content")load_content(p,idx);
    cancel();verify(o.raw,true);current(p,o);
    const auto pending=idx.kind=="content"?"pending.idx":idx.kind=="windows"?"program.idx":"apk.idx";
    // Never leave two candidates for the next launch. Unreferenced data is harmless.
    for(const char* name:{"pending.idx","program.idx","apk.idx"}){
        if(std::string(name)!=pending)fs::remove(p.cache/name);
    }
    atomic_write(p.cache/pending,o.raw);
    // Reconstructed targets are durable. Keep partial downloads until this point.
    for(const auto& f:idx.files)for(const auto* blob:{&f.full,&f.delta})
        for(const auto& h:blob->chunks){std::error_code ec;fs::remove(p.cache/(h+".part"),ec);}
}
Content load_content(const Paths& p,const Index& idx){
    require(idx.kind=="content"&&idx.target==p.build,"内容与程序不匹配");
    Content c;c.version=idx.version;
    for(const auto& f:idx.files){
        auto file=object(p,f);
        require(matches(file,f.sha,f.size),"内容校验失败");
        if(f.path=="seat-policy-v1.json")c.policy=file;
        else if(f.path=="ranked-fast-heads.json")c.ranked=file;
        else{
            c.text=J::parse(read_small(file,block));
            require(c.text.is_object(),"图鉴格式错误");
            for(const auto& [k,rows]:c.text.items()){
                require((k=="BRIEF"||k=="NOTES")&&rows.is_object()&&rows.size()<=1024,"图鉴字段无效");
                for(const auto& [id,value]:rows.items())require(id.size()<=160&&value.is_string()&&
                    value.get_ref<const std::string&>().size()<=2048,"图鉴条目无效");
            }
        }
    }
    if(!c.policy.empty())validate_models(c.policy,c.ranked,p.build);
    return c;
}
Content boot(const Paths& p){
    auto lock=std::make_unique<Writer>(p);
    const auto pending=p.cache/"pending.idx",trial=p.cache/"content-trial",active=p.cache/"active.idx";
    if(fs::exists(trial)){
        if(fs::exists(pending))refuse(p,pending);
        fs::remove(trial);
    }
    if(fs::exists(pending)){
        try{
            auto raw=read_small(pending);
            auto idx=verify(raw,true);
            current(p,Offer{raw,idx,{}});
            auto c=load_content(p,idx);
            atomic_write(trial,sha256(raw));
            trial_writer=std::move(lock);
            return c;
        }catch(...){refuse(p,pending);}
    }
    for(auto file:{active,p.cache/"previous.idx"}){
        if(!fs::exists(file))continue;
        try{return load_content(p,verify(read_small(file),false));}catch(...){}
    }
    return {};
}
void confirm(const Paths& p){
    auto lock=std::move(trial_writer);
    const bool owns_trial=bool(lock);
    if(!lock)lock=std::make_unique<Writer>(p);
    auto pending=p.cache/"pending.idx",trial=p.cache/"content-trial",active=p.cache/"active.idx";
    if(owns_trial&&fs::exists(trial)&&fs::exists(pending)){
        auto raw=read_small(pending);
        require(sha256(raw)==read_small(trial,64),"试运行版本不一致");
        auto previous=p.cache/"previous.idx";
        Bytes retired;
        if(fs::exists(previous))retired=read_small(previous);
        if(fs::exists(active))atomic_write(previous,read_small(active));
        replace_file(pending,active);
        fs::remove(trial);
        // Limit cleanup to signed content objects no longer referenced by either version.
        if(!retired.empty())try{
            std::set<std::string> keep;
            for(const auto& path:{active,previous}){
                const auto idx=verify(read_small(path),false);
                for(const auto& f:idx.files)keep.insert(f.sha);
            }
            const auto old=verify(retired,false);
            if(old.kind=="content")for(const auto& f:old.files)
                if(!keep.count(f.sha))fs::remove(object(p,f));
        }catch(...){}
    }
#ifdef _WIN32
    confirm_windows(p);
#elif defined(__ANDROID__)
    auto apk=p.cache/"apk.idx";
    if(fs::exists(apk)){
        auto idx=verify(read_small(apk),false);
        if(idx.code==p.code&&idx.target==p.build){
            replace_file(apk,p.cache/"confirmed.idx");
            fs::remove(object(p,idx.files.at(0)));
        }
    }
#endif
}
std::string install_android(const Paths& p,const Cancel& cancel){
#ifdef __ANDROID__
    Writer lock(p);
    auto raw=read_small(p.cache/"apk.idx");
    auto idx=verify(raw,true);current(p,Offer{raw,idx,{}});
    require(idx.kind=="android"&&idx.code>p.code&&!p.apk.empty(),"当前安装无法升级");
    const auto& f=idx.files.at(0);auto file=object(p,f);
    require(matches(file,f.sha,f.size),"APK 校验失败，请重新下载");cancel();
    return android_request("install",J{{"path",p8(file)},{"sha",f.sha},{"code",idx.code}}.dump());
#else
    throw std::runtime_error("此平台不支持 APK");
#endif
}
}
