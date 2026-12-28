#include "update/core.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <ctime>
#include <fstream>
#include <set>
#define Z_PREFIX
#include "zlib-1.3.2-compress/zlib.h"

namespace pvz::update84 {
std::string hex(const Bytes& s){
    constexpr char digits[]="0123456789abcdef";
    std::string out;out.reserve(2*s.size());
    for(unsigned char c:s){out+=digits[c>>4];out+=digits[c&15];}
    return out;
}
Bytes unhex(const std::string& s){
    auto digit=[](char c)->int{
        if(c>='0'&&c<='9')return c-'0';
        if(c>='a'&&c<='f')return c-'a'+10;
        throw std::runtime_error("摘要编码错误");
    };
    require(s.size()%2==0,"摘要长度错误");
    Bytes out;
    for(size_t i=0;i<s.size();i+=2)out.push_back(char((digit(s[i])<<4)|digit(s[i+1])));
    return out;
}
static std::string hash_text(std::string s){
    require(s.size()==64 && unhex(s).size()==32,"文件摘要格式错误");
    return s;
}
static std::string lower(std::string s){
    for(char& c:s)if(c>='A'&&c<='Z')c=char(c+32);
    return s;
}
bool token(const std::string& s){
    constexpr char digits[]="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
    return !s.empty()&&s.size()<=95&&s.find_first_of(digits)==0&&
        s.find_first_not_of(std::string(digits)+"._-")==s.npos;
}
static void valid_name(const std::string& name){
    require(!name.empty()&&name.size()<=512&&name.find_first_of("\\:*?\"<>|~")==name.npos,"更新路径无效");
    for(unsigned char c:name)require(c>=32,"更新路径含控制字符");
    size_t i=0;
    for(;;){
        const auto end=name.find('/',i);
        const auto part=name.substr(i,end-i);
        require(!part.empty()&&part.back()!='.'&&part.back()!=' ',"更新路径包含保留名称");
        const auto stem=lower(part.substr(0,part.find('.')));
        require(stem!="con"&&stem!="prn"&&stem!="aux"&&stem!="nul"&&stem!="pvp_userdata"&&
            !(stem.size()==4&&(stem.starts_with("com")||stem.starts_with("lpt"))),"更新路径包含保留名称");
        if(end==name.npos)break;
        i=end+1;
    }
}
Path safe_path(const Path& root,const std::string& name){
    valid_name(name);
    Path out=root;
    require(!link_at(root),"更新目录不能是链接");
    for(const auto& part:u8p(name)){
        out/=part;
        require(!link_at(out),"更新路径不能经过链接");
    }
    return out;
}
Bytes read_small(const Path& path,size_t limit){
    require(!link_at(path)&&fs::is_regular_file(path),"缺少更新文件");
    const auto n=fs::file_size(path);
    require(n<=limit,"更新文件过大");
    Bytes data(size_t(n),'\0');
    std::ifstream in(path,std::ios::binary);
    require(bool(in.read(data.data(),std::streamsize(n)))&&in.peek()==EOF,"文件读取失败");
    return data;
}
void atomic_write(const Path& path,const Bytes& data){
    fs::create_directories(path.parent_path());
    Path tmp=path;tmp+=".tmp";
    require(!link_at(tmp)&&!link_at(path),"更新状态不能是链接");
    if(fs::exists(tmp)){
        require(fs::is_regular_file(tmp)&&fs::hard_link_count(tmp)==1,"临时文件异常");
        fs::remove(tmp);
    }
    std::ofstream out(tmp,std::ios::binary);
    out.write(data.data(),std::streamsize(data.size()));
    out.close(); require(bool(out),"无法保存更新文件，请检查可用空间");
    persist(tmp);replace_file(tmp,path);
}
std::string installed_build(const Path& root){
    auto id=J::parse(read_small(safe_path(root,"extract/data/__init__.json"),65536)).at("BUILD").get<std::string>();
    require(token(id),"无法识别本地构建");
    return id;
}
static int64_t number(const J& obj,const char* name){
    const auto& v=obj.at(name);
    require(v.is_number_unsigned()&&v.get<uint64_t>()<=INT64_MAX,"更新清单数值越界");
    return v.get<int64_t>();
}
static Blob blob(const J& obj){
    Blob b;
    b.sha=hash_text(obj.at("sha"));
    b.size=number(obj,"size");
    const auto& list=obj.at("chunks");
    require(b.size&&b.size<=max_file+block&&list.is_array()&&list.size()==(b.size+block-1)/block,"分块数量错误");
    for(const auto& v:list)b.chunks.push_back(hash_text(v));
    return b;
}
static bool managed(const std::string& path){
    static const std::set<std::string> roots={"PvZPvPNative.exe","SDL2.dll","SDL2_image.dll",
        "SDL2_mixer.dll","SDL2_ttf.dll","SHA256SUMS","release-revision.json"};
    if(roots.count(path))return true;
    static const std::set<std::string> deny={".exe",".cmd",".dll",".bat",".ps1",".so",".dex",".py"};
    if(deny.count(lower(p8(u8p(path).extension()))))return false;
    for(auto prefix:{"extract/","图片/","音乐/","音效/","fonts/"})if(path.starts_with(prefix))return true;
    return false;
}
static J parse(const Bytes& bytes){
    std::vector<std::set<std::string>> keys;
    return J::parse(bytes,[&](int level,J::parse_event_t e,J& v){
        require(level<32,"清单嵌套过深");
        if(e==J::parse_event_t::object_start)keys.emplace_back();
        if(e==J::parse_event_t::key)require(!keys.empty()&&keys.back().insert(v.get<std::string>()).second,"清单含重复字段");
        if(e==J::parse_event_t::object_end)keys.pop_back();
        return true;
    });
}
Index verify(const Bytes& envelope,bool fresh){
    require(sizeof(root_modulus)==769&&envelope.size()<=max_index,"更新渠道尚未配置");
    size_t at=0;
    auto line=[&](){
        const auto end=envelope.find('\n',at);
        require(end!=envelope.npos&&end-at<=4096,"签名清单损坏");
        auto s=envelope.substr(at,end-at);at=end+1;return s;
    };
    auto root_sig=line(),certificate=line(),signature=line(),payload=envelope.substr(at);
    require(root_sig.size()==768&&signature.size()==768,"签名长度无效");
    check_signature(root_modulus,certificate,unhex(root_sig));
    const auto cert=parse(certificate);
    const std::string key=cert.at("key");
    require(cert.at("role")=="pvp84-release"&&cert.at("channel")==channel&&key.size()==768&&key!=root_modulus,"签名授权不匹配");
    check_signature(key,payload,unhex(signature));
    const auto j=parse(payload);
    require(number(j,"schema")==1&&j.at("channel")==channel&&j.at("platform")==platform&&j.at("abi")==abi,"渠道、架构或平台不匹配");
    Index idx;
    idx.seq=number(j,"seq"); idx.expires=number(j,"expires");idx.code=number(j,"code");
    const auto issued=number(j,"issued");
    require(idx.seq>0&&idx.seq>=number(cert,"first")&&idx.seq<=number(cert,"last")&&
        issued<idx.expires&&idx.expires<=number(cert,"expires"),"发布序号或授权时限错误");
    // A confirmed offline install must remain playable after the download window ends.
    if(fresh){
        const auto now=std::time(nullptr);
        require(issued<=now&&now<idx.expires&&idx.seq>sequence_floor,"更新已过期或系统时间异常");
    }
    idx.kind=j.at("kind");idx.build=j.at("build");idx.target=j.at("target");
    idx.version=j.at("version");idx.tag=j.at("tag");idx.notes=j.at("notes");
    require(token(idx.build)&&token(idx.target)&&token(idx.version)&&token(idx.tag)&&idx.notes.size()<=512,"更新版本标识无效");
    const bool content=idx.kind=="content";
    require((content||idx.kind==platform)&&content==(idx.build==idx.target),"更新类型与程序不兼容");
    const auto& files=j.at("files");
    require(files.is_array()&&files.size()<=8192,"文件数量错误");
    std::set<std::string> paths;
    uint64_t total=0;
    for(const auto& row:files){
        File f;
        f.path=row.at("path");f.base=row.at("base");f.remove=row.value("remove",false);
        valid_name(f.path);require(paths.insert(lower(f.path)).second,"重复的更新目标");
        if(!f.base.empty())hash_text(f.base);
        if(content){
            require(!f.remove&&f.base.empty()&&(f.path=="almanac.json"||f.path=="seat-policy-v1.json"||
                f.path=="ranked-fast-heads.json"),"不支持此内容更新");
        }else if(idx.kind=="android"){
            require(f.path=="base.apk"&&!f.remove&&idx.code>0&&idx.code<=INT32_MAX,"APK 信息无效");
        }else require(managed(f.path),"更新目标不在管理范围内");
        if(f.remove){
            require(!f.base.empty()&&f.path!="PvZPvPNative.exe"&&f.path!="extract/data/__init__.json","移除目标异常");
        }else{
            f.sha=hash_text(row.at("sha"));f.size=number(row,"size");
            require(f.size&&f.size<=(content?16*block:max_file),"文件超出大小限制");
            total+=f.size;
            require(total<=8*max_file,"更新包过大");
            f.full=blob(row.at("full"));
            if(row.contains("delta")){
                require(!f.base.empty(),"缺少差分基底");f.delta=blob(row.at("delta"));
            }
        }
        idx.files.push_back(std::move(f));
    }
    if(content)require(paths.count("seat-policy-v1.json")==paths.count("ranked-fast-heads.json"),"缺少配套 AI 文件");
    else if(idx.kind=="windows")require(paths.count("pvzpvpnative.exe")&&paths.count("extract/data/__init__.json"),"程序更新缺少版本或主文件");
    else require(paths.size()==1,"缺少 APK");
    return idx;
}

// Feed only one authenticated block into zlib. Never allocate the expanded instruction stream.
class Stream {
    const Blob& blob_;
    const Path& cache_;
    const Cancel& cancel_;
    Bytes input_;
    size_t next_=0;
    z_stream z_{};
    bool ended_=false;
    void pump(){
        cancel_();
        require(!ended_,"补丁被截断");
        if(!z_.avail_in&&next_<blob_.chunks.size()){
            const auto& h=blob_.chunks[next_];
            input_=read_small(safe_path(cache_,h+".part"),block);
            require(input_.size()==std::min<uint64_t>(block,blob_.size-next_*block)&&sha256(input_)==h,"分块校验失败");
            ++next_;
            z_.next_in=reinterpret_cast<Bytef*>(input_.data());
            z_.avail_in=uInt(input_.size());
        }
        int code=inflate(&z_,Z_NO_FLUSH);
        require(code==Z_OK||code==Z_STREAM_END,"补丁解压失败");
        ended_=code==Z_STREAM_END;
    }
public:
    Stream(const Blob& b,const Path& c,const Cancel& cancel):blob_(b),cache_(c),cancel_(cancel){
        require(inflateInit(&z_)==Z_OK,"解压器初始化失败");
    }
    ~Stream(){inflateEnd(&z_);}
    void take(char* out,size_t n){
        z_.next_out=reinterpret_cast<Bytef*>(out);z_.avail_out=uInt(n);
        while(z_.avail_out)pump();
    }
    void finish(){
        Bytef tail=0;
        z_.next_out=&tail;z_.avail_out=1;
        while(!ended_&&z_.avail_out)pump();
        require(ended_&&z_.avail_out==1&&!z_.avail_in&&next_==blob_.chunks.size(),"补丁存在多余数据");
    }
};
void restore(const File& file,const Blob& b,const Path& base,const Path& cache,const Path& out,const Cancel& cancel){
    require(!fs::exists(out)&&!link_at(out),"暂存目标已存在");
    std::vector<Path> parts;
    for(const auto& h:b.chunks)parts.push_back(safe_path(cache,h+".part"));
    require(files_hash(parts)==b.sha,"补丁摘要不匹配");
    std::ifstream old;
    uint64_t length=0;
    if(!base.empty()){
        require(!link_at(base)&&fs::is_regular_file(base)&&(length=fs::file_size(base))<=max_file&&file_hash(base)==file.base,"差分基底已改变");
        old.open(base,std::ios::binary);require(bool(old),"无法读取差分基底");
    }
    Stream stream(b,cache,cancel);
    std::ofstream dst(out,std::ios::binary);
    std::array<char,65536> buf{};
    uint64_t remaining=file.size;
    for(size_t count=0;remaining;++count){
        require(count<1000000,"差分指令过多");
        std::array<unsigned char,12> row{};
        stream.take(reinterpret_cast<char*>(row.data()),row.size());
        auto field=[&](int i)->uint64_t{
            uint64_t n=0;for(int j=3;j>=0;--j)n=n*256+row[i+j];return n;
        };
        auto add=field(0),off=field(4),copy=field(8);
        require(add+copy&&add+copy<=remaining&&off+copy<=length,"差分指令越界");
        remaining-=add+copy;
        auto write=[&](uint64_t n,bool literal){
            while(n){
                cancel();const size_t k=size_t(std::min<uint64_t>(buf.size(),n));
                if(literal)stream.take(buf.data(),k);
                else require(bool(old.read(buf.data(),k)),"旧文件读取失败");
                require(bool(dst.write(buf.data(),k)),"空间不足或文件写入失败");
                n-=k;
            }
        };
        write(add,true);
        if(copy){old.seekg(std::streamoff(off));write(copy,false);}
    }
    stream.finish();dst.close();
    require(bool(dst)&&fs::file_size(out)==file.size&&file_hash(out)==file.sha,"还原后的文件校验失败");
    persist(out);
}
}
