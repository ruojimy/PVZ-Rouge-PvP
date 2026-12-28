// PvZ PvP71 native game entry: the translated app.run() over the SDL2 pygame facade.
// Windows: the EXE (dist/PvZ-PvP-Native). Android: libmain.so under SDLActivity (android/), the game data
// ships as APK assets and is unpacked once into the app's internal storage, which becomes the cwd.
#include "pg/pg.h"
#include "sim/pvp/pvprt.h"
#include "sim/pvp/battle_api.h"
#include "ui/gen/pm_app.h"
#include "ui/gen/pm_userdata.h"
#include "data/datastore.h"
#include "core/fsutil.h"
#include "update/core.h"
#include "ui/hand/update84.h"
#include "core/save_upgrade72.h"
#include "app/diagnostic72.h"
#include "core/trace.h"
#include "core/alloc.h"
#include <chrono>
#include "app/developer_tools.h"
#include <SDL.h>
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>
#ifdef __ANDROID__
#include <android/asset_manager.h>
#include <android/asset_manager_jni.h>
#include <memory>
#endif
#ifdef _WIN32
#include <windows.h>
#else
#include <csignal>
#include <unistd.h>
#endif

using namespace pvz;

namespace pvz { void install_crash_handler(); bool install_native_perf_boost(const std::string& userdata); }
#include "core/gil.h"

// v is UTF-8 (see env_u8 in core/fsutil.h for why the ANSI CRT/Win32 calls are not used).
static void set_env(const char* k, const std::string& v) {
    env_set_u8(k, v);
#ifdef _WIN32
    std::wstring key(k, k + std::strlen(k));
    SetEnvironmentVariableW(key.c_str(), u8p(v).wstring().c_str());
#endif
}

// PvP74.3 r4: ship the validated presentation/pacing configuration in both
// native entry points. Explicit process/diagnostic overrides remain usable;
// no user setting or battle/replay field is written by these defaults.
static void release_performance_defaults() {
    for (const char* name : {"PVP744_PACING", "PVP744_VIEW_REUSE", "PVP744_LOCAL_FRAME",
                             "PVP744_STATE_VIEW", "PVP744_METADATA_VIEW", "PVP744_STEP_BUDGET_MS"}) {
        std::string existing;
        if (env_u8(name, existing)) continue;
        const char* value = std::strcmp(name, "PVP744_STEP_BUDGET_MS") == 0 ? "8" : "1";
        SDL_setenv(name, value, 1);
        set_env(name, value);
    }
}

// Error text for the crash file / message box as UTF-8. MSVC's std::system_error and
// filesystem_error messages come from FormatMessageA in the ANSI code page (GBK on Chinese
// Windows); shown as UTF-8 every Chinese character turned into boxes.
static std::string utf8_message(const std::string& s) {
#ifdef _WIN32
    if (s.empty() || MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.data(), int(s.size()), nullptr, 0) > 0)
        return s;
    int wide = MultiByteToWideChar(CP_ACP, 0, s.data(), int(s.size()), nullptr, 0);
    std::wstring w(size_t(wide), L'\0');
    MultiByteToWideChar(CP_ACP, 0, s.data(), int(s.size()), w.data(), wide);
    int bytes = WideCharToMultiByte(CP_UTF8, 0, w.data(), wide, nullptr, 0, nullptr, nullptr);
    std::string out(size_t(bytes), '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.data(), wide, out.data(), bytes, nullptr, nullptr);
    return out;
#else
    return s;
#endif
}

static void report_fatal(const std::string& raw,bool interactive=true) {
    release_crash_reserve();
    std::string msg = utf8_message(raw);
    const auto write=[&](const std::filesystem::path& path){
#ifdef _WIN32
        FILE* file=_wfopen(path.c_str(),L"wb");
#else
        FILE* file=std::fopen(path.c_str(),"wb");
#endif
        if(!file)return;
        std::fprintf(file,"%s\n",msg.c_str());
        const auto memory=native_small_allocator_stats();
        std::fprintf(file,"small_allocator legacy=%d slab_bytes=%llu failures=%llu last_failed_request_bytes=%llu\n",int(memory.legacy),static_cast<unsigned long long>(memory.slab_bytes),static_cast<unsigned long long>(memory.allocation_failures),static_cast<unsigned long long>(memory.last_failure_bytes));
        print_last_cpp_throw(file);std::fclose(file);
    };
    // Keep the familiar file and a dated history at the stable data location.
    try{write("crash-native.txt");std::string userdata;if(env_u8("PVP_USERDATA",userdata)&&!userdata.empty()){
        const auto folder=u8p(userdata)/"crashes";std::filesystem::create_directories(folder);
        const auto stamp=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count();
        write(folder/("fatal-"+std::to_string(stamp)+".txt"));
    }}catch(...){} // Secondary logging must not replace the original failure.
    fprintf(stderr,"PvZ native fatal: %s\n",msg.c_str());
    if(interactive)SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "PvZ PvP Native", msg.c_str(), nullptr);
}

#ifdef __ANDROID__
// APK base manifest contains SHA-256, byte size and path for each packaged asset.
// SDL_RWFromFile prefers files already unpacked in internal storage. During
// an upgrade that silently reads the old resource and writes it back. Read
// this APK's AssetManager directly; keep its Java owner alive for the copy.
class ApkAssets {
    JNIEnv* env_ = nullptr;
    jobject activity_ = nullptr, assets_ = nullptr;
    AAssetManager* manager_ = nullptr;
public:
    ApkAssets() {
        env_ = static_cast<JNIEnv*>(SDL_AndroidGetJNIEnv());
        activity_ = static_cast<jobject>(SDL_AndroidGetActivity());
        if (!env_ || !activity_) throw std::runtime_error("Android activity unavailable");
        jclass type = env_->GetObjectClass(activity_);
        jmethodID get = env_->GetMethodID(type, "getAssets", "()Landroid/content/res/AssetManager;");
        env_->DeleteLocalRef(type);
        assets_ = get ? env_->CallObjectMethod(activity_, get) : nullptr;
        manager_ = assets_ ? AAssetManager_fromJava(env_, assets_) : nullptr;
        if (!manager_) throw std::runtime_error("APK asset manager unavailable");
    }
    ~ApkAssets() {
        if (assets_) env_->DeleteLocalRef(assets_);
        if (activity_) env_->DeleteLocalRef(activity_);
    }
    void install(const std::string& rel,const std::string& expected,const std::filesystem::path& root) {
        using namespace pvz::update84;
        std::unique_ptr<AAsset, decltype(&AAsset_close)> asset(
            AAssetManager_open(manager_, rel.c_str(), AASSET_MODE_STREAMING), AAsset_close);
        require(bool(asset),"APK asset missing");
        auto tmp=safe_path(root,"updates84/base.partial"),dest=safe_path(root,rel);
        std::filesystem::create_directories(tmp.parent_path());
        std::filesystem::create_directories(dest.parent_path());
        if(std::filesystem::exists(tmp))std::filesystem::remove(tmp);
        std::ofstream out(tmp,std::ios::binary);
        char buf[65536];
        for(;;){
            int n=AAsset_read(asset.get(),buf,sizeof(buf));
            require(n>=0,"APK asset read failed");
            if(!n)break;
            require(bool(out.write(buf,n)),"APK asset write failed");
        }
        out.close();
        require(bool(out)&&file_hash(tmp)==expected,"APK asset digest mismatch");
        persist(tmp);
        replace_file(tmp,dest);
    }
    bool read(const std::string& rel, std::string& out) {
        std::unique_ptr<AAsset, decltype(&AAsset_close)> asset(
            AAssetManager_open(manager_, rel.c_str(), AASSET_MODE_STREAMING), AAsset_close);
        if (!asset) return false;
        auto length = AAsset_getLength64(asset.get());
        if (length < 0) return false;
        out.resize(static_cast<size_t>(length));
        size_t got = 0;
        while (got < out.size()) {
            size_t chunk = std::min<size_t>(out.size() - got, 1024 * 1024);
            int n = AAsset_read(asset.get(), out.data() + got, chunk);
            if (n <= 0) return false;
            got += static_cast<size_t>(n);
        }
        return true;
    }
};
static void unpack_assets(const std::string& root) {
    namespace fs = std::filesystem;
    ApkAssets apk;
    std::string manifest;
    if (!apk.read("manifest.txt", manifest)) throw std::runtime_error("APK asset manifest missing");
    size_t nl = manifest.find('\n');
    using namespace pvz::update84;
    require(nl!=manifest.npos,"APK asset manifest invalid");
    const auto stamp="apk-digest-v2:"+manifest.substr(0,nl);
    const auto marker=fs::path(root)/".assets_stamp";
    if(fs::is_regular_file(marker)&&read_small(marker,4096)==stamp)return;
    std::vector<std::pair<std::string,std::string>> changed;
    uint64_t extra=0,peak=0;
    for(size_t pos=nl+1;pos<manifest.size();){
        const auto end=manifest.find('\n',pos);
        const auto line=manifest.substr(pos,end-pos);
        pos=end==manifest.npos?manifest.size():end+1;
        auto sep=line.find('\t',65);
        require(line.find('\t')==64&&sep!=line.npos,"APK asset row invalid");
        auto rel=line.substr(sep+1),sha=line.substr(0,64);
        auto size=std::stoull(line.substr(65,sep-65));
        const auto dest=safe_path(root,rel);
        uint64_t old=fs::is_regular_file(dest)?fs::file_size(dest):0;
        if(old==size&&fs::is_regular_file(dest)&&file_hash(dest)==sha)continue;
        changed.emplace_back(rel,sha);
        if(size>old)extra+=size-old;
        peak=std::max<uint64_t>(peak,size);
    }
    require(fs::space(root).available>=extra+peak+8*block,"更新资源空间不足，请释放空间后重新打开游戏");
    for(const auto& [rel,sha]:changed)apk.install(rel,sha,root);
    atomic_write(marker,stamp);
}
#endif

#ifdef _WIN32
// Only the signed updater may delete a retired asset after checking its old digest.
// A manually extracted archive supplies no evidence about unlisted local files.
static void release_upgrade_check(const std::filesystem::path& exe_dir, const std::string& userdata) {
    namespace fs = std::filesystem;
    if (!fs::is_regular_file(exe_dir / "SHA256SUMS")) return;
    std::string build = "unknown";
    {   std::ifstream in(exe_dir / "extract" / "data" / "__init__.json", std::ios::binary);
        const std::string text((std::istreambuf_iterator<char>(in)), {});
        const auto k = text.find("\"BUILD\""); const auto a = k == std::string::npos ? k : text.find('"', text.find(':', k) + 1);
        const auto b = a == std::string::npos ? a : text.find('"', a + 1);
        if (b != std::string::npos) build = text.substr(a + 1, b - a - 1); }
    const fs::path marker = u8p(userdata) / "installed-build.txt";
    std::string previous;
    { std::ifstream in(marker, std::ios::binary); std::getline(in, previous); }
    while (!previous.empty() && (previous.back() == '\r' || previous.back() == ' ')) previous.pop_back();
    // PvP72 and older never wrote the marker: existing saves mean this is an upgrade, not a fresh install.
    const bool had_saves = previous.empty() && fs::is_regular_file(u8p(userdata) / "player.json");
    if (previous == build) return;
    std::error_code ec; fs::create_directories(marker.parent_path(), ec);
    { std::ofstream out(marker, std::ios::binary); out << build << "\n"; }
    if (!previous.empty() || had_saves) {
        const std::string text = "已升级到 " + build + "（原版本 " + (previous.empty() ? std::string("PvP72 或更早") : previous) + "）。\n存档、设置与回放保持不变。";
        { std::ofstream log(u8p(userdata) / "upgrade-cleanup.txt", std::ios::binary | std::ios::app); log << "notice: " << text << "\n"; }
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_INFORMATION, "PvZ PvP Native", text.c_str(), nullptr);
    }
}
#endif

int main(int argc, char** argv) {
    const bool diagnostic_mode=argc>1&&(std::string(argv[1])=="--diagnostic"||std::string(argv[1])=="--diagnostic-json");
    int exit_status=0;
    bool default_pc_userdata=false;
    install_crash_handler();
    gil::init();   // main thread holds the GIL; network transports run on GIL threads
    release_performance_defaults();
#ifdef _WIN32
    {   // release layout (dist/PvZ-PvP-Native): data beside the exe -> run from there, whatever the launch cwd
        wchar_t buf[MAX_PATH];
        DWORD n = GetModuleFileNameW(nullptr, buf, MAX_PATH);
        std::wstring exe(buf, n);
        std::wstring dir = exe.substr(0, exe.find_last_of(L"\\/"));
        if (GetFileAttributesW((dir + L"\\extract\\data").c_str()) != INVALID_FILE_ATTRIBUTES) SetCurrentDirectoryW(dir.c_str());
    }
    // Stable native save location across releases. Legacy sources are merged
    // read-only below; explicit PVP_USERDATA continues to isolate tests/users.
    if (std::string existing; !env_u8("PVP_USERDATA", existing)) {
        default_pc_userdata=true;
        std::string appdata;
        if (!env_u8("APPDATA", appdata)) appdata = ".";
        set_env("PVP_USERDATA", appdata + "/PVZ-PvP-Native/pvp_userdata");
    }
#else
    signal(SIGPIPE, SIG_IGN);   // a peer closing a socket must not kill the process
#ifdef __ANDROID__
    {
        SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");
        const char* internal = SDL_AndroidGetInternalStoragePath();
        std::string root = internal ? internal : ".";
        try { unpack_assets(root); }
        catch (const std::exception& error) {
            SDL_Log("APK upgrade failed: %s", error.what());
            SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "PvZ PvP Native", error.what(), nullptr);
            return 3;
        }
        if (chdir(root.c_str()) != 0) SDL_Log("chdir %s failed", root.c_str());
        set_env("PVP_USERDATA", root + "/pvp_userdata");
        // Independent AI packs (seat-policy-v2.json / seat-policy-v1.json + optional .sha256)
        // can be copied here with adb or file manager on a stock device.
        if(const auto* external=SDL_AndroidGetExternalStoragePath();external&&*external&&!std::getenv("PVZ_AI_POLICY")&&!std::getenv("PVZ_AI_POLICY_DIR"))
            set_env("PVZ_AI_POLICY_DIR",std::string(external)+"/ai");
        set_env("ANDROID_PRIVATE", root);   // app._is_android(): touch layout, android display path
    }
#endif
#endif
    const bool normal_launch=!diagnostic_mode&&!(argc>1&&(std::string(argv[1])=="--developer-tools"||std::string(argv[1])=="--smoke-report"));
    try {
        if(normal_launch&&!update84::startup())return 0;
    }catch(const std::exception& e){report_fatal(e.what());return 3;}
    data::set_data_dir("extract/data");
    py::g_real_clock = true;
    pg::install_pygame();
    try {
        init_pvp_modules();
        if(normal_launch)update84::apply_text();
        pm_app::init();
#ifdef __ANDROID__
        // PvP73: native perf_boost provider (ADPF hint, big-core binding, 30 fps while slowed, diagnostics).
        if (std::string ud; env_u8("PVP_USERDATA", ud)) install_native_perf_boost(ud);
#endif
        if(argc>1 && std::string(argv[1])=="--developer-tools") {
            if(argc!=4) {
                fprintf(stderr,"Usage: --developer-tools request.json response.json\n");
                exit_status=2;
            } else exit_status=run_developer_tools(argv[2],argv[3]);
        } else if(argc==3 && (std::string(argv[1])=="--diagnostic" || std::string(argv[1])=="--diagnostic-json")) {
            std::string config=argv[2];
            if(std::string(argv[1])=="--diagnostic") {
                std::ifstream input(u8p(config),std::ios::binary);
                if(!input)throw std::runtime_error("Diagnostic config file missing");
                config=std::string(std::istreambuf_iterator<char>(input),{});
            }
            exit_status=run_diagnostic72(config);
        } else if(argc==3 && std::string(argv[1])=="--smoke-report") {
            // Explicit package acceptance only. The normal game entry retains
            // its existing call and cannot enable this from saved settings.
            V report=pm_app::f_run(Args({},{{Sym("auto_test"),V("smoke")}}));
            std::ofstream output(u8p(argv[2]),std::ios::binary);output<<dump(report)<<"\n";output.close();
            V smoke=py::m_get(report,V("smoke"),V::dict());
            bool passed=report.is_dict() && py::m_get(report,V("passed"),V(false)).truthy() && py::m_get(smoke,V("native_checks_passed"),V(false)).truthy() && py::m_get(smoke,V("native_tick"))==V(1250) && py::m_get(smoke,V("rematched"),V(false)).truthy();
            exit_status=output.fail() || !passed ? 4 : 0;
        } else {
            if(std::string path; env_u8("PVP_USERDATA", path)) {
                backup_native_save72(u8p(path));
#ifdef _WIN32
                {   // release folder only (the EXE beside its SHA256SUMS); dev trees have no manifest
                    wchar_t buf[MAX_PATH]; DWORD n = GetModuleFileNameW(nullptr, buf, MAX_PATH);
                    release_upgrade_check(std::filesystem::path(std::wstring(buf, n)).parent_path(), path);
                }
                if(default_pc_userdata) {
                    std::filesystem::create_directories(u8p(path));
                    V sources=V::list();
                    if(std::string appdata; env_u8("APPDATA", appdata))for(const char* folder:{"PVZ-Rouge-PvP67","PVZ-Rouge-PvP66","PVZ-Rouge-PvP"})
                        sources.append(V(p8(u8p(appdata)/folder/"pvp_userdata")));
                    sources.append(V(p8(std::filesystem::current_path()/"pvp_userdata")));
                    pm_userdata::f_migrate(Args{V(path),sources});
                    backup_native_save72(u8p(path));
                }
#endif
            }
            pm_app::f_run(Args{});
            update84::finish();
        }
    } catch (PyError& e) {
        release_crash_reserve();
        report_fatal(std::string("PyError ") + e.what(),!diagnostic_mode);
        return 2;
    } catch (std::bad_alloc& e) {
        release_crash_reserve();
        report_fatal(std::string("error ") + e.what(),!diagnostic_mode);
        return 3;
    } catch (std::exception& e) {
        release_crash_reserve();
        report_fatal(std::string("error ") + e.what(),!diagnostic_mode);
        return 3;
    }
    // network / AI threads may still be parked on the GIL: skip static destruction
    fflush(nullptr);
    _exit(exit_status);
}
