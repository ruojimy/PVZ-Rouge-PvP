#ifdef _WIN32
#include "update/core.h"
#include <windows.h>
#include <bcrypt.h>
#include <winhttp.h>
#include <array>
#include <fstream>
#include <memory>

namespace pvz::update84 {
namespace {
struct Algorithm {
    BCRYPT_ALG_HANDLE handle=nullptr;
    explicit Algorithm(LPCWSTR name){
        require(BCryptOpenAlgorithmProvider(&handle,name,nullptr,0)>=0,"加密服务不可用");
    }
    ~Algorithm(){BCryptCloseAlgorithmProvider(handle,0);}
};
struct Hash {
    Algorithm algo{BCRYPT_SHA256_ALGORITHM};
    BCRYPT_HASH_HANDLE h=nullptr;
    Hash(){require(BCryptCreateHash(algo.handle,&h,nullptr,0,nullptr,0,0)>=0,"摘要初始化失败");}
    void add(const char* data,size_t size){
        require(size<=ULONG_MAX&&BCryptHashData(h,(PUCHAR)data,ULONG(size),0)>=0,"摘要计算失败");
    }
    Bytes finish(){
        Bytes out(32,0);
        require(BCryptFinishHash(h,(PUCHAR)out.data(),32,0)>=0,"摘要计算失败");
        return out;
    }
    ~Hash(){BCryptDestroyHash(h);}
};
struct Key {
    BCRYPT_KEY_HANDLE h=nullptr;
    ~Key(){if(h)BCryptDestroyKey(h);}
};
using Http=std::unique_ptr<void,decltype(&WinHttpCloseHandle)>;
Http checked(HINTERNET h){
    require(h!=nullptr,"无法连接更新站");return Http(h,WinHttpCloseHandle);
}
}
std::string sha256(const Bytes& input){
    Hash h;h.add(input.data(),input.size());return hex(h.finish());
}
std::string files_hash(const std::vector<Path>& paths){
    Hash h;
    std::array<char,65536> data{};
    for(const auto& path:paths){
        std::ifstream f(path,std::ios::binary);
        require(bool(f),"无法打开待校验文件");
        while(f.read(data.data(),data.size())||f.gcount())h.add(data.data(),size_t(f.gcount()));
        require(f.eof()&&!f.bad(),"校验文件时读取失败");
    }
    return hex(h.finish());
}
std::string file_hash(const Path& path){return files_hash({path});}
void check_signature(const std::string& key,const Bytes& payload,const Bytes& signature){
    Algorithm algo(BCRYPT_RSA_ALGORITHM); Key pub;
    auto modulus=unhex(key);
    BCRYPT_RSAKEY_BLOB header{BCRYPT_RSAPUBLIC_MAGIC,3072,3,384,0,0};
    Bytes raw(reinterpret_cast<const char*>(&header),sizeof(header));
    raw.append("\x01\x00\x01",3);raw+=modulus;
    require(modulus.size()==384&&BCryptImportKeyPair(algo.handle,nullptr,BCRYPT_RSAPUBLIC_BLOB,&pub.h,
        (PUCHAR)raw.data(),ULONG(raw.size()),0)>=0,"更新公钥无效");
    BCRYPT_PKCS1_PADDING_INFO padding{BCRYPT_SHA256_ALGORITHM};
    auto digest=unhex(sha256(payload));
    require(BCryptVerifySignature(pub.h,&padding,(PUCHAR)digest.data(),ULONG(digest.size()),
        (PUCHAR)signature.data(),ULONG(signature.size()),BCRYPT_PAD_PKCS1)>=0,"更新签名无效");
}
bool link_at(const Path& path){
    auto attr=GetFileAttributesW(path.c_str());
    if(attr==INVALID_FILE_ATTRIBUTES){
        const auto code=GetLastError();
        require(code==ERROR_FILE_NOT_FOUND||code==ERROR_PATH_NOT_FOUND,"无法检查更新路径");
        return false;
    }
    return (attr&FILE_ATTRIBUTE_REPARSE_POINT)!=0;
}
void replace_file(const Path& tmp,const Path& dest){
    require(MoveFileExW(tmp.c_str(),dest.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)!=0,"文件被占用或无法替换");
}
void persist(const Path& p){
    auto h=CreateFileW(p.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr);
    require(h!=INVALID_HANDLE_VALUE,"无法持久化文件");
    auto ok=FlushFileBuffers(h); CloseHandle(h); require(ok!=0,"写入磁盘失败");
}
Bytes fetch(const std::string& url,size_t limit,bool){
    auto session=checked(WinHttpOpen(L"PvP84/1.0",WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY,
        WINHTTP_NO_PROXY_NAME,WINHTTP_NO_PROXY_BYPASS,0));
    require(WinHttpSetTimeouts(session.get(),3500,4500,4500,6000)!=0,"无法设置连接超时");
    std::wstring target(url.begin(),url.end());
    for(int count=0;count<4;++count){
        require(target.starts_with(L"https://"),"不允许非 HTTPS 更新源");
        const auto pos=target.find(L'/',8);const auto host=target.substr(8,pos-8);
        require(pos!=target.npos&&(host==L"github.com"||host==L"release-assets.githubusercontent.com"||
            host==L"objects.githubusercontent.com"),"更新源不受信任");
        auto conn=checked(WinHttpConnect(session.get(),host.c_str(),INTERNET_DEFAULT_HTTPS_PORT,0));
        auto req=checked(WinHttpOpenRequest(conn.get(),L"GET",target.c_str()+pos,nullptr,WINHTTP_NO_REFERER,
            WINHTTP_DEFAULT_ACCEPT_TYPES,WINHTTP_FLAG_SECURE|WINHTTP_FLAG_REFRESH));
        DWORD policy=WINHTTP_OPTION_REDIRECT_POLICY_NEVER;
        require(WinHttpSetOption(req.get(),WINHTTP_OPTION_REDIRECT_POLICY,&policy,sizeof(policy))!=0,"无法限制更新源跳转");
        require(WinHttpSendRequest(req.get(),WINHTTP_NO_ADDITIONAL_HEADERS,0,nullptr,0,0,0)&&
            WinHttpReceiveResponse(req.get(),nullptr),"更新站连接失败，请稍后重试");
        DWORD status=0,len=sizeof(status);
        require(WinHttpQueryHeaders(req.get(),WINHTTP_QUERY_STATUS_CODE|WINHTTP_QUERY_FLAG_NUMBER,
            nullptr,&status,&len,nullptr)!=0,"读取更新响应失败");
        if(status==301||status==302||status==307||status==308){
            std::array<wchar_t,8192> next{};len=sizeof(next);
            require(WinHttpQueryHeaders(req.get(),WINHTTP_QUERY_LOCATION,nullptr,next.data(),&len,nullptr)!=0,"更新地址异常");
            target.assign(next.data(),len/sizeof(wchar_t));continue;
        }
        require(status==200,status==404?"当前构建没有可用的升级清单":"更新站暂时不可用");
        Bytes out;std::array<char,65536> buf{};
        for(;;){
            DWORD got=0;require(WinHttpReadData(req.get(),buf.data(),DWORD(buf.size()),&got)!=0,"下载中断");
            if(!got)return out;
            require(out.size()+got<=limit,"更新响应过大");
            out.append(buf.data(),got);
        }
    }
    throw std::runtime_error("更新地址跳转过多");
}
}
#endif
