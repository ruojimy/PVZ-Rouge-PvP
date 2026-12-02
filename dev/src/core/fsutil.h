// UTF-8 <-> filesystem path helpers (C++20 u8string is char8_t). On POSIX (Android) paths are UTF-8
// byte strings already, and NDK 25's libc++ has no char8_t path constructor.
#pragma once
#include <cstdlib>
#include <cstring>
#include <cstdio>
#include <filesystem>
#include <string>

namespace pvz {
#ifdef _WIN32
inline std::filesystem::path u8p(const std::string& s, const char* file=__builtin_FILE(), int line=__builtin_LINE()) {
    try {
        return std::filesystem::path(std::u8string_view(reinterpret_cast<const char8_t*>(s.data()), s.size()));
    } catch (const std::system_error& e) {
        std::fprintf(stderr,"path conversion UTF-8 (65001) to UTF-16 (1200) at %s:%d, Win32=%d\n",file,line,e.code().value());
        throw;
    }
}
inline std::string p8(const std::filesystem::path& p, const char* file=__builtin_FILE(), int line=__builtin_LINE()) {
    try {
        auto u=p.u8string();
        return std::string(reinterpret_cast<const char*>(u.data()), u.size());
    } catch (const std::system_error& e) {
        std::fprintf(stderr,"path conversion UTF-16 (1200) to UTF-8 (65001) at %s:%d, Win32=%d\n",file,line,e.code().value());
        throw;
    }
}
#else
inline std::filesystem::path u8p(const std::string& s) { return std::filesystem::path(s); }
inline std::string p8(const std::filesystem::path& p) { return p.string(); }
#endif

// Environment variables as UTF-8 (variable names are ASCII). On Windows std::getenv returns
// ANSI-code-page bytes (GBK on Chinese systems): not UTF-8, and lossy for characters outside
// the code page. A user folder such as "C:\Users\Admin（无密码）" therefore made u8p() fail
// with winerror 1113 at startup. Use the CRT wide environment instead.
inline bool env_u8(const char* name, std::string& out) {
#ifdef _WIN32
    std::wstring key(name, name + std::strlen(name));
    const wchar_t* value = _wgetenv(key.c_str());
    if (!value) return false;
    out = p8(std::filesystem::path(value));
    return true;
#else
    const char* value = std::getenv(name);
    if (!value) return false;
    out = value;
    return true;
#endif
}
inline std::filesystem::path environment_path(const char* name) {
#ifdef _WIN32
    const std::wstring key(name, name+std::strlen(name));
    if(const wchar_t* value=_wgetenv(key.c_str())) return std::filesystem::path(value);
#else
    if(const char* value=std::getenv(name)) return std::filesystem::path(value);
#endif
    return {};
}
// Sets both the CRT and the process environment (child processes, GetEnvironmentVariableW).
inline bool env_set_u8(const char* name, const std::string& value) {
#ifdef _WIN32
    std::wstring key(name, name + std::strlen(name));
    return _wputenv_s(key.c_str(), u8p(value).wstring().c_str()) == 0;
#else
    return setenv(name, value.c_str(), 1) == 0;
#endif
}
}  // namespace pvz
