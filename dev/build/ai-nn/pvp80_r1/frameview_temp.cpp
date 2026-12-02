#include <windows.h>
#include <cstdio>
#include <cmath>
#include <cstdlib>
#include <vector>
#include "FvSDK.h"

int main(int argc, char** argv) {
    if (argc != 3 || !SetDllDirectoryA(argv[1])) return 1;
    HANDLE owner = OpenProcess(SYNCHRONIZE, FALSE, std::strtoul(argv[2], nullptr, 10));
    if (!owner) return 1;
    auto checked = [](const char* op, FvStatus status) {
        if (status == FV_SUCCESS) return true;
        std::fprintf(stderr, "%s failed: %u\n", op, static_cast<unsigned>(status));
        return false;
    };
    if (!checked("initialize", FvSDK_Initialize())) return 2;
    FvSession session{};
    if (!checked("create", FvSDK_CreateSession(&session))) { FvSDK_Shutdown(); return 3; }
    FvMetricType metric = eCPUPkgTemp;
    auto start = FvSDK_StartSession(session);
    bool running = start == FV_SDK_SESSION_IN_PROGRESS || checked("start", start);
    int code = 4;
    if (running && checked("enable CPU package temperature", FvSDK_EnableMetrics(session, &metric, 1))) {
        unsigned long long last = 0;
        LARGE_INTEGER freq;
        QueryPerformanceFrequency(&freq);
        for (int empty = 0; empty < 15;) {
            if (WaitForSingleObject(owner, 1000) != WAIT_TIMEOUT) break;
            ++empty;
            auto sample = FvSDK_SampleData(session, FVSDK_SAMPLEDATA_DONOTWAIT);
            if (sample != FV_SUCCESS) {if (empty == 1) checked("sample",sample); continue;}
            Samples buffer;
            buffer.type = metric;
            auto rc = FvSDK_ReadData(session, &buffer, 1);
            if (empty == 1 && !buffer.mNumSamples) std::fprintf(stderr,"read status %u, no temperature samples\n",unsigned(rc));
            if ((rc != FV_INSUFFICIENT_BUFFER && rc != FV_MORE_DATA && rc != FV_SUCCESS) ||
                buffer.mNumSamples == 0 || buffer.mNumSamples > 1000) continue;
            std::vector<CPUPkgTemp> values(buffer.mNumSamples);
            buffer.mData = values.data();
            if (FvSDK_ReadData(session, &buffer, 1) != FV_SUCCESS || buffer.mNumSamples > values.size()) continue;
            LARGE_INTEGER now;
            QueryPerformanceCounter(&now);
            for (size_t i = 0; i < buffer.mNumSamples; ++i) {
                auto& v = values[i];
                double age = (now.QuadPart - static_cast<long long>(v.mTimestamp)) / double(freq.QuadPart);
                if (v.mTimestamp <= last || age < 0 || age > 5 || !std::isfinite(v.mCPUPkgTemp) ||
                    v.mCPUPkgTemp < 20 || v.mCPUPkgTemp > 120) continue;
                last = v.mTimestamp;
                std::printf("%.1f %.3f\n", v.mCPUPkgTemp, age);
                std::fflush(stdout);
                empty = 0;
            }
        }
    }
    if (running) FvSDK_StopSession(session);
    FvSDK_DestroySession(session);
    FvSDK_Shutdown();
    CloseHandle(owner);
    return code;
}
