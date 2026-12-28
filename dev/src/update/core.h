#pragma once
#include "core/fsutil.h"
#include "update/trust.h"
#include <nlohmann/json.hpp>
#include <atomic>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <string>
#include <vector>

namespace pvz::update84 {
namespace fs=std::filesystem;
using J=nlohmann::json;
using Bytes=std::string;
using Path=fs::path;
using Cancel=std::function<void()>;
constexpr size_t block=1048576, max_index=2*block;
constexpr uint64_t max_file=1024ULL*block;
inline void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
struct Blob {std::string sha; uint64_t size=0; std::vector<std::string> chunks;};
struct File {
    std::string path,base,sha;
    uint64_t size=0;
    bool remove=false;
    Blob full,delta;
};
struct Index {
    std::string build,target,version,kind,tag,notes;
    int64_t seq=0,expires=0,code=0;
    std::vector<File> files;
};
struct Paths {
    Path root,cache,apk;
    std::string build;
    int64_t code=0;
};
std::string hex(const Bytes&);
Bytes unhex(const std::string&);
std::string sha256(const Bytes&);
std::string file_hash(const Path&);
std::string files_hash(const std::vector<Path>&);
void check_signature(const std::string& key,const Bytes& data,const Bytes& sig);
Bytes fetch(const std::string& url,size_t limit,bool wifi);
bool link_at(const Path&);
void replace_file(const Path& tmp,const Path& dest);
void persist(const Path&);
void atomic_write(const Path&,const Bytes&);
Bytes read_small(const Path&,size_t limit=max_index);
Path safe_path(const Path& root,const std::string& name);
std::string installed_build(const Path&);
bool token(const std::string&);
Index verify(const Bytes&,bool fresh);
void restore(const File&,const Blob&,const Path& base,const Path& cache,const Path& out,const Cancel&);
Paths locations();
#ifdef _WIN32
bool start_windows(const Paths&);
void restart_windows(bool install);
void confirm_windows(const Paths&);
int helper_main(bool repair);
#elif defined(__ANDROID__)
std::string android_request(const std::string& method,const std::string& arg="");
#endif
}
