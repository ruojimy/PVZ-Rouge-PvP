#ifdef __ANDROID__
#include "update/core.h"
#include <SDL.h>
#include <jni.h>
#include <fcntl.h>
#include <unistd.h>

namespace pvz::update84 {
std::string android_request(const std::string& method,const std::string& arg){
    auto env=static_cast<JNIEnv*>(SDL_AndroidGetJNIEnv());
    require(env&&env->PushLocalFrame(16)==0,"无法连接安卓更新服务");
    struct Frame {JNIEnv* e;~Frame(){if(e->ExceptionCheck())e->ExceptionClear();e->PopLocalFrame(nullptr);}} frame{env};
    auto activity=static_cast<jobject>(SDL_AndroidGetActivity());
    require(activity!=nullptr,"游戏已进入后台");
    auto fn=env->GetMethodID(env->GetObjectClass(activity),"update84","(Ljava/lang/String;[B)[B");
    require(fn!=nullptr&&arg.size()<=20*block,"安卓更新接口不可用");
    auto input=env->NewByteArray(jsize(arg.size()));
    require(input!=nullptr,"更新内存不足");
    env->SetByteArrayRegion(input,0,jsize(arg.size()),reinterpret_cast<const jbyte*>(arg.data()));
    auto response=static_cast<jbyteArray>(env->CallObjectMethod(activity,fn,env->NewStringUTF(method.c_str()),input));
    require(!env->ExceptionCheck()&&response,"安卓更新服务调用失败");
    auto len=env->GetArrayLength(response);
    require(len>=1&&len<=max_index+1,"更新响应异常");
    Bytes out(size_t(len),0);
    env->GetByteArrayRegion(response,0,len,reinterpret_cast<jbyte*>(out.data()));
    if(out[0])throw std::runtime_error(out.substr(1));
    return out.substr(1);
}
std::string sha256(const Bytes& data){return hex(android_request("hash",data));}
std::string files_hash(const std::vector<Path>& paths){
    J a=J::array();for(const auto& p:paths)a.push_back(p8(p));
    return hex(android_request("files",a.dump()));
}
std::string file_hash(const Path& path){return files_hash({path});}
void check_signature(const std::string& key,const Bytes& data,const Bytes& sig){
    android_request("verify",unhex(key)+sig+data);
}
Bytes fetch(const std::string& url,size_t limit,bool wifi){
    return android_request("fetch",J{{"url",url},{"limit",limit},{"wifi",wifi}}.dump());
}
bool link_at(const Path& p){return fs::is_symlink(fs::symlink_status(p));}
void persist(const Path& p){
    int fd=open(p.c_str(),O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    require(fd>=0,"无法同步更新文件");
    int result=fsync(fd);close(fd);require(result==0,"同步更新文件失败");
}
void replace_file(const Path& src,const Path& dst){fs::rename(src,dst);persist(dst.parent_path());}
Paths locations(){
    Paths p;p.root=fs::current_path();p.cache=safe_path(p.root,"updates84");
    const auto info=J::parse(android_request("self"));
    p.code=info.at("code");
    if(!info.at("split").get<bool>())p.apk=u8p(info.at("apk").get<std::string>());
    return p;
}
}
#endif
