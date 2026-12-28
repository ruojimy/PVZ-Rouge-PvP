// Built only by test_update.py in an isolated scratch folder. Never starts the game.
#include "update/client.h"
#include "update/client.cpp"
#include "update/windows.cpp" // access the exact internal transaction and recovery code
#include <iostream>
namespace pvz::update84 {
void validate_models(const Path&,const Path&,const std::string&){throw std::runtime_error("unexpected model");}
template<typename F> void reject(const char* what,F f){
    try{f();}catch(const std::exception&){std::cout<<"rejected "<<what<<"\n";return;}
    throw std::runtime_error(std::string("unexpected acceptance: ")+what);
}
void tests(){
    const auto root=fs::current_path();
    require(fs::is_regular_file(root/"isolated-test.flag"),"test root missing");
    Paths p;p.root=root/"installed";p.cache=root/"cache";p.build="test1";
    fs::create_directories(p.cache);
    const auto exe=p.root/"PvZPvPNative.exe";
    const auto prior=file_hash(exe);
    auto raw=read_small("good.idx");
    auto idx=verify(raw,true);
    require(idx.files.size()==2,"fixture must replace two files");
    for(auto name:{"expired","duplicate","unsafe","platform","tamper","wrong-key"})
        reject(name,[&]{verify(read_small(std::string(name)+".idx"),true);});
    auto quiet=[]{};
    auto progress=[](uint64_t,uint64_t){};
    auto prepare=[&](const Bytes& data){
        Offer offer;offer.raw=data;offer.idx=verify(data,true);
        atomic_write(p.cache/"seen",marker(offer));
        for(const auto& f:offer.idx.files)offer.delta.push_back(f.delta.size>0);
        return offer;
    };
    auto offer=prepare(raw);
    auto file=idx.files.at(0);
    require(file.delta.size>0&&file.path=="PvZPvPNative.exe","missing delta");
    auto part=p.cache/(file.delta.chunks.front()+".part");
    const auto block_data=read_small(part);
    atomic_write(part,"bad");
    reject("damaged chunk",[&]{restore(file,file.delta,exe,p.cache,"bad.out",quiet);});
    atomic_write(part,block_data);
    reject("wrong base",[&]{restore(file,file.delta,part,p.cache,"bad.out",quiet);});
    reject("out of bounds",[&]{auto f=verify(read_small("bounds.idx"),true).files.at(0);
        restore(f,f.delta,exe,p.cache,"bounds.out",quiet);});
    int budget=4;
    reject("pause",[&]{stage_update(p,offer,true,[&]{require(--budget>0,"cancelled");},progress);});
    require(!fs::exists(p.cache/"program.idx")&&file_hash(exe)==prior,"early commit");
    stage_update(p,offer,true,quiet,progress);
    require(file_hash(exe)==prior,"staging changed game");
    install(p);
    require(installed_build(p.root)=="test2"&&file_hash(exe)==file.sha,"installation mismatch");
    undo(p);
    require(installed_build(p.root)==p.build&&file_hash(exe)==prior,"rollback mismatch");
    reject("bad version replay",[&]{current(p,offer);});
    auto overlay=prepare(read_small("overlay.idx"));
    stage_update(p,overlay,true,quiet,progress);
    require(boot(p).version=="content2","new content did not load");
    reject("concurrent trial",[&]{boot(p);});
    trial_writer.reset(); // Simulate process exit before reaching the menu.
    require(boot(p).version.empty(),"unconfirmed content was not rolled back");
    auto next=prepare(read_small("next.idx"));
    stage_update(p,next,true,quiet,progress);
    require(boot(p).version=="content3","newer content did not load");
    confirm(p);
    require(boot(p).version=="content3","confirmed content was rolled back");
    std::cout<<"verified round trip, pause, native transaction, rollback, content trial and confirmation\n";
}
}
int main(){
    try{pvz::update84::tests();return 0;}
    catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
